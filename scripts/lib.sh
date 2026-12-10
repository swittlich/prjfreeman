#!/usr/bin/env bash
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Common paths and helpers of flow.sh and test/*.sh (sourced).
#   BUILD_DIR   everything the build writes (default build/ in the repo): install/, yosys-plugin/, ...
#   FLOWS_DIR   results of flow.sh and the tests (default build/flows in the repo)
#   JOBS        parallel jobs (default: the CPUs available to the container)
#   XC2064_PLUGIN  an installed yosys plugin (path or name for yosys -m, e.g. xc2064 in the Docker image):
#               used as it is, nothing is built and build/install is ignored
# yosys, yosys-config and nextpnr-himbaechel come from $BUILD_DIR/install/bin if `make` built them there,
# otherwise from PATH.
set -euo pipefail

PRJ_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${BUILD_DIR:-$PRJ_ROOT/build}"
FLOWS_DIR="${FLOWS_DIR:-$PRJ_ROOT/build/flows}"
TOOLFLOW="$PRJ_ROOT/toolflow"
PLUGIN="${XC2064_PLUGIN:-$BUILD_DIR/yosys-plugin/xc2064.so}"
if [[ -z "${XC2064_PLUGIN:-}" && -x "$BUILD_DIR/install/bin/yosys" ]]; then
	export PATH="$BUILD_DIR/install/bin:$PATH"
fi

# CPU limit of the container (docker --cpus) instead of all host cores
cpu_limit() {
	local quota period
	if read -r quota period </sys/fs/cgroup/cpu.max 2>/dev/null && [ "$quota" != max ]; then
		echo $(((quota + period - 1) / period))
	else
		nproc
	fi
}
JOBS="${JOBS:-$(cpu_limit)}"

log() { printf '\033[1;34m[xc2064]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[xc2064] warning:\033[0m %s\n' "$*" >&2; }
die() {
	printf '\033[1;31m[xc2064] error:\033[0m %s\n' "$*" >&2
	exit 1
}

# The yosys plugin against the yosys-config in PATH, i.e. the yosys that loads it ($PLUGIN);
# nothing to do with an installed plugin (XC2064_PLUGIN)
build_plugin() {
	[[ -n "${XC2064_PLUGIN:-}" ]] && return 0
	make -s -C "$TOOLFLOW/yosys" BUILD="$BUILD_DIR/yosys-plugin"
}
