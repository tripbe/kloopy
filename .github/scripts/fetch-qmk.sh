#!/usr/bin/env bash
# Fetch the exact QMK tree Kloopy's firmware is built and tested against:
# Ploopy's QMK fork (branch ploopyco/a+) plus drashna's QMK modules, at pinned commits.
# Usage: fetch-qmk.sh <dest-dir>   (re-running updates an existing checkout)
set -euo pipefail

DEST="${1:?usage: fetch-qmk.sh <dest-dir>}"
QMK_REPO="${QMK_REPO:-https://github.com/ploopyco/qmk_firmware}"
QMK_REF="${QMK_REF:-ed6bc4231cc0c39f5f4c0ff82f0d5ad5d8ef7e6e}"
DRASHNA_REPO="${DRASHNA_REPO:-https://github.com/drashna/qmk_modules}"
# DRASHNA_REF defaults to the commit Ploopy's tree itself pins for modules/drashna.

fetch_at() {  # fetch_at <dir> <repo> <commit>
  local dir="$1" repo="$2" ref="$3"
  if [[ ! -d "$dir/.git" ]]; then
    git init -q "$dir"
    git -C "$dir" remote add origin "$repo"
  fi
  if [[ "$(git -C "$dir" rev-parse -q --verify HEAD 2>/dev/null)" != "$ref" ]]; then
    git -C "$dir" fetch -q --depth 1 origin "$ref"
    git -C "$dir" checkout -q --force FETCH_HEAD
  elif [[ -n "${GITHUB_ACTIONS:-}" ]] && ! git -C "$dir" diff --quiet --ignore-submodules HEAD; then
    echo "The cached copy of $repo was changed; putting its files back." >&2
    git -C "$dir" checkout -q --force HEAD -- .
  fi
}

echo "Fetching the QMK source (about 1 GB; the first time takes several minutes) ..."
fetch_at "$DEST" "$QMK_REPO" "$QMK_REF"
# Ploopy's tree records modules/drashna as a submodule without a URL in .gitmodules, so
# update only the submodules that have one, and fetch drashna's modules separately.
echo "Fetching the libraries QMK uses ..."
SUBS=()  # no mapfile: macOS comes with bash 3.2
while IFS= read -r sub; do SUBS+=("$sub"); done < <(git -C "$DEST" config -f .gitmodules --get-regexp '^submodule\..*\.path$' | awk '{print $2}')
git -C "$DEST" submodule update -q --init --recursive --depth 1 -- "${SUBS[@]}"
DRASHNA_REF="${DRASHNA_REF:-$(git -C "$DEST" ls-tree HEAD modules/drashna | awk '{print $3}')}"
DRASHNA_REF="${DRASHNA_REF:-ac529c8fe24cb66403fdf0b4a308910c705cc64c}"
fetch_at "$DEST/modules/drashna" "$DRASHNA_REPO" "$DRASHNA_REF"
echo "QMK $(git -C "$DEST" rev-parse --short HEAD), drashna modules $(git -C "$DEST/modules/drashna" rev-parse --short HEAD)"
