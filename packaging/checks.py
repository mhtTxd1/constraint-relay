"""Run all suites with concise GitHub job annotations for failed cases."""
from pathlib import Path
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def report(message):
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print("::error::" + message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"))


def run(suite):
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    for case, traceback in result.errors + result.failures:
        report(case.id() + " " + traceback.strip().splitlines()[-1][:300])
    return result.wasSuccessful()


def main():
    loader = unittest.defaultTestLoader
    all_tests = list(cases(loader.discover(str(ROOT / "tests"))))
    if not all_tests:
        raise RuntimeError("No regression tests discovered")
    # Tk/Tcl interpreters are bound to the creating thread. Keep native GUI
    # tests separate from thread-based HTTP tests and from other Tk roots.
    from test_setup import NativeWindowTests
    windows = [case for case in all_tests if isinstance(case, NativeWindowTests)]
    if not windows:
        raise RuntimeError("No native launcher tests discovered")
    if len(sys.argv) == 3 and sys.argv[1] == "--window":
        case, = [case for case in windows if case.id() == sys.argv[2]]
        return int(not run(unittest.TestSuite([case])))
    success = run(unittest.TestSuite(c for c in all_tests if not isinstance(c, NativeWindowTests)))
    for case in windows:
        child = subprocess.run(
            [sys.executable, "-B", "-X", "faulthandler", __file__, "--window", case.id()],
            capture_output=True, encoding="utf-8", errors="replace",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )
        print(child.stdout, end="")
        print(child.stderr, end="", file=sys.stderr)
        if child.returncode:
            success = False
            if child.returncode != 1:
                report(f"{case.id()} exited {child.returncode}: {child.stderr[:320]}")
    print(f"Checked {len(all_tests)} tests including {len(windows)} isolated window tests.")
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
