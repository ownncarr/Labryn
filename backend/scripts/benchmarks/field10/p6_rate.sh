#!/usr/bin/env bash
# THE RATE ARM. Same A/B, cheap enough to repeat.
#
# WHY: two runs per model cannot measure a rate, and the user's bar is a rate.
# The 120b arm above costs ~9 minutes a run, so n there is 4 per arm at best.
# This arm moves the BINDING CONSTRAINT instead of the model: `gpt-oss-20b`
# took 11 steps unclocked, so a ceiling of 8 binds on it the way 18 binds on
# the 120b -- and at ~12 s/step it costs ~100 s a run, so the same A/B can be
# repeated often enough to divide.
#
# It tests exactly one thing: when the ceiling WILL bind, does a model that is
# told where it stands conclude before it, and does a model that is not?
# It is NOT a claim about the 120b; the 120b arm is the claim about the 120b.
#
# TRIMMED from 4 repeats to 2 (16 runs to 8) once the 120b arm had already
# settled the mechanism: the marginal value of repeat 3 is a tighter rate on a
# question the headline no longer turns on, and it costs another half hour of
# the machine the 120b arm needs undisturbed.
set -u
cd "$(dirname "$0")/../../.." || exit 1
PY=./.venv/Scripts/python.exe
P=scripts/benchmarks/field10/p2_clock.py
M=openai/gpt-oss-20b

go () {
  echo "### $(date +%H:%M:%S)  $1  $2  $3  steps=8"
  DEFAULT_MODEL="$M" "$PY" "$P" run "$1" "$2" "$3" 8 2>&1 \
    | grep -E '"(runId|wallSec|promptsSent)"|NO LIVE MODEL|Traceback' | head -5
}

for n in 1 2; do
  go R-20b-truckle-c$n truckle control
  go R-20b-truckle-k$n truckle clock
  go R-20b-bavin-c$n   bavin   control
  go R-20b-bavin-k$n   bavin   clock
done
echo "### DONE $(date +%H:%M:%S)"
