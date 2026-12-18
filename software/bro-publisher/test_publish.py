import datetime as dt
import tempfile
import unittest
from pathlib import Path
import matplotlib.pyplot as plt
from publish import candidate_groups, save_png, write_json, UTC, DAY_BUDGET

def row(seconds, peak, session="a"):
    t=dt.datetime(2026,12,17,tzinfo=UTC)+dt.timedelta(seconds=seconds)
    return {"start_utc":t.isoformat(),"end_utc":(t+dt.timedelta(seconds=10)).isoformat(),
            "session":session,"max_excess_db":str(peak)}

class PublisherTests(unittest.TestCase):
    def test_group_rank_cap(self):
        parts,n=candidate_groups([row(0,12),row(10,18),row(100,10),row(200,20),
                                  row(300,30),row(400,25)])
        self.assertEqual(n,5)
        self.assertEqual(len(parts),3)
        self.assertEqual([float(g[0]["max_excess_db"]) for g in parts],[20,30,25])

    def test_sessions_separate(self):
        groups,n=candidate_groups([row(0,15),row(10,17,"b")])
        self.assertEqual(n,2)

    def test_png_budget(self):
        with tempfile.TemporaryDirectory() as d:
            fig,ax=plt.subplots()
            ax.plot([0,1],[1,0])
            p=Path(d)/"test.png"
            self.assertLess(save_png(fig,p,DAY_BUDGET),DAY_BUDGET)
            self.assertTrue(p.read_bytes().startswith(b"\x89PNG"))

    def test_json_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"summary.json"
            write_json(p,{"a":1})
            before=p.stat().st_mtime_ns
            write_json(p,{"a":1})
            self.assertEqual(before,p.stat().st_mtime_ns)

if __name__=="__main__":
    unittest.main()
