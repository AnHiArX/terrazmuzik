#!/bin/sh
cd "$(dirname "$0")"
exec .venv/bin/python -u server.py
