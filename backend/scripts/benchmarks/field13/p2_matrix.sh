#!/usr/bin/env bash
# THREE REPEATS PER CELL. n=1 measured nothing and said so loudly: the same
# model on the same task moved 13/13 -> 10/13 between two rounds, a swing
# larger than the effect being measured. 3 models x 2 domains x 3 repeats = 18
# runs of field10's UNCHANGED limit task.
#
# SEQUENTIAL, one process at a time. A TaskStop once killed a shell and not its
# children, two matrices shared the machine, and every wall-clock number in
# that matrix was void. Nothing else may run while this does.
#
# 8B FIRST. It has died on an upstream 429 in three separate attempts and is
# still unmeasured; putting it last is how it stays that way. Each cell gets up
# to two attempts and the attempt count is printed, so a cut-off run is
# reported as UNMEASURED rather than scored.
#
# Repeats are OUTERMOST so the three reps of a cell are spread across the hour
# rather than back to back: provider latency drift then lands on all cells
# instead of on one.
set -u
cd "$(dirname "$0")/../../.." || exit 1
PY=./.venv/Scripts/python.exe
P=scripts/benchmarks/field10/p1_limit.py

go () { # model-label model domain rep
  tag="F13-$1-$3-r$4"
  for attempt in 1 2; do
    echo "### $(date +%H:%M:%S)  $tag  attempt=$attempt"
    if DEFAULT_MODEL="$2" "$PY" "$P" run "$tag" "$3" 18 >"/tmp/$tag.out" 2>&1; then
      grep -E '"(runId|wallSec|largestSilenceSec)"' "/tmp/$tag.out" | head -4
      echo "    ATTEMPTS=$attempt OK"
      DEFAULT_MODEL="$2" "$PY" "$P" read "$tag" 2>&1 | grep -E '^  |^->' | head -3
      return 0
    fi
    echo "    FAILED attempt=$attempt:"
    grep -oE '429|RateLimit|rate.limit|NO LIVE MODEL|[A-Za-z]*Error' "/tmp/$tag.out" \
      | sort | uniq -c | head -5
  done
  echo "    ATTEMPTS=2 UNMEASURED"
}

for rep in 1 2 3; do
  go 8b   qwen/qwen3-8b       hackle  "$rep"
  go 8b   qwen/qwen3-8b       saltern "$rep"
  go 20b  openai/gpt-oss-20b  hackle  "$rep"
  go 20b  openai/gpt-oss-20b  saltern "$rep"
  go 120b openai/gpt-oss-120b hackle  "$rep"
  go 120b openai/gpt-oss-120b saltern "$rep"
done
echo "### DONE $(date +%H:%M:%S)"
