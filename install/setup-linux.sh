#!/bin/sh
# Setup window for a Linux computer. It installs TerrazMuzik on a Linux server.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Install Python 3, then run this again."
  exit 1
fi
exec python3 ./setup-wizard.py --prompt
