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

import numpy as np

VERSION = '1.0.0'
CENTER = 49_550_000
RATE = 2_048_000
FFT = 2048
GAIN = 20.7
INTERVAL = 10
BLOCK = 256 * FFT
OFFSETS = np.arange(-150, 150)
OFFSETS = OFFSETS[OFFSETS != 0]  # Exclude the zero-IF channel.
FREQ = CENTER + OFFSETS * (RATE // FFT)
WINDOW = np.hanning(FFT).astype(np.float32)
NORM = FFT * np.sum(WINDOW ** 2)
UTC = dt.timezone.utc
STOP = False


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


def observe(root, sdr, session):
    header = ['start_utc', 'end_utc', 'session', 'elapsed_s', 'fft_count',
              'iq_samples', 'adc_rail_count', 'coverage_ratio']
    header += [f'mean_{f}_rel' for f in FREQ]
    header += [f'std_{f}_rel' for f in FREQ]
    data = DailyCSV(root / 'spectrum', header)
    health = DailyCSV(root / 'telemetry', ['utc', 'session', 'thermal_zones_c', 'load_1m', 'ntp_sync'])
    total = np.zeros(len(FREQ)); squares = total.copy()
    count = rails = 0
    start = utc_now(); tick = time.monotonic(); last_health = -float('inf')
    try:
        while not STOP:
            p, clipped = spectra(sdr.read_bytes(2 * BLOCK))
            total += p.sum(axis=0, dtype=np.float64)
            squares += np.square(p).sum(axis=0, dtype=np.float64)
            count += len(p); rails += clipped
            now = time.monotonic()
            elapsed = now - tick
            if elapsed >= INTERVAL or STOP:
                end = utc_now()
                mean = total / count
                std = np.sqrt(np.maximum(squares / count - mean**2, 0))
                samples = count * FFT
                data.write(start, [start.isoformat(), end.isoformat(), session,
                                  f'{elapsed:.6f}', count, samples, rails,
                                  f'{samples / (RATE * elapsed):.6f}'] +
                           [f'{v:.8e}' for v in np.concatenate((mean, std))])
                if now - last_health >= 60:
                    health.write(end, [end.isoformat(), session, *telemetry()])
                    last_health = now
                total.fill(0); squares.fill(0); count = rails = 0
                start = end; tick = now
    finally:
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
                            antenna='approx. 17 m outdoor wire, E-W, approx. 3 m AGL',
                            site='Bieniewiec, Poland', numpy_version=np.__version__,
                            calibration='none', audio=False)
            if metadata['center_hz'] != CENTER or metadata['sample_rate'] != RATE or abs(metadata['gain_db'] - GAIN) > 0.05:
                raise RuntimeError(f'Unexpected receiver settings: {metadata}')
            (root / 'sessions' / f'{session}.json').write_text(json.dumps(metadata, indent=2) + '\n')
            logging.info('Session %s started', session)
            # Discard initial buffered samples; no claim of thermal stabilization.
            sdr.read_bytes(2 * BLOCK)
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
