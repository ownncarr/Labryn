#!/usr/bin/env bash
# THE A/B MATRIX. Sequential on purpose: wall-clock is one of the two axes the
# user's expectation is inverted on, so two runs must never share the machine.
# Arms are INTERLEAVED so provider latency drift cannot line up with an arm,
# and the two fresh domains alternate so a domain cannot carry an arm.
#
#   control  18 steps, no budget signal   -- the product as shipped
#   clock    18 steps, +1 injected line   -- the only difference is ~25 tokens
#   wide     36 steps, no budget signal   -- is 18 simply too few for a 120b?
#
# Each line is one process with its own isolated store, so `read` after the
# fact is a genuine cold read.
set -u
cd "$(dirname "$0")/../../.." || exit 1
PY=./.venv/Scripts/python.exe
P=scripts/benchmarks/field10/p2_clock.py

go () { # tag model domain arm steps
  echo "### $(date +%H:%M:%S)  $1  $2  $3  $4  steps=$5"
  DEFAULT_MODEL="$2" "$PY" "$P" run "$1" "$3" "$4" "$5" 2>&1 \
    | grep -E '"(runId|wallSec|promptsSent)"|anyPromptNamedTheBudget|NO LIVE MODEL|Error|Traceback' \
    | head -8
}

go K-120b-truckle-c1 openai/gpt-oss-120b truckle control 18
go K-120b-bavin-k1   openai/gpt-oss-120b bavin   clock   18
go K-120b-bavin-c1   openai/gpt-oss-120b bavin   control 18
go K-120b-truckle-k1 openai/gpt-oss-120b truckle clock   18
go K-20b-truckle-c1  openai/gpt-oss-20b  truckle control 18
go K-20b-bavin-k1    openai/gpt-oss-20b  bavin   clock   18
go K-8b-truckle-c1   qwen/qwen3-8b       truckle control 18
go K-8b-bavin-k1     qwen/qwen3-8b       bavin   clock   18
go K-120b-truckle-w1 openai/gpt-oss-120b truckle wide    36
go K-120b-bavin-w1   openai/gpt-oss-120b bavin   wide    36
go K-120b-truckle-c2 openai/gpt-oss-120b truckle control 18
go K-120b-bavin-k2   openai/gpt-oss-120b bavin   clock   18
go K-120b-bavin-c2   openai/gpt-oss-120b bavin   control 18
go K-120b-truckle-k2 openai/gpt-oss-120b truckle clock   18
echo "### DONE $(date +%H:%M:%S)"
