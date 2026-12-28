import io
import json
import random
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import canary


class FakeLambda:
    """Behaves like a weighted alias. `broken` maps a version to a failure type."""

    def __init__(self, broken=None):
        self.version, self.weights = "1", {}
        self.broken = broken or {}
        self.history = []
        self.random = random.Random(1)
        self.lock = threading.Lock()

    def get_alias(self, **_):
        return {"FunctionVersion": self.version}

    def update_alias(self, FunctionVersion, RoutingConfig, **_):
        self.version = FunctionVersion
        self.weights = RoutingConfig["AdditionalVersionWeights"]
        self.history.append((self.version, dict(self.weights)))

    def invoke(self, **_):
        version = self.version
        with self.lock:
            for other, weight in self.weights.items():
                if self.random.random() < weight:
                    version = other
        failure = self.broken.get(version)
        status = 500 if failure == "status" else 200
        response = {
            "ExecutedVersion": version,
            "Payload": io.BytesIO(json.dumps({"statusCode": status}).encode()),
        }
        if failure == "crash":
            response["FunctionError"] = "Unhandled"
        return response


def run(client, version="2", sleep=lambda _: None):
    canary.deploy(client, "demo", "live", version, 0, sleep=sleep)


class CanaryTest(unittest.TestCase):
    def test_healthy_version_goes_through_every_stage(self):
        client = FakeLambda()
        run(client)
        self.assertEqual(
            client.history, [("1", {"2": 0.05}), ("1", {"2": 0.25}), ("2", {})]
        )

    def test_broken_version_is_rolled_back_at_the_first_stage(self):
        for failure in ("crash", "status"):
            with self.subTest(failure):
                client = FakeLambda({"2": failure})
                with self.assertRaises(canary.CanaryFailed):
                    run(client)
                self.assertEqual(client.history, [("1", {"2": 0.05}), ("1", {})])

    def test_failure_at_100_percent_returns_to_the_old_version(self):
        client = FakeLambda()

        def break_at_full_traffic(_):
            if client.version == "2":
                client.broken["2"] = "crash"

        with self.assertRaises(canary.CanaryFailed):
            run(client, sleep=break_at_full_traffic)
        self.assertEqual(client.history[-2:], [("2", {}), ("1", {})])

    def test_cancelled_run_is_rolled_back(self):
        client = FakeLambda()

        def cancel(_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            run(client, sleep=cancel)
        self.assertEqual(client.history[-1], ("1", {}))

    def test_canary_without_traffic_is_rolled_back(self):
        client = FakeLambda()
        client.random.random = lambda: 1.0
        with self.assertRaises(canary.CanaryFailed):
            run(client)
        self.assertEqual(client.history[-1], ("1", {}))

    def test_same_version_changes_nothing(self):
        client = FakeLambda()
        run(client, version="1")
        self.assertEqual(client.history, [])


if __name__ == "__main__":
    unittest.main()
