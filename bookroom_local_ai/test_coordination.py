import unittest
from coordination import task_envelope, benchmark_summary
class Coordination(unittest.TestCase):
    def test_durable_identity(self):
        args=("https://github.com/Wood468/Bookroom/issues/1","a"*40,"development_review","synthetic")
        a=task_envelope(*args)
        self.assertEqual(a,task_envelope(*args))
        self.assertFalse(a["paid_fallback"])
        self.assertNotEqual(a["task_id"],task_envelope(*args[:-1],"changed")["task_id"])
    def test_reject_repository_and_mutable_ref(self):
        for issue,commit in [("https://evil.example/issues/1","a"*40),("https://github.com/Wood468/Bookroom/issues/1","main")]:
            with self.assertRaises(ValueError): task_envelope(issue,commit,"benchmark","x")
    def test_measured_summary(self):
        self.assertEqual(benchmark_summary([dict(output={"status":"ok"},seconds=2,eval_count=10,eval_duration=1000000000)])["mean_tokens_per_second"],10)
    def test_reject_invented_or_invalid_metrics(self):
        for samples in ([],[dict(output={"status":"ok"},seconds=float("nan"),eval_count=10,eval_duration=1)]):
            with self.assertRaises(ValueError): benchmark_summary(samples)
