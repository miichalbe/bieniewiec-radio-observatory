import csv
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import numpy as np
import pyarrow.parquet as pq

import analyze as a
from extract_window import extract


def fixture(root, day):
    start = dt.datetime.combine(day, dt.time(12), a.UTC)
    session = "a" * 32
    meta = {"session": session, "frequencies_hz": a.FREQ.tolist(), "fft": 2048,
            "sample_rate": 2_048_000, "center_hz": 49_850_000,
            "units": "relative linear power per FFT bin", "version": "1.1.0",
            "started_utc": (start-dt.timedelta(hours=1)).isoformat(), "gain_db": 20.7}
    (root / "sessions").mkdir(parents=True)
    (root / "sessions" / f"{session}.json").write_text(json.dumps(meta))
    (root / "spectrum").mkdir()
    p = root / "spectrum" / f"BRO_{day}.csv"
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(a.HEADER)
        for i in range(65):
            end = start + dt.timedelta(seconds=a.CADENCE)
            means = np.full(300, 1e-8)
            means[194] = 100
            maxima = means*10
            if i == 64:
                maxima[:80] *= 100
            w.writerow([start.isoformat(), end.isoformat(), session, a.CADENCE, 10240,
                        20971520, 0, 1, 0, 0, 0, *means, *means, *maxima])
            start = end
    return p


class AnalyzerTests(unittest.TestCase):
    def test_pooled_moments(self):
        mean, std, maximum = a.grouped_spectrum(np.array([[1.], [3.]]),
            np.array([[0.], [0.]]), np.array([[1.], [3.]]), np.array([1, 3]))
        np.testing.assert_allclose(mean, [2.5])
        np.testing.assert_allclose(std, [np.sqrt(.75)])
        np.testing.assert_allclose(maximum, [3.])

    def test_group_sessions(self):
        groups = list(a.groups(np.array([1, 2, 3]), np.array(["a", "b", "a"]), 300))
        self.assertEqual(len(groups), 2)
        np.testing.assert_array_equal(groups[0][2], [0, 2])

    def test_partial_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.csv"
            p.write_bytes(b"a,b\n1,2\n3,")
            with self.assertRaises(ValueError):
                a.read_prefix(p)
            self.assertEqual(a.read_prefix(p, True), b"a,b\n1,2\n")

    def test_bad_schema(self):
        with self.assertRaises(ValueError):
            a.parse_spectrum(b"date,power\n2026-12-17,1\n")

    def test_period_fit(self):
        t = np.arange(351) * a.CADENCE
        times = np.rint(t*a.US).astype(np.int64)
        rows = list(a.periodicity(times, np.repeat("a", len(t)),
                                  -80 + .25*np.sin(2*np.pi*t/125), np.ones(len(t), bool)))
        self.assertAlmostEqual(rows[0][4], 125, delta=1)
        self.assertAlmostEqual(rows[0][5], .5, delta=.01)

    def test_roundtrip_digest_and_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp)/"raw", Path(tmp)/"out"
            day = dt.date(2026, 12, 17)
            p = fixture(root, day)
            original = p.read_bytes()
            target = a.analyze_day(root, out, day)
            restored = pq.read_table(target/"spectrum.parquet", use_threads=False)
            self.assertTrue(restored.equals(a.parse_spectrum(original), check_metadata=True))
            summary = json.loads((target/"digest/summary.json").read_text())
            self.assertEqual(summary["candidate_records"], 1)
            self.assertAlmostEqual(summary["background_median_db_rel"], -80)
            self.assertEqual(summary["eligible_records"], 65)
            window = out / "window.parquet"
            n = extract([target / "spectrum.parquet"], a.parsed_time(f"{day}T12:05:00Z"), 1, window)
            self.assertGreater(n, 0)
            self.assertLess(n, 65)
            self.assertEqual(pq.read_table(window).num_rows, n)
            with self.assertRaises(FileExistsError):
                extract([target / "spectrum.parquet"], a.parsed_time(f"{day}T12:05:00Z"), 1, window)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(a.analyze_day(root, out, day), target)
            with zipfile.ZipFile(target/f"BRO_{day}_digest.zip") as z:
                self.assertIsNone(z.testzip())
                self.assertIn("spectrum_5min.parquet", z.namelist())
            (target/"digest/background.csv").write_text("changed")
            with self.assertRaises(RuntimeError):
                a.analyze_day(root, out, day)


if __name__ == "__main__":
    unittest.main()
