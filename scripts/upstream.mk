# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Pinned versions of yosys and nextpnr (the ones the tests last passed with), used by the Makefile.
# To move to newer versions: change the commits, `make`, `make test`. An existing checkout in build/upstream
# is not switched automatically (scripts/fetch.sh only warns); delete it or check out the new commit there.
YOSYS_URL   ?= https://github.com/YosysHQ/yosys.git
YOSYS_REF   ?= 2397c23f0821775b03e44fc3ee692f67da70f894
NEXTPNR_URL ?= https://github.com/YosysHQ/nextpnr.git
NEXTPNR_REF ?= 44a6c7399c77a16749d60fbf9e6f60a9ebc3571e
