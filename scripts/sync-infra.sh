#!/usr/bin/env bash
# Copy the deploy workflow from infra/ into .github/workflows/ (the only place GitHub reads it).
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
mkdir -p "$ROOT/.github/workflows"
cp "$ROOT/infra/deploy.yml" "$ROOT/.github/workflows/deploy.yml"
echo "synced infra/deploy.yml -> .github/workflows/deploy.yml"
