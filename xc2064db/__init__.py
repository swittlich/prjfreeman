# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
"""XC2064 data as the common basis for the chipdb generator (names and connections) and the bitstream tools
xc2064unpack/xc2064pack (bit map).

The data come from Ken Shirriff's reverse engineering (see docs/data-sources.md) and are kept here as Python
(die.py, clbmux.py, iobmux.py). Checks: python3 -m xc2064db, and the MAKEBITS references in test/reference.

Modules:
  die        the die as data: what every bit does and where it lies (layouts per tile), lines, pads
  bitmap     kind and name of every bit (from die.py)
  lines      line names and their G coordinates, pips as the crossing of two lines
  switches   switch matrices: position, pins, connections (Magic bits)
  clbmux     CLB inputs A-D, K: sources and mux codes (as in clb.js)
  iobmux     IOBs, K muxes and clock buffer inputs: sources and mux codes (as in iob.js)
  bitstream  reading .BIT and .RBT (frame <-> bit number)
  lca        reading and writing XACT's LCA files
"""
