import unittest
from backend.records import compare, validate

def run(items, **changes):
    r = {"run_id": "r", "commit_sha": "a"*40, "status": "success",
         "conditions": dict(dataset_sha256="a", corpus_sha256="b", grader_sha256="c", environment_id="local", mode="offline"),
         "items": [{"item_id": key, "outcome": value} for key, value in items]}
    r.update(changes)
    return r

class CompareTest(unittest.TestCase):
    def test_transitions(self):
        a = run([("1","fail"),("2","pass"),("3","pass"),("4","fail"),("5",None)])
        b = run([("1","pass"),("2","fail"),("3","pass"),("4","fail"),("6","pass")])
        self.assertEqual(compare(a,b)["counts"], dict(improved=1,regressed=1,stable_pass=1,stable_fail=1,missing=2))
    def test_mismatch(self):
        a, b = run([]), run([])
        b["conditions"]["mode"] = "live"
        self.assertFalse(compare(a,b)["comparable"])
        self.assertIsNone(compare(a,b)["counts"])
    def test_missing_condition(self):
        a,b=run([]),run([])
        del b["conditions"]["grader_sha256"]
        self.assertFalse(compare(a,b)["comparable"])
    def test_failed_run(self):
        self.assertFalse(compare(run([]),run([],status="failed"))["comparable"])
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            validate(run([("1","pass"),("1","fail")]))
    def test_unknown_not_failure(self):
        self.assertEqual(compare(run([("1",None)]),run([("1","fail")]))["counts"]["missing"],1)
    def test_metrics_require_same_definition(self):
        a,b=run([]),run([])
        a["metrics"]={"accuracy":{"value":0.5,"unit":"ratio","definition":"v1"}}
        b["metrics"]={"accuracy":{"value":0.75,"unit":"ratio","definition":"v1"}}
        self.assertEqual(compare(a,b)["metrics"][0]["delta"],0.25)
        b["metrics"]["accuracy"]["definition"]="v2"
        self.assertIsNone(compare(a,b)["metrics"][0]["delta"])
    def test_invalid_sha(self):
        with self.assertRaises(ValueError):
            validate(run([],commit_sha="abc"))

if __name__ == "__main__":
    unittest.main()
