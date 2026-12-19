#!/usr/bin/env python3
"""BRO relative-power radiometer. No absolute calibration is implied."""
import argparse
import csv
import datetime as dt
import fcntl
import hashlib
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

VERSION = '1.2.0'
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


def spectra(raw, diagnostics=False):
    """Convert unsigned interleaved IQ to window-normalized relative power."""
    u = np.frombuffer(raw, dtype=np.uint8)
    if u.size != 2 * BLOCK:
        raise IOError(f'Short IQ read: {u.size} bytes')
    clipped = np.count_nonzero((u == 0) | (u == 255))
    x = (u.astype(np.float32) - 127.5) / 128
    z = x[::2] + 1j * x[1::2]
    f = np.fft.fft(z.reshape(-1, FFT) * WINDOW, axis=1)
    p = np.abs(f[:, OFFSETS % FFT]) ** 2 / NORM
    if diagnostics:
        # x uses ADC codes centered on 127.5 and divided by 128.
        # Summarize all IQ samples, not only the retained 300 kHz.
        # Separate strided reductions avoid slow axis-0 matrix reductions.
        # Squares of these binary-scaled 8-bit values are exactly representable in float32.
        i, q = x[::2], x[1::2]
        moments = (np.array([i.sum(dtype=np.float64), q.sum(dtype=np.float64)]),
                   np.array([(i*i).sum(dtype=np.float64), (q*q).sum(dtype=np.float64)]),
                   np.array([max(abs(i.min()), abs(i.max())),
                             max(abs(q.min()), abs(q.max()))]))
        return p, int(clipped), moments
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


ADC_HEADER = ['start_utc', 'end_utc', 'session', 'config_id', 'mode', 'iq_samples',
              'i_dc_codes', 'q_dc_codes', 'i_rms_codes', 'q_rms_codes',
              'i_std_codes', 'q_std_codes', 'i_peak_codes', 'q_peak_codes']


def event(path, kind, details):
    with path.open('a', newline='', encoding='utf-8') as f:
        csv.writer(f).writerow([utc_now().isoformat(), kind,
                                json.dumps(details, separators=(',', ':'))])


