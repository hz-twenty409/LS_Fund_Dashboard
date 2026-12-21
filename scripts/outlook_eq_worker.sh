#!/usr/bin/env bash
# outlook_eq_worker.sh - equity half of the 2027 outlook paper mark (mechanical, no LLM)
set -euo pipefail
cd /home/hanzhong/.openclaw/workspace
python3 -W ignore outlook_2027.py equity
