#!/usr/bin/env bash
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Starts the prjfreeman image with this repo at /work, as the calling user, with display and Arduino if present.
#   docker/run.sh                          interactive shell
#   docker/run.sh ./flow.sh --gui          a command, e.g. the flow with the nextpnr GUI
# Environment variables:
#   IMAGE    the image (default ghcr.io/swittlich/prjfreeman:latest; after `make docker`: IMAGE=prjfreeman)
#   SERIAL   serial devices for the container, separated by spaces (default: every /dev/ttyACM* and
#            /dev/ttyUSB* present at the start; none from Git Bash); SERIAL=none passes none
#   GUI=0    no display
# Display: Windows 11 with WSLg, through Docker Desktop (from WSL or Git Bash) or the Docker Engine in a WSL distro,
# or Linux with X11 (if the X server rejects the container: xhost +local:). Arduino: under WSL attach it with
# usbipd-win first. Devices are passed when the container starts: after unplugging the board, start it again.
# Details: docs/docker.md.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE:-ghcr.io/swittlich/prjfreeman:latest}"
args=(--rm --init -w /work -e QT_QPA_PLATFORM=xcb)
[[ -t 0 && -t 1 ]] && args+=(-it)
note() { printf '[run.sh] %s\n' "$*" >&2; }
docker_desktop() { docker info --format '{{.OperatingSystem}}' 2>/dev/null | grep -q "Docker Desktop"; }

windows=0
case "$(uname -s)" in
MINGW* | MSYS* | CYGWIN*)
	# Git Bash on Windows (Docker Desktop)
	windows=1
	export MSYS_NO_PATHCONV=1
	args+=(-v "$(cd "$REPO" && pwd -W):/work")
	SERIAL="${SERIAL:-none}" DISPLAY=:0
	;;
*)
	args+=(-v "$REPO:/work" --user "$(id -u):$(id -g)" -e HOME=/tmp)
	;;
esac

# Display (X11; under WSLg through its X server). Docker Desktop runs its daemon in its own WSL distro, which
# sees WSLg under /run/desktop/mnt/host/wslg.
if [[ "${GUI:-1}" != 0 ]]; then
	if [[ $windows == 1 || -e /mnt/wslg/.X11-unix ]]; then
		wslg=/mnt/wslg
		docker_desktop && wslg=/run/desktop/mnt/host/wslg
		if [[ $windows == 1 && $wslg == /mnt/wslg ]]; then
			note "no Docker Desktop: no display"
		else
			args+=(-v "$wslg/.X11-unix:/tmp/.X11-unix" -e DISPLAY="${DISPLAY:-:0}")
		fi
	elif [[ -n "${DISPLAY:-}" && -d /tmp/.X11-unix ]]; then
		args+=(-v /tmp/.X11-unix:/tmp/.X11-unix -e DISPLAY)
	else
		note "no display found: GUI programs will not start"
	fi
fi

# Arduino (serial ports)
devices=()
if [[ "${SERIAL:-}" == none ]]; then
	:
elif [[ -n "${SERIAL:-}" ]]; then
	read -ra devices <<<"$SERIAL"
else
	for d in /dev/ttyACM* /dev/ttyUSB*; do
		[[ -e "$d" ]] && devices+=("$d")
	done
fi
if ((${#devices[@]})); then
	for d in "${devices[@]}"; do args+=(--device "$d"); done
	args+=(--group-add dialout)
	note "serial: ${devices[*]}"
fi

exec docker run "${args[@]}" "$IMAGE" "$@"
