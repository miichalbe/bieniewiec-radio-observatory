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
from astronomy import astronomy
from diagnostics import narrowband
from build_profile import make_profile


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

    def test_astronomy(self):
        day = dt.datetime(2026,12,17,tzinfo=a.UTC)
        t = round(day.timestamp()*a.US)
        starts = np.array([t,t+86400*a.US])
        lst, altitude, warnings = astronomy(starts, starts+10*a.US)
        self.assertAlmostEqual((lst[1]-lst[0])%24, .06571, places=4)
        self.assertTrue(np.all(altitude < 0))
        self.assertTrue(np.all((lst >= 0) & (lst < 24)))

    def test_narrowband_persistence(self):
        n = 70
        starts = np.arange(n)*10240000
        means = np.ones((n,300))
        means[64:66,100:102] *= 10
        means[68,150] *= 10 # isolated; no report
        rows = list(narrowband(starts, starts+10240000, np.repeat("s",n),
                    means, np.zeros(n), np.ones(n,bool), np.zeros(n,bool), a.FREQ, a.MASK))
        self.assertEqual([r[0] for r in rows],[64,65])
        self.assertEqual(rows[0][1:3], (a.FREQ[100],a.FREQ[101]))

    def test_mixed_versions_and_test_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,out = Path(tmp)/"raw",Path(tmp)/"out"
            day=dt.date(2026,12,17)
            p=fixture(root,day)
            with p.open() as f:
                rows=list(csv.reader(f))[1:]
            session="b"*32
            meta=json.loads((root/"sessions"/("a"*32+".json")).read_text())
            meta.update(session=session,version="1.2.0",gain_db=28.0,mode="gain_test",
                        adc_schema="bro.adc/1")
            config=dict(acquisition_version="1.2.0",hardware_config="ups",
                        gain_db=28.0,tuner_center_hz=meta["center_hz"],sample_rate=meta["sample_rate"],
                        frequencies_hz=meta["frequencies_hz"],fft=meta["fft"])
            meta.update(config=config,config_id=a.sha(json.dumps(config,sort_keys=True,
                                                           separators=(",",":")).encode()))
            (root/"sessions"/f"{session}.json").write_text(json.dumps(meta))
            row=rows[-1].copy()
            start=a.parsed_time(row[1]); end=start+dt.timedelta(seconds=a.CADENCE)
            row[:3]=[start.isoformat(),end.isoformat(),session]
            with p.open("a",newline="") as f: csv.writer(f).writerow(row)
            (root/"adc").mkdir()
            a.write_csv(root/"adc"/p.name,a.ADC_HEADER,
                      [[*row[:3],meta["config_id"],meta["mode"],int(row[5]),0,0,8,8,8,8,20,20]])
            target=a.analyze_day(root,out,day)
            summary=json.loads((target/"digest"/"summary.json").read_text())
            self.assertEqual(summary["records"],66)
            self.assertEqual(summary["eligible_records"],65)
            self.assertEqual(summary["adc_diagnostics_records"],1)
            self.assertEqual(summary["test_mode_records"],1)
            with (target/"digest"/"background.csv").open() as f: bg=list(csv.DictReader(f))
            self.assertEqual(bg[-1]["quality_ok"],"0")
            self.assertEqual(bg[-1]["acquisition_quality_ok"],"1")
            self.assertEqual(bg[-1]["adc_diagnostics_available"],"1")
            self.assertEqual(bg[0]["adc_diagnostics_available"],"0")
            self.assertEqual(bg[-1]["config_id"],meta["config_id"])
            self.assertEqual(pq.read_table(target/"spectrum.parquet").num_columns,911)
            # Archive remains readable by Publisher 1.0.
            digest=target/f"BRO_{day}_digest.zip"
            profile=make_profile([digest],out/"profiles")
            t=pq.read_table(profile/"lst_profile.parquet")
            self.assertEqual(sum(t["records"].to_pylist()),65)
            self.assertEqual(set(t["config_known"].to_pylist()),{False})
            with self.assertRaises(ValueError): make_profile([digest,digest],out/"profiles")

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
