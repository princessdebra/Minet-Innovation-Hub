#!/bin/sh
# Builds a clean zip of the project that is safe to share: no .env files, no .venv, no node_modules.
# Usage: sh deploy/make-share-zip.sh [output.zip]
set -e
cd "$(dirname "$0")/../.."
OUT="${1:-../Minet-Innovation-Hub-share.zip}"
rm -f "$OUT"
zip -r -q "$OUT" . \
  -x '.git/*' '*/.git/*' \
  -x '.env' '*/.env' '.env.local' '*/.env.local' '.env.docker' \
  -x '*/.venv/*' '.venv/*' '*/venv/*' \
  -x '*/node_modules/*' 'node_modules/*' \
  -x '*/__pycache__/*' '*.pyc' '*/.pytest_cache/*' \
  -x 'backend/var/*' 'frontend/dist/*' 'backend/course_sources/*'
echo "Wrote $OUT"
unzip -l "$OUT" | grep -E '(^|/)\.env($|\.local)' && { echo "A .env file got in. Stop."; exit 1; } || echo "No .env files inside."