def config_id(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def supported_gain(requested, gains):
    matches = [float(g) for g in gains if abs(float(g) - requested) < 0.05]
    if len(matches) != 1:
        raise ValueError(f'Unsupported gain {requested}; available: {gains}')
    return matches[0]


class ADCSummary:
    def __init__(self):
        self.sum = np.zeros(2)
        self.squares = np.zeros(2)
        self.peak = np.zeros(2)
        self.samples = 0

    def add(self, moments, samples):
        total, squares, peak = moments
        self.sum += total
        self.squares += squares
        self.peak = np.maximum(self.peak, peak)
        self.samples += samples

    def values(self):
        mean = self.sum / self.samples
        square = self.squares / self.samples
        # RMS about midscale, std about the measured mean, all in raw ADC codes.
        return 128 * np.r_[mean, np.sqrt(square),
                           np.sqrt(np.maximum(square - mean**2, 0)), self.peak]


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


def observe(root, sdr, session, metadata):
    header = ['start_utc', 'end_utc', 'session', 'elapsed_s', 'fft_count',
              'iq_samples', 'adc_rail_count', 'coverage_ratio', 'dropped_blocks',
              'dropped_blocks_total', 'queue_depth']
    for stat in ('mean', 'std', 'max'):
        header += [f'{stat}_{f}_rel' for f in FREQ]
    data = DailyCSV(root / 'spectrum', header)
    adc = DailyCSV(root / 'adc', ADC_HEADER)
    health = DailyCSV(root / 'telemetry', ['utc', 'session', 'thermal_zones_c', 'load_1m', 'ntp_sync'])
    reader = AsyncIQ(sdr)
    acc = Accumulator()
    adc_acc = ADCSummary()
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
            p, clipped, moments = spectra(raw, diagnostics=True)
            acc.add(p, clipped)
            adc_acc.add(moments, len(p)*FFT)
            elapsed = now - tick
            if elapsed >= INTERVAL:
                samples = acc.count * FFT
                data.write(start, [start.isoformat(), end.isoformat(), session,
                                  f'{elapsed:.6f}', acc.count, samples, acc.rails,
                                  f'{samples / (RATE * elapsed):.6f}',
                                  drops - previous_drops, drops, reader.queue.qsize()] +
                           [f'{v:.8e}' for v in acc.values()])
                # Spectrum is authoritative. A crash between writes may leave missing ADC metadata.
                adc.write(start, [start.isoformat(), end.isoformat(), session,
                                  metadata['config_id'], metadata['mode'], samples] +
                          [f'{v:.8e}' for v in adc_acc.values()])
                if now - last_health >= 60:
                    health.write(end, [end.isoformat(), session, *telemetry()])
                    last_health = now
                acc = Accumulator()
                adc_acc = ADCSummary()
                start, tick, previous_drops = end, now, drops
    finally:
        reader.close()
        logging.info('Session %s application dropped blocks: %d', session, reader.dropped)
        data.close(); adc.close(); health.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=Path.home() / 'BRO/monitoring')
    parser.add_argument('--device-index', type=int, default=0)
    parser.add_argument('--gain-db', type=float, default=GAIN, help='Fixed supported tuner gain (dB)')
    parser.add_argument('--mode', choices=('observation', 'gain_test', 'hardware_test'), default='observation')
    parser.add_argument('--hardware-config', default='unspecified', help='Stable label for antenna, USB and power configuration; change with hardware')
    parser.add_argument('--antenna', default='approx. 17 m outdoor wire, E-W, approx. 3 m AGL',
                        help='Actual antenna description; update when changed')
    args = parser.parse_args()
    if not np.isfinite(args.gain_db) or not args.hardware_config.strip():
        parser.error('Invalid gain or hardware configuration label')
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
        session_started = False
        session = uuid.uuid4().hex
        try:
            sdr = RtlSdr(device_index=args.device_index)
            sdr.sample_rate = RATE
            sdr.center_freq = CENTER
            try:
                selected_gain = supported_gain(args.gain_db, sdr.valid_gains_db)
            except ValueError as exc:
                parser.error(str(exc))
            sdr.gain = selected_gain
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
                            antenna=args.antenna,
                            site='Bieniewiec, Poland', numpy_version=np.__version__,
                            calibration='none', audio=False)
            config = dict(acquisition_version=VERSION, hardware_config=args.hardware_config, antenna=args.antenna,
                          tuner_center_hz=metadata['center_hz'], analysis_center_hz=49_550_000,
                          sample_rate=metadata['sample_rate'], gain_db=metadata['gain_db'],
                          fft=FFT, window=metadata['window'], agc=False, direct_sampling=False,
                          bias_tee=False, frequencies_hz=FREQ.tolist(),
                          device_index=args.device_index)
            metadata.update(config=config, config_id=config_id(config), mode=args.mode,
                            analysis_center_hz=49_550_000, adc_schema='bro.adc/1')
            if metadata['center_hz'] != CENTER or metadata['sample_rate'] != RATE or abs(metadata['gain_db'] - selected_gain) > 0.05:
                raise RuntimeError(f'Unexpected receiver settings: {metadata}')
            (root / 'sessions' / f'{session}.json').write_text(json.dumps(metadata, indent=2) + '\n')
            event(events, 'session_start', dict(session=session, config_id=metadata['config_id'],
                                                gain_db=metadata['gain_db'], mode=metadata['mode']))
            session_started = True
            logging.info('Session %s started', session)
            # Discard initial buffered samples; no claim of thermal stabilization.
            observe(root, sdr, session, metadata)
        except Exception:
            logging.exception('Session %s failed; retry in 10 seconds', session)
        finally:
            if sdr is not None:
                sdr.close()
            if session_started:
                event(events, 'session_end', dict(session=session, config_id=metadata['config_id']))
            logging.info('Session %s ended', session)
        for _ in range(10):
            if STOP:
                break
            time.sleep(1)
    lock.close()


if __name__ == '__main__':
    main()
