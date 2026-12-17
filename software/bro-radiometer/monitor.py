#!/usr/bin/env python3
"""BRO relative-power radiometer. No absolute calibration is implied."""
import argparse
import csv
import datetime as dt
import fcntl
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid
import queue
import threading

import numpy as np

VERSION = '1.1.0'
CENTER = 49_850_000
RATE = 2_048_000
FFT = 2048
GAIN = 20.7
INTERVAL = 10
BLOCK = 256 * FFT
OFFSETS = np.arange(-450, -150)  # 49.400–49.699 MHz
FREQ = CENTER + OFFSETS * (RATE // FFT)
WINDOW = np.hanning(FFT).astype(np.float32)
NORM = FFT * np.sum(WINDOW ** 2)
UTC = dt.timezone.utc
STOP = False
QUEUE_SIZE = 32


def utc_now():
    return dt.datetime.now(UTC)


def stop(*_):
    global STOP
    STOP = True


def spectra(raw):
    """Convert unsigned interleaved IQ to window-normalized relative power."""
    u = np.frombuffer(raw, dtype=np.uint8)
    if u.size != 2 * BLOCK:
        raise IOError(f'Short IQ read: {u.size} bytes')
    clipped = np.count_nonzero((u == 0) | (u == 255))
    x = (u.astype(np.float32) - 127.5) / 128
    z = x[::2] + 1j * x[1::2]
    f = np.fft.fft(z.reshape(-1, FFT) * WINDOW, axis=1)
    p = np.abs(f[:, OFFSETS % FFT]) ** 2 / NORM
    return p, int(clipped)


class DailyCSV:
    def __init__(self, directory, header):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.header = header
        self.day = self.file = self.writer = None

    def write(self, stamp, row):
        day = stamp.date().isoformat()
        if day != self.day:
            self.close()
            path = self.directory / f'BRO_{day}.csv'
            if path.exists() and path.stat().st_size:
                with path.open(newline='') as existing:
                    if next(csv.reader(existing)) != self.header:
                        raise RuntimeError(f'Incompatible CSV schema: {path}')
            self.file = path.open('a', newline='', buffering=1)
            self.writer = csv.writer(self.file)
            if self.file.tell() == 0:
                self.writer.writerow(self.header)
            self.day = day
        self.writer.writerow(row)
        self.file.flush()

    def close(self):
        if self.file:
            self.file.close()
            self.file = None
        self.day = None


def telemetry():
    temps = {}
    for path in Path('/sys/class/thermal').glob('thermal_zone*/temp'):
        try:
            name = (path.parent / 'type').read_text().strip()
            temps[f'{path.parent.name}:{name}'] = float(path.read_text()) / 1000
        except (OSError, ValueError):
            pass
    try:
        ntp = subprocess.run(['timedatectl', 'show', '-p', 'NTPSynchronized', '--value'],
                             capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        ntp = 'unknown'
    return json.dumps(temps, separators=(',', ':')), os.getloadavg()[0], ntp or 'unknown'


class AsyncIQ:
    """Copy callback buffers into a bounded FIFO; count application drops."""
    def __init__(self, sdr):
        self.sdr = sdr
        self.queue = queue.Queue(QUEUE_SIZE)
        self.dropped = 0
        self.error = None
        self.closing = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def callback(self, raw, context=None):
        if self.closing.is_set() or STOP:
            self.sdr.cancel_read_async()
            return
        stamp = utc_now()
        tick = time.monotonic()
        try:
            self.queue.put_nowait((bytes(raw), stamp, tick, self.dropped))
        except queue.Full:
            self.dropped += 1

    def run(self):
        try:
            self.sdr.read_bytes_async(self.callback, num_bytes=2 * BLOCK,
                                      context=None)
        except Exception as exc:
            self.error = exc

    def close(self):
        self.closing.set()
        if self.thread.is_alive():
            self.sdr.cancel_read_async()
            self.thread.join(timeout=10)
        if self.thread.is_alive():
            # Never close a device while its native read is still active.
            logging.critical('Async reader failed to stop; terminating process')
            os._exit(1)


class Accumulator:
    def __init__(self):
        self.total = np.zeros(len(FREQ))
        self.squares = self.total.copy()
        self.maximum = self.total.copy()
        self.count = self.rails = 0

    def add(self, p, rails):
        self.total += p.sum(axis=0, dtype=np.float64)
        self.squares += np.square(p).sum(axis=0, dtype=np.float64)
        self.maximum = np.maximum(self.maximum, p.max(axis=0))
        self.count += len(p)
        self.rails += rails

    def values(self):
        mean = self.total / self.count
        std = np.sqrt(np.maximum(self.squares / self.count - mean**2, 0))
        return np.concatenate((mean, std, self.maximum))


def observe(root, sdr, session):
    header = ['start_utc', 'end_utc', 'session', 'elapsed_s', 'fft_count',
              'iq_samples', 'adc_rail_count', 'coverage_ratio', 'dropped_blocks',
              'dropped_blocks_total', 'queue_depth']
    for stat in ('mean', 'std', 'max'):
        header += [f'{stat}_{f}_rel' for f in FREQ]
    data = DailyCSV(root / 'spectrum', header)
    health = DailyCSV(root / 'telemetry', ['utc', 'session', 'thermal_zones_c', 'load_1m', 'ntp_sync'])
    reader = AsyncIQ(sdr)
    acc = Accumulator()
    last_health = -float('inf')
    start = tick = None
    previous_drops = 0
    reader.thread.start()
    try:
        while not STOP:
            try:
                raw, end, now, drops = reader.queue.get(timeout=1)
            except queue.Empty:
                if not reader.thread.is_alive():
                    raise IOError('Async reader stopped') from reader.error
                continue
            if start is None:
                # First callback establishes a boundary; discard its samples.
                start, tick, previous_drops = end, now, drops
                continue
            p, clipped = spectra(raw)
            acc.add(p, clipped)
            elapsed = now - tick
            if elapsed >= INTERVAL:
                samples = acc.count * FFT
                data.write(start, [start.isoformat(), end.isoformat(), session,
                                  f'{elapsed:.6f}', acc.count, samples, acc.rails,
                                  f'{samples / (RATE * elapsed):.6f}',
                                  drops - previous_drops, drops, reader.queue.qsize()] +
                           [f'{v:.8e}' for v in acc.values()])
                if now - last_health >= 60:
                    health.write(end, [end.isoformat(), session, *telemetry()])
                    last_health = now
                acc = Accumulator()
                start, tick, previous_drops = end, now, drops
    finally:
        reader.close()
        logging.info('Session %s application dropped blocks: %d', session, reader.dropped)
        data.close(); health.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path.home() / 'BRO/monitoring')
    parser.add_argument('--device-index', type=int, default=0)
    args = parser.parse_args()
    from rtlsdr import RtlSdr
    root = args.data_dir.expanduser(); root.mkdir(parents=True, exist_ok=True)
    logging.Formatter.converter = time.gmtime
    logging.basicConfig(level=logging.INFO, format='%(asctime)sZ %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(root / 'receiver.log'), logging.StreamHandler()])
    logging.Formatter.converter = time.gmtime
    lock = (root / '.monitor.lock').open('w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
    (root / 'sessions').mkdir(exist_ok=True)
    events = root / 'events.csv'
    if not events.exists():
        events.write_text('utc,event,details\n')
    while not STOP:
        sdr = None
        session = uuid.uuid4().hex
        try:
            sdr = RtlSdr(device_index=args.device_index)
            sdr.sample_rate = RATE
            sdr.center_freq = CENTER
            sdr.gain = GAIN
            sdr.set_agc_mode(False)
            if hasattr(sdr, "set_direct_sampling"):
                sdr.set_direct_sampling(0)
            # Bias tee and direct sampling are off on a fresh standard device open.
            # Explicitly disable bias tee where the installed binding supports it.
            if hasattr(sdr, 'set_bias_tee'):
                sdr.set_bias_tee(False)
            metadata = dict(version=VERSION, session=session, started_utc=utc_now().isoformat(),
                            center_hz=int(sdr.center_freq), sample_rate=int(sdr.sample_rate),
                            gain_db=float(sdr.gain), device_index=args.device_index,
                            fft=FFT, window='symmetric Hann', interval_s=INTERVAL,
                            frequencies_hz=FREQ.tolist(), units='relative linear power per FFT bin',
                            read_mode='async FIFO', queue_capacity_blocks=QUEUE_SIZE,
                            antenna='approx. 17 m outdoor wire, E-W, approx. 3 m AGL',
                            site='Bieniewiec, Poland', numpy_version=np.__version__,
                            calibration='none', audio=False)
            if metadata['center_hz'] != CENTER or metadata['sample_rate'] != RATE or abs(metadata['gain_db'] - GAIN) > 0.05:
                raise RuntimeError(f'Unexpected receiver settings: {metadata}')
            (root / 'sessions' / f'{session}.json').write_text(json.dumps(metadata, indent=2) + '\n')
            logging.info('Session %s started', session)
            # Discard initial buffered samples; no claim of thermal stabilization.
            observe(root, sdr, session)
        except Exception:
            logging.exception('Session %s failed; retry in 10 seconds', session)
        finally:
            if sdr is not None:
                sdr.close()
            logging.info('Session %s ended', session)
        for _ in range(10):
            if STOP:
                break
            time.sleep(1)
    lock.close()


if __name__ == '__main__':
    main()
