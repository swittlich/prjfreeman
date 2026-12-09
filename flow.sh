#!/usr/bin/env bash
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Complete flow for xc2064: yosys (synth_xc2064) -> nextpnr-himbaechel --device XC2064
#   flow.sh [design.v] [further nextpnr options, e.g. --gui]
# Pins: design.pcf next to design.v (set_io <port> <pin>) is used automatically and copied to the results,
# where the shield GUI (hardware/mega-shield/firmware/shield_gui.py) finds it by the name of the bitstream.
# Results in build/flows (FLOWS_DIR=...). Tools from build/install if `make` built them, otherwise from PATH.
# Environment variables: YOSYS=..., NEXTPNR=... (other binaries, e.g. a debug build), PCF=... (other PCF
# file), SEED=... (seed for nextpnr, without SEED the nextpnr default), FREQ=... (timing target in MHz,
# default 5)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/scripts/lib.sh"

DESIGN="$HERE/examples/blinky.v"
if [[ $# -gt 0 && "$1" == *.v ]]; then
	DESIGN="$(realpath "$1")"
	shift
fi
YOSYS="${YOSYS:-yosys}"
NEXTPNR="${NEXTPNR:-nextpnr-himbaechel}"
OUT="$FLOWS_DIR"
PCF="${PCF:-${DESIGN%.v}.pcf}"
PCF_OPT=()
[[ -f "$PCF" ]] && PCF_OPT=(--vopt "pcf=$PCF")
# Seed: without SEED the nextpnr default, SEED=n passes --seed n. A --seed in the passed-through
# options takes precedence (nextpnr rejects a duplicate --seed).
SEED_OPT=()
[[ -n "${SEED:-}" ]] && SEED_OPT=(--seed "$SEED")
for a in "$@"; do [[ "$a" == --seed || "$a" == --seed=* ]] && SEED_OPT=(); done
BASE="$OUT/$(basename "${DESIGN%.v}")"
mkdir -p "$OUT"
if [[ -f "$PCF" ]]; then
	[[ "$PCF" -ef "$BASE.pcf" ]] || cp "$PCF" "$BASE.pcf"
else
	rm -f "$BASE.pcf"    # no stale pins from an earlier run of a design with the same name
fi

log "Building yosys plugin"
build_plugin

log "Synthesis: $DESIGN"
"$YOSYS" -q -l "$BASE.yosys.log" -m "$PLUGIN" \
	-p "synth_xc2064 -json $BASE.json" "$DESIGN"

# Timing target: a period-appropriate clock frequency (MHz). A 16-bit counter without carry logic reaches ~6 MHz.
log "Place & Route: nextpnr-himbaechel --device XC2064 --freq ${FREQ:-5} ${SEED_OPT[*]} ${PCF_OPT[*]}"
"$NEXTPNR" --device XC2064 --json "$BASE.json" --write "$BASE.pnr.json" -l "$BASE.nextpnr.log" \
	--freq "${FREQ:-5}" "${SEED_OPT[@]}" "${PCF_OPT[@]}" "$@"

log "Results: $OUT"
