#!/usr/bin/env bash
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Reference bitstreams from Xilinx's MAKEBITS for test/bitstreams.sh. For every case in test/reference/cases.txt
# the folder test/reference holds the configuration from nextpnr (<case>.cfg.txt), its LCA (xc2064lca,
# <case>.lca) and the bitstream MAKEBITS made from that LCA (<case>.rbt). test/bitstreams.sh then checks without
# XACT that xc2064lca still writes the same LCA and that xc2064pack turns the configuration into exactly
# MAKEBITS's bitstream. The two steps run in different environments:
#   test/reference.sh cfg [case ...]        with yosys and nextpnr (flow.sh): <case>.cfg.txt and <case>.lca
#   test/reference.sh makebits [case ...]   with XACT in DOSBox (command makebits): <case>.rbt, e.g.
#       docker run --rm -v "$PWD:/repo" -w /repo xc2064-linux-docker-image:0.2 bash test/reference.sh makebits
#     (from the repo root; in Git Bash with MSYS_NO_PATHCONV=1)
# Without case names all cases. The configuration depends on the nextpnr version; after "cfg" run "makebits".
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
REF="$HERE/reference"

die() { echo "reference.sh: $*" >&2; exit 1; }

mode="${1:-}"
[[ $mode == cfg || $mode == makebits ]] || die "usage: test/reference.sh cfg|makebits [case ...]"
shift
want=" $* "

cases=()
while read -r c d p opts; do
	[[ -z $c || $c == \#* ]] && continue
	[[ $# -eq 0 || $want == *" $c "* ]] || continue
	cases+=("$c|$d|$p|$opts")
done <"$REF/cases.txt"
[[ ${#cases[@]} -gt 0 ]] || die "no matching case in $REF/cases.txt"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

if [[ $mode == cfg ]]; then
	for entry in "${cases[@]}"; do
		IFS='|' read -r c d p opts <<<"$entry"
		pcf=/dev/null
		[[ $p != - ]] && pcf="$ROOT/$p"
		# shellcheck disable=SC2086
		if ! PCF="$pcf" bash "$ROOT/flow.sh" "$ROOT/$d" --vopt "out=$REF/$c.cfg.txt" $opts >"$tmp/$c.log" 2>&1; then
			tail -20 "$tmp/$c.log"
			die "$c: flow.sh failed"
		fi
		python3 "$ROOT/toolflow/tools/xc2064lca" "$REF/$c.cfg.txt" -o "$REF/$c.lca" 2>&1 | sed "s/^/$c: /"
	done
	echo "reference.sh: ${#cases[@]} configurations and LCAs in $REF; next: test/reference.sh makebits"
	exit 0
fi

# makebits: one case after another under a short DOS name (8.3, and DOS does not distinguish case)
command -v makebits >/dev/null || die "makebits not found: run this step in the XACT image (see the header)"
n=0
for entry in "${cases[@]}"; do
	IFS='|' read -r c _ <<<"$entry"
	[[ -f $REF/$c.lca ]] || die "$c: $c.lca missing, first test/reference.sh cfg $c"
	n=$((n + 1))
	dos=$(printf 'R%02d' $n)
	cp "$REF/$c.lca" "$tmp/$dos.LCA"
	(cd "$tmp" && makebits -B "$dos" "< NUL" >"$dos.log" 2>&1) || true
	if [[ ! -f $tmp/$dos.RBT ]] || ! grep -q "ended normally" "$tmp/$dos.log"; then
		tr -d '\r' <"$tmp/$dos.log" | tail -20
		die "$c: MAKEBITS failed"
	fi
	tr -d '\r' <"$tmp/$dos.RBT" >"$REF/$c.rbt"
	echo "$c: MAKEBITS -> $c.rbt"
done
echo "reference.sh: ${#cases[@]} bitstreams from MAKEBITS in $REF"
