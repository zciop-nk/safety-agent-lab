import unittest
from backend.records import overview, compare
from test_records import run

def pr(n,sha):
    return {"number":n,"merged_at":f"2026-12-03T00:00:0{n}Z","merge_commit_sha":sha}

class OverviewTest(unittest.TestCase):
    def test_latest_pair_no_fallback(self):
        h={"pulls":[pr(1,"a"*40),pr(3,"c"*40),pr(2,"b"*40)]}
        out=overview(h,[run([],commit_sha="a"*40),run([],commit_sha="b"*40)])
        self.assertEqual(out["current"]["number"],3)
        self.assertEqual(out["previous"]["number"],2)
        self.assertEqual(out["current_runs"],0)
        self.assertIsNone(out["pairs"][0]["result"])
    def test_pair_and_unambiguous(self):
        h={"pulls":[pr(1,"a"*40),pr(2,"b"*40)]}
        a=run([("1","fail")],run_id="a",dataset_id="dev30")
        b=run([("1","pass")],run_id="b",commit_sha="b"*40,dataset_id="dev30")
        self.assertEqual(overview(h,[a,b])["pairs"][0]["result"]["counts"]["improved"],1)
        self.assertIsNone(overview(h,[a,b,dict(b,run_id="c")])["pairs"][0]["result"])
    def test_first_merge(self):
        self.assertIsNone(overview({"pulls":[pr(1,"a"*40)]},[])["previous"])
    def test_mismatch_raw_only(self):
        a=run([("1","pass")]);b=run([("1","fail")])
        b["conditions"]["mode"]="live"
        a["metrics"]={"accuracy":{"value":1,"unit":"ratio","definition":"v1"}}
        b["metrics"]={"accuracy":{"value":0,"unit":"ratio","definition":"v1"}}
        result=compare(a,b)
        self.assertIsNone(result["metrics"][0]["delta"])
        self.assertIsNone(result["items"][0]["state"])
        self.assertEqual(result["items"][0]["a"]["outcome"],"pass")
    def test_stale_diff(self):
        h={"pulls":[pr(1,"a"*40),pr(2,"b"*40)],"latest_change":{"a":"x","b":"y"}}
        self.assertIsNone(overview(h,[])["change"])
