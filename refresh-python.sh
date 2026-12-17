#!/bin/sh
# Rebuild the Terrace virtualenv when the system Python no longer matches it.
# Ubuntu 26.04 replaces Python 3.12 with 3.14. The old environment still starts,
# and then "import pychromecast" fails, which the remote shows as
# "Cast support is not installed."
#
# Usage, from the Terrace directory:
#   sh refresh-python.sh
# Installers pass --ensure so packages are installed even when Python matches.
# This script does not read or replace data/.
set -eu

ENSURE=0
if [ "${1:-}" = "--ensure" ]; then
  ENSURE=1
  shift
fi

if [ -n "${1:-}" ]; then
  cd "$1"
else
  cd "$(dirname "$0")"
fi

PY=${TERRACE_PYTHON:-python3}

if ! "$PY" -c 'import venv' >/dev/null 2>&1; then
  echo "Python's venv module is missing. Install python3-venv, then run sh refresh-python.sh again." >&2
  exit 1
fi

want=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
broken=0
if [ ! -x .venv/bin/python ]; then
  broken=1
else
  cur=$(.venv/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
  if [ "$cur" != "$want" ]; then
    broken=1
  elif ! .venv/bin/python -c 'import pychromecast' >/dev/null 2>&1; then
    broken=1
  fi
fi

if [ "$broken" -eq 0 ] && [ "$ENSURE" -eq 0 ]; then
  exit 0
fi

if [ "$broken" -eq 1 ]; then
  echo "Rebuilding the Terrace Python environment for Python ${want}." >&2
  "$PY" -m venv --clear .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -c 'import pychromecast'
echo "Cast support imports on Python ${want}." >&2
