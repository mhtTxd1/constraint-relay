"""Windows portable application. All command-line options remain available."""
import sys
from constraint_relay.cli import main

if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.argv.append("setup")
    raise SystemExit(main())
