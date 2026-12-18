"""Deterministic benchmark accounting, no real model or live connection."""
import unittest
from benchmark_qwen3 import run, plan, MODEL, CASES, REPEATS
from gateway import TASKS

class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.time = 0
    def clock(self):
        self.time += 2
        return self.time
    def evaluator(self, kind, data):
        self.calls.append((kind, data))
        output = {"status": "ok"} if kind == "benchmark" else {"suggestions": []}
        return {"output": output, "seconds": 99, "eval_count": 20, "eval_duration": 2000000000}
    def run_fixture(self, evaluator=None, **options):
        args = {"model": MODEL, "disposable_verified": True, "evidence_kind": "synthetic_fixture",
                "clock": self.clock}
        args.update(options)
        return run(evaluator or self.evaluator, **args)
    def test_warmup_excluded_and_measured_elapsed_not_reported_seconds(self):
        result = self.run_fixture()
        self.assertEqual(result["sample_count"], len(CASES)*REPEATS)
        self.assertEqual(len(self.calls), len(CASES)*REPEATS+1)
        self.assertEqual(result["p95_seconds"], 2)
        self.assertEqual(result["median_seconds"], 2)
        self.assertEqual(result["samples"][0]["tokens_per_second"], 10)
        self.assertEqual(result["evidence_kind"], "synthetic_fixture")
        self.assertTrue(any(s["semantic_review_required"] for s in result["samples"]))
    def test_guard_blocks_unknown_model_or_unverified_runtime(self):
        for options in ({"model": "cloud"}, {"disposable_verified": False},
                        {"evidence_kind": "unverified"}):
            with self.assertRaises(ValueError):
                self.run_fixture(**options)
        self.assertEqual(self.calls, [])
    def test_bad_result_or_metrics_rejected(self):
        for value in (True, -1, "twenty"):
            with self.assertRaises(ValueError):
                self.run_fixture(lambda *args: {**self.evaluator(*args), "eval_count": value})
        with self.assertRaises(ValueError):
            self.run_fixture(lambda *args: {**self.evaluator(*args), "output": {"status": "bad"}})
    def test_plan_uses_only_allowed_tasks(self):
        self.assertEqual(plan()["model"], MODEL)
        self.assertTrue(all(case[1] in TASKS for case in plan()["cases"]))

    def test_real_benchmark_rejects_missing_or_zero_generation_metrics(self):
        for count, duration in ((None,None),(0,1000000000),(10,0)):
            with self.assertRaises(ValueError):
                self.run_fixture(lambda *args: {**self.evaluator(*args),"eval_count":count,"eval_duration":duration},
                                 evidence_kind="operator_attested_disposable_model")
