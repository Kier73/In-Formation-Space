"""Allow running `python -m ifs_verify`."""
from __future__ import annotations

import sys

from ifs_verify.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
