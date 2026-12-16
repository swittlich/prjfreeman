# Getting started

All paths in this documentation are relative to the root of the repo. The chip data are in
`toolflow/xc2064db/die.py` (origin: [Data sources](data-sources.md#origin-of-the-data)), so the repo needs no
other repository; yosys and nextpnr are built from their upstream sources.

## Layout

| Folder | Contents |
|---|---|
| `toolflow/yosys` | Stage 1, synthesis: the yosys plugin `synth_xc2064` ([Synthesis](yosys.md)) |
| `toolflow/nextpnr` | Stage 2, place & route: the Himbächel uarch and the chipdb generator ([nextpnr uarch](nextpnr.md)) |
| `toolflow/tools` | Stage 3, bitstream: `xc2064pack`, `xc2064unpack`, `xc2064netlist`, `xc2064lca`, `xc2064xnf` ([Bitstream](bitstream.md)) |
| `toolflow/xc2064db` | The chip data for stages 2 and 3 ([Data sources](data-sources.md#the-xc2064db-package)) |
| `scripts` | Build helpers: `lib.sh` (paths for `flow.sh` and the tests), `upstream.mk` (pinned versions), `fetch.sh`, `nextpnr-uarch.cmake` |
| `docker`, `.github` | Docker image with the OSS CAD Suite, its start script and the release workflow ([Docker image and releases](docker.md)) |
| `test`, `examples` | Regression and bitstream tests ([Testing](testing.md)), example designs ([Examples](examples.md)) |
| `hardware` | Boards for a real XC2064, each with PCB, firmware, examples and docs |
| `build` | Everything the build and the flow write (not in git) |

## Without building: the Docker image

`ghcr.io/swittlich/prjfreeman` contains the OSS CAD Suite and the XC2064 tools. `docker/run.sh` starts it with
the repo mounted, e.g. `docker/run.sh ./flow.sh` or `docker/run.sh make test`; under WSL and Linux also with
the GUI and the Arduino. Details in [Docker image and releases](docker.md).

## Building

The repo builds everything from one place, under Linux (the dev container or Ubuntu 24.04):

```bash
git clone https://github.com/swittlich/prjfreeman && cd prjfreeman
make            # yosys, nextpnr-himbaechel with the uarch xc2064 and the yosys plugin, all under build/
make test       # test/run.sh and test/bitstreams.sh
```

`make` fetches yosys and nextpnr at the commits in `scripts/upstream.mk` into `build/upstream/` (an existing
checkout is left as it is), builds both with CMake and Ninja and installs them into `build/install/`. nextpnr
gets the uarch through a link in its checkout and `scripts/nextpnr-uarch.cmake`; while it builds,
`toolflow/nextpnr/xc2064_arch_gen.py` generates the chip database from `toolflow/xc2064db`. Finally the
plugin is built against exactly this yosys (`build/yosys-plugin/xc2064.so`). Later runs of `make` only rebuild
what changed; after changes to `toolflow/nextpnr` or the chip data, `make nextpnr` is enough.

| Variable or target | Effect |
|---|---|
| `BUILD_DIR=…` | everything somewhere else, e.g. on a Docker volume (much faster than a Windows folder in the container) |
| `BUILD_TYPE=Debug` | debug builds of yosys and nextpnr (default `Release`) |
| `GUI=OFF` | nextpnr without the GUI (no Qt 6 needed) |
| `JOBS=…` | parallel jobs (default: all CPUs) |
| `make yosys`, `make nextpnr`, `make plugin` | only that part (with what it needs) |
| `make clean`, `make distclean` | remove builds and installation, or all of `build/` |

`flow.sh` and the tests take yosys and nextpnr from `build/install/bin` if `make` built them there, otherwise
from `PATH`. They build the plugin themselves if needed. Their results go to `build/flows/` (`FLOWS_DIR=…`),
which in the dev container is visible from Windows too, e.g. for the shield GUI.

Packages for the build on Ubuntu 24.04 (the dev container has them all): `build-essential cmake ninja-build
git pkg-config python3 python3-dev bison flex gawk libreadline-dev tcl-dev libffi-dev zlib1g-dev
libboost-all-dev libeigen3-dev`, for the GUI also `qt6-base-dev libqt6opengl6-dev libgl-dev`, optionally
`ccache`.

## Running the flow

```bash
./flow.sh                         # synthesis + place & route of examples/blinky.v with blinky.pcf (5 MHz, FREQ=… changes it)
SEED=1 ./flow.sh                  # with a fixed nextpnr seed (without SEED: nextpnr default)
./flow.sh examples/latch_sr.v     # a different design
./flow.sh --gui                   # with the nextpnr GUI: Pack, Place, Route via the toolbar
test/run.sh                       # regression test (see testing.md)
test/bitstreams.sh                # chip data, xc2064lca, xc2064pack and xc2064unpack against MAKEBITS's bitstreams
build/install/bin/nextpnr-himbaechel --device XC2064 --json build/flows/blinky.pnr.json --gui   # view the routed result
```

For the XC2064-50PD48, add `--device XC2064-50 --vopt package=PD48` and a PCF with the DIL pins;
likewise `--vopt package=PC44` (pins P2…P44) or `PG68` (pins like B5). How to go on from the routed
result to a bitstream is described in [Bitstream](bitstream.md).

nextpnr loads an already routed `*.pnr.json` directly in the GUI. On the command line it needs
`--no-pack`, since the result is already packed. A different speed grade is selected by the device name,
e.g. `--device XC2064-50` for the XC2064-PD48 (no suffix: -70).

Pins are constrained with a PCF file (`set_io <port> <pin>`); `flow.sh` picks up `design.pcf` next to
`design.v` automatically. Details, including how clocks are placed on the clock buffer pads, are in
[nextpnr uarch](nextpnr.md#pin-constraints-pcf-and-clock-placement). The example designs and their results
are listed in [Examples](examples.md).

## In the FAT environment

Inside the FAT dev container the repo lives at `arch/xc2064`. `make BUILD_DIR=/workspaces/fat/build/prjfreeman`
builds on the fast Docker volume, `flow.sh` and the tests then need the same `BUILD_DIR`. The FAT scripts
(`scripts/build-nextpnr.sh`, the arch tasks) expect the uarch at `arch/xc2064/nextpnr` and no longer find it;
the VS Code task *Arch: Flow ausführen* still works, since it only calls `flow.sh`.
