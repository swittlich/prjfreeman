# prjfreeman: XC2064 tools

Release archive of [prjfreeman](https://github.com/swittlich/prjfreeman), built in its Docker image
(`docker/Dockerfile`) on Ubuntu 26.04 x86-64. `VERSION` lists the versions, among them the OSS CAD Suite
release whose yosys the plugin was built against.

| Path | Content |
| --- | --- |
| `bin/nextpnr-himbaechel-xc2064` | place & route for the XC2064, finds its chip database in `share/nextpnr` |
| `bin/xc2064pack`, `xc2064unpack`, `xc2064lca`, `xc2064netlist`, `xc2064xnf` | Python tools (Python 3, standard library only) |
| `share/yosys/plugins/xc2064.so` | yosys plugin `synth_xc2064`, only for the yosys of that suite release |
| `share/yosys/xc2064/` | cell library of the plugin |

## Use

1. Unpack the OSS CAD Suite of the release in `VERSION` and copy the plugin into it:
   `cp -r share/yosys/. <oss-cad-suite>/share/yosys/`. Then `yosys -m xc2064 -p "synth_xc2064 -json design.json" design.v`.
2. Put `bin/` into `PATH`. `nextpnr-himbaechel-xc2064 --device XC2064 --json design.json --write design.pnr.json`
3. The flow of the repo with these tools: `XC2064_PLUGIN=xc2064 NEXTPNR=nextpnr-himbaechel-xc2064 ./flow.sh`

`nextpnr-himbaechel-xc2064` is linked against the system libraries of Ubuntu 26.04 (Qt 6, Boost, Python 3.14).
On other systems use the Docker image `ghcr.io/swittlich/prjfreeman` (docs/docker.md in the repo).
