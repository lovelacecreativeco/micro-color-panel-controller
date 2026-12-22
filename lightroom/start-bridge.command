#!/bin/sh
# Starts the panel bridge in the background. First run creates a private Python environment.
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv/ready ]; then
  python3 -m venv .venv && .venv/bin/python -m pip install --quiet -r requirements.txt && touch .venv/ready || exit 1
fi
nohup .venv/bin/python -m micropanel "$@" >/dev/null 2>&1 &
