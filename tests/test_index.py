import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
import index


class HandlerTest(unittest.TestCase):
    def test_returns_the_running_version(self):
        response = index.handler({}, SimpleNamespace(function_version="7"))
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"])["version"], "v7")


if __name__ == "__main__":
    unittest.main()
