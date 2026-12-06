#!/bin/zsh
# Export printable STLs. Needs OpenSCAD on PATH.
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v openscad >/dev/null 2>&1; then
  echo "OpenSCAD is not installed. The model is terrace-case.scad." >&2
  exit 1
fi
for part in gauge front back stand; do
  echo "Exporting ${part}.stl"
  openscad -D "part=\"${part}\"" -o "${part}.stl" terrace-case.scad
done
echo "Done. Print gauge.stl first and try a corner of the real display."
