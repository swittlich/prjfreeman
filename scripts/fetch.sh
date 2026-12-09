#!/usr/bin/env bash
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Clones an upstream repository at a pinned commit, with its submodules (used by the Makefile).
#   scripts/fetch.sh <dir> <url> <commit> [submodule that is not fetched ...]
# An existing checkout is left as it is; if it is at a different commit, there is only a warning.
set -euo pipefail
dir=$1 url=$2 ref=$3
shift 3

if [[ -d $dir/.git ]]; then
	head="$(git -C "$dir" rev-parse HEAD)"
	if [[ $head != "$ref"* ]]; then
		echo "fetch.sh: warning: $dir is at ${head:0:12}, pinned is ${ref:0:12} (left as it is)" >&2
	fi
	exit 0
fi

echo "fetch.sh: cloning $url at ${ref:0:12} into $dir"
mkdir -p "$(dirname "$dir")"
git clone --quiet --filter=blob:none --no-checkout "$url" "$dir"
git -C "$dir" checkout --quiet "$ref"
git -C "$dir" submodule init --quiet
for sm in "$@"; do
	git -C "$dir" config "submodule.$sm.update" none
done
git -C "$dir" submodule update --quiet --recursive --jobs 8
