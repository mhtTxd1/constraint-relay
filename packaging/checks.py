"""Run all suites with concise GitHub job annotations for failed cases."""
from pathlib import Path
import os
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    if not suite.countTestCases():
        raise RuntimeError("No regression tests discovered")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for case, traceback in result.errors + result.failures:
            tail = traceback.strip().splitlines()[-1][:300]
            message = (case.id() + " " + tail).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print("::error::" + message)
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
