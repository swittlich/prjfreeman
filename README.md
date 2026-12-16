# prjfreeman: the Xilinx XC2064 in yosys and nextpnr

![blinky in the nextpnr GUI: the empty XC2064, then packed, placed and routed](docs/images/xc2064-rec.gif)

The XC2064 (1985) was the first FPGA: 64 Configurable Logic Blocks (CLBs) in an 8×8 grid and 58 I/O pins.
This repo models it as a nextpnr Himbächel uarch with a yosys plugin, so that Verilog designs can be
synthesized, placed and routed for the original chip and turned into a bitstream in the format of Xilinx's
XACT, all with an open-source flow.

> [!NOTE]
> **Tested and verified on real hardware.** Bitstreams from this flow run on a real XC2064-70 (PC68) on the
> [Arduino Mega shield](#real-hardware). The Mega loads them in slave serial mode, clocks the chip and reads its
> pins: `blinky` and the shield's `button_counter` show exactly the values expected after each number of
> clocks. In addition, for 44 test runs MAKEBITS from Xilinx's XACT produces bit-identical bitstreams from the
> same placement and routing. What the chip has not been tested on yet is listed under
> [Open items](docs/development-stages.md#open-items).

## What it can do

- **Synthesis:** the yosys plugin `synth_xc2064` maps Verilog onto the function generators of the CLBs (3- and
  4-input LUTs, the FGM mux mode), flip-flops and latches with asynchronous set/reset, latched inputs in the
  IOB and tristate or bidirectional pads.
- **Place & route:** a routing graph built from the real configuration bits (switch matrices, PIPs,
  single-length segments, Long Lines, the clock buffers GCLK and ACLK, repowering buffers), an exact legality
  check of every CLB, and timing for the speed grades -50 to -130 from the Xilinx Data Books.
- **Packages:** PC68, PD48, PC44 and PG68, pins constrained with a PCF file.
- **GUI:** a schematic of the whole chip with all lines, Bels and pips, in which every routed path can be
  followed from the pad to the flip-flop.
- **Bitstream:** `xc2064pack` writes RBT and BIT files in XACT's format; `xc2064unpack` and `xc2064netlist`
  turn a bitstream back into readable text and into a netlist.
- **Verification:** a regression test proves every result formally equivalent to the RTL (after routing, from
  the used pips alone and from the bitstream) and cross-checks the bitstreams with Ken Shirriff's independent
  decoder and with XACT.

## Quick start

The repo builds yosys, nextpnr with the xc2064 uarch and the yosys plugin itself, under Linux (requirements and
the layout of the repo in [Getting started](docs/getting-started.md)):

```bash
git clone https://github.com/swittlich/prjfreeman && cd prjfreeman
make               # yosys and nextpnr at pinned commits, the xc2064 uarch and the yosys plugin, under build/
./flow.sh --gui    # synthesize examples/blinky.v, then Pack, Place, Route in the GUI
make test          # regression test over all examples and the bitstream tests
```

Without building: the Docker image `ghcr.io/swittlich/prjfreeman` has the OSS CAD Suite and the XC2064 tools,
`docker/run.sh ./flow.sh --gui` runs the same flow in it ([Docker image and releases](docs/docker.md)).

## Documentation

| Document | Contents |
|---|---|
| [Getting started](docs/getting-started.md) | Setup, running the flow, packages and speed grades, VS Code |
| [Docker image and releases](docs/docker.md) | The image with the OSS CAD Suite, GUI and Arduino under WSL, the release workflow |
| [Examples](docs/examples.md) | The example designs and their results |
| [Architecture model](docs/architecture.md) | What is modelled and how: routing, CLBs, IOBs, clocks, packages, timing |
| [Synthesis](docs/yosys.md) | The yosys plugin `synth_xc2064` and its passes |
| [nextpnr uarch](docs/nextpnr.md) | Legality checks, packing, primitives, pin constraints, routing |
| [GUI](docs/gui.md) | How the chip is drawn |
| [Bitstream](docs/bitstream.md) | Generating bitstreams, the bitstream and text formats, the tools |
| [Testing](docs/testing.md) | Regression test, formal comparison, MAKEBITS references |
| [Data sources](docs/data-sources.md) | References, origin of the data, the `xc2064db` package, what the data tell us about the original |
| [Cross-checks with XACT](docs/xact.md) | Clock buffer codes from MAKEBITS, XNF netlists for XNFMAP |
| [Development stages](docs/development-stages.md) | Open items and how the model was built |
| [Mega shield](hardware/mega-shield/pcb/Readme.md) | KiCad 10 project (schematic, 4-layer board) of an Arduino Mega shield for a real XC2064 (PC68) |

## Real hardware

![An XC2064-70 in PC68 in the socket of the Mega shield, stacked on an Arduino Mega; the LEDs D1 to D8 show the counter](hardware/mega-shield/docs/images/xc2064-mega-shield-rev01-dirty.jpg)

*An XC2064-70 from 1994 on the [Mega shield](hardware/mega-shield/Readme.md) (rev 0.1), configured
with a bitstream from this flow. The LEDs D1 to D8 show the counter of `button_counter`.*

The shield connects all I/O and configuration pins of the XC2064 to an Arduino Mega, which loads the
bitstream, generates the clock and measures the supply current. The loader and the automatic tests are in
[hardware/mega-shield/firmware](hardware/mega-shield/firmware).

## Contributing

Contributions are welcome: bug reports, questions, improvements to the model, the tools or the documentation,
and above all anyone who can try bitstreams on their own XC2064. Please open an issue or a pull request on
[GitHub](https://github.com/swittlich/prjfreeman). Before submitting changes to the model or the tools, run
`test/run.sh` (every run must pass) and, for the bitstream tools, `test/bitstreams.sh`.
Contributions are accepted under the same license as the project (ISC, see [License](#license)).

## Acknowledgements

This work builds on Ken Shirriff's reverse engineering of the XC2064
([blog post](https://www.righto.com/2020/09/reverse-engineering-first-fpga-chip.html),
[shirriff/xc2064](https://github.com/shirriff/xc2064)), the XACT bitstreams in
[rates37/openxc2064](https://github.com/rates37/openxc2064) and the Xilinx Data Books. All references are
listed in [Data sources](docs/data-sources.md#references).

## License

Copyright (C) 2026 Sebastian Wittlich

This project is licensed under the [ISC License](LICENSE), the same permissive license as yosys and
nextpnr. In short: you may use, copy, change and distribute it, also commercially and as part of closed
source, as long as the copyright notice and the permission notice are kept. It comes without any warranty.

Your own designs and the netlists and bitstreams the tools generate from them are not affected by the license
of this project.

