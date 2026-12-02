#!/bin/sh
set -eu
cd "$(dirname "$0")"

echo "== Generate and run exhibition label acceptance case =="
python3 examples/run_exhibition_case.py build/exhibition-label-case

echo "== Third-party artifact verification =="
python3 -m subtitle_studio label-verify build/exhibition-label-case --format text

echo "== Unit tests for label subsystem and original studio =="
python3 -m unittest discover -s tests -q
