#!/usr/bin/env bash
# Fails if frontend code touches data stores directly. The frontend may only call our backend API.
set -euo pipefail
cd "$(dirname "$0")/../frontend"

# Code-level access only (SDK packages, env names, connection strings, hosted URLs). Plain product
# text such as "your own Qdrant" and the generated API types are allowed.
PATTERN='@supabase/|supabase-js|@qdrant/|qdrant-js|SUPABASE_|QDRANT_|from .pg.|postgres(ql)?://|\.supabase\.(co|in)'
if grep -rniE "$PATTERN" . \
  --include='*.ts' --include='*.tsx' --include='*.js' --include='*.mjs' \
  --include='*.json' --include='.env*' \
  --exclude-dir=node_modules --exclude-dir=.next --exclude=pnpm-lock.yaml; then
  echo "ERROR: data-store access found in /frontend (see matches above)." >&2
  exit 1
fi
echo "OK: no data-store access in /frontend."
