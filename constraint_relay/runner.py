"""Absolute hook entry point. The working directory may be an unrelated repo."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from constraint_relay.cli import main
    raise SystemExit(main())
