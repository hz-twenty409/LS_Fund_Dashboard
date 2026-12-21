#!/usr/bin/env bash
# outlook_cr_worker.sh - crypto half of the 2027 outlook paper mark (mechanical, no LLM)
set -euo pipefail
cd /home/hanzhong/.openclaw/workspace
python3 -W ignore outlook_2027.py crypto
