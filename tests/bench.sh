#!/bin/sh
# Score the engine across conditions (about 7 minutes).
cd "$(dirname "$0")/.."
S=${1:-30}
for L in 0 2 3; do python3 tests/sim_hard.py Precision $S --level $L | tail -1; done
python3 tests/sim_hard.py Precision $S --level 2 --shift 12 | tail -1
for L in 2 3; do python3 tests/sim_hard.py Lines $S --level $L | tail -1; done
python3 tests/sim_hard.py Manual $S --level 2 | tail -1
