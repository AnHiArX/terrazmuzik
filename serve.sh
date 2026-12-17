#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -f ./refresh-python.sh ]; then
  sh ./refresh-python.sh
fi
exec .venv/bin/python -u server.py
