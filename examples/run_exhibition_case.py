#!/usr/bin/env python3
"""Run the exhibition label stamp/rotation acceptance scenario.

Usage:
    python examples/run_exhibition_case.py [OUTPUT_DIR]

The default output is /workspace/build/exhibition-label-case.  The script uses
only the Python standard library plus the repository's declarative grid studio.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from subtitle_studio.labels.demo import DEFAULT_OUTPUT, run_demo  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    report = run_demo(out, reset=True, verbose=True)
    print(f"\nReport JSON: {out / 'case-report.json'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
