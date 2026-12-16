# Docker image and releases

The image `ghcr.io/swittlich/prjfreeman` contains the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)
and the XC2064 tools, ready to use without building anything. Every release (tag `v*`) also carries an
archive with only the XC2064 tools. Both come from `docker/Dockerfile`.

## Contents of the image

| Path | Content |
|---|---|
| `/opt/oss-cad-suite` | the OSS CAD Suite, release `OSS_CAD_SUITE_DATE` from `scripts/upstream.mk`, at the end of `PATH` |
| `/opt/prjfreeman/bin` | `nextpnr-himbaechel-xc2064` (with the GUI), `xc2064pack`, `xc2064unpack`, `xc2064lca`, `xc2064netlist`, `xc2064xnf` |
| `/opt/prjfreeman/share` | the chip database of nextpnr and the yosys plugin with its cell library |
| `/opt/prjfreeman/VERSION` | the versions: prjfreeman, suite release, yosys, nextpnr |

The yosys plugin is built against the yosys of the suite and installed into it as well: `yosys -m xc2064`.
`python3` (the one of Ubuntu, before the one of the suite) has pyserial and PySide6 for the tools in
`hardware/mega-shield/firmware`. The image sets `NEXTPNR=nextpnr-himbaechel-xc2064` and `XC2064_PLUGIN=xc2064`,
so `flow.sh`, `test/*.sh`, `make test` and `make flow` use the installed tools and build nothing.

## Use

The repo is not part of the image: `docker/run.sh` mounts it at `/work` (under Linux and WSL as the calling
user), so the results land in `build/flows/` of the repo as with a local build.

```bash
docker pull ghcr.io/swittlich/prjfreeman:latest
docker/run.sh                      # shell in the repo
docker/run.sh ./flow.sh            # synthesis and place & route of examples/blinky.v
docker/run.sh ./flow.sh --gui      # the same with the nextpnr GUI (needs a display, see below)
docker/run.sh make test            # regression and bitstream tests
```

Without the script: `docker run --rm -it -v "$PWD:/work" -w /work ghcr.io/swittlich/prjfreeman`.
`IMAGE=prjfreeman docker/run.sh` uses an image built with `make docker`.

## Display and Arduino (WSL and Linux)

This part is experimental. Under Windows, `docker/run.sh` runs from Git Bash with Docker Desktop (display, but
no Arduino) or in a WSL distro (e.g. Ubuntu), there either with Docker Desktop and its WSL integration for
that distro or with the Docker Engine installed in the distro.

**Display.** Under Windows 11, WSLg provides an X server. `docker/run.sh` mounts its socket into the container
(Docker Desktop sees it under `/run/desktop/mnt/host/wslg`, the Docker Engine in a distro under `/mnt/wslg`)
and sets `QT_QPA_PLATFORM=xcb`; OpenGL runs in software (llvmpipe), which is enough for the nextpnr GUI.
Under Linux it mounts `/tmp/.X11-unix`; if the X server rejects the container, allow local connections once
with `xhost +local:`. `GUI=0` turns it off.

**Arduino.** WSL sees USB devices only through [usbipd-win](https://github.com/dorssel/usbipd-win), in
PowerShell on Windows:

```powershell
winget install usbipd
usbipd list
usbipd bind --busid 2-3
usbipd attach --wsl --busid 2-3
```

`usbipd list` shows the bus ID of the Mega (here `2-3`). `bind` is needed once and as administrator,
`attach` after every plug-in. In WSL the board then appears as `/dev/ttyACM0` (Mega with ATmega16U2) or
`/dev/ttyUSB0` (clones with CH340). `docker/run.sh` passes every such device present at the start
(`SERIAL=/dev/ttyACM0` picks one, `SERIAL=none` none), for example:

```bash
docker/run.sh python3 hardware/mega-shield/firmware/shield_gui.py build/flows/blinky.rbt --port /dev/ttyACM0
```

Known limits: while the board is attached to WSL, Windows has no COM port for it (`usbipd detach --busid 2-3`
gives it back). The device is passed when the container starts; after unplugging the board, attach it again
and restart the container.

## Building the image yourself

```bash
make docker     # image prjfreeman
make dist       # only the XC2064 tools: dist/prjfreeman-tools-<version>-linux-x64-suite<date>.tgz
```

Both download the OSS CAD Suite (about 700 MB) and nextpnr and build nextpnr with the uarch xc2064 as
`nextpnr-himbaechel-xc2064` (`HIMBAECHEL_SPLIT`). `OSS_CAD_SUITE_DATE=YYYY-MM-DD` takes another release of the
suite. To move to a new one for good: change it in `scripts/upstream.mk`, `make docker`, then
`IMAGE=prjfreeman docker/run.sh make test`.

## Releases

`.github/workflows/release.yml` runs for every tag `v*` (hardware tags like `mega-shield/rev0.1` do not count).
It builds the image, runs `make test` in it, builds the tools archive, pushes the image as
`ghcr.io/swittlich/prjfreeman:<tag>` and `:latest` and attaches the archive to the GitHub release of the tag.
Started by hand (Actions, *release*, *Run workflow*) it does the same without a release: the archive becomes
a workflow artifact, the image is pushed only with *push_image* (as `:dev-<commit>`).

New packages on ghcr.io are private. After the first push, set the package to public once (the package page,
*Package settings*, *Change visibility*); public packages cost nothing.

The tools archive contains `bin/`, `share/` and a README (`docker/README.dist.md`): the plugin fits only the
yosys of the suite release in its name, `nextpnr-himbaechel-xc2064` needs the libraries of Ubuntu 26.04 (Qt 6,
Boost, Python 3.14). Everywhere else the image is the way to go.
