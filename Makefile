# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Build of the XC2064 toolflow from one place: yosys, nextpnr-himbaechel with the uarch xc2064
# (toolflow/nextpnr) and the yosys plugin synth_xc2064 (toolflow/yosys), all under build/.
#   make            everything: yosys and nextpnr at the commits in scripts/upstream.mk, then the plugin
#   make test       test/run.sh and test/bitstreams.sh
#   make flow       flow.sh with DESIGN (default examples/blinky.v) and ARGS (e.g. ARGS=--gui)
#   make yosys | nextpnr | plugin | fetch
#   make clean      the builds and the installation (keeps the upstream checkouts)
#   make distclean  all of build/
# Variables: BUILD_DIR (default build/), BUILD_TYPE (Release or Debug), GUI (ON or OFF: nextpnr GUI, needs Qt 6),
# JOBS, YOSYS_CMAKE_ARGS, NEXTPNR_CMAKE_ARGS. Requirements and details: docs/getting-started.md.
include scripts/upstream.mk

BUILD_DIR  ?= $(CURDIR)/build
BUILD_TYPE ?= Release
GUI        ?= ON
JOBS       ?= $(shell nproc)
DESIGN     ?= examples/blinky.v
UPSTREAM   := $(BUILD_DIR)/upstream
PREFIX     := $(BUILD_DIR)/install
UARCH_LINK := $(UPSTREAM)/nextpnr/himbaechel/uarch/xc2064
CCACHE     := $(shell command -v ccache 2>/dev/null)
export BUILD_DIR JOBS

.PHONY: all fetch yosys nextpnr plugin test flow clean distclean

all: plugin nextpnr

fetch:
	bash scripts/fetch.sh $(UPSTREAM)/yosys $(YOSYS_URL) $(YOSYS_REF)
	bash scripts/fetch.sh $(UPSTREAM)/nextpnr $(NEXTPNR_URL) $(NEXTPNR_REF) himbaechel/uarch/xilinx/meta

yosys: fetch
	cmake -G Ninja -S $(UPSTREAM)/yosys -B $(BUILD_DIR)/yosys -DCMAKE_BUILD_TYPE=$(BUILD_TYPE) \
		-DCMAKE_INSTALL_PREFIX=$(PREFIX) $(if $(CCACHE),-DYOSYS_COMPILER_LAUNCHER=ccache) $(YOSYS_CMAKE_ARGS)
	cmake --build $(BUILD_DIR)/yosys --parallel $(JOBS)
	cmake --install $(BUILD_DIR)/yosys > /dev/null

# The uarch is linked into the nextpnr checkout (ignored there in .git/info/exclude) and registered by
# scripts/nextpnr-uarch.cmake; the chipdb is generated from toolflow/xc2064db during the build.
nextpnr: fetch
	ln -sfn $(CURDIR)/toolflow/nextpnr $(UARCH_LINK)
	grep -qxF /himbaechel/uarch/xc2064 $(UPSTREAM)/nextpnr/.git/info/exclude 2>/dev/null || \
		echo /himbaechel/uarch/xc2064 >> $(UPSTREAM)/nextpnr/.git/info/exclude
	cmake -G Ninja -S $(UPSTREAM)/nextpnr -B $(BUILD_DIR)/nextpnr -DCMAKE_BUILD_TYPE=$(BUILD_TYPE) \
		-DCMAKE_INSTALL_PREFIX=$(PREFIX) -DARCH=himbaechel -DHIMBAECHEL_UARCH=xc2064 \
		-DCMAKE_PROJECT_nextpnr_INCLUDE=$(CURDIR)/scripts/nextpnr-uarch.cmake -DPRJFREEMAN_UARCHES=xc2064 \
		-DBUILD_PYTHON=ON -DBUILD_GUI=$(GUI) -DBUILD_TESTS=OFF \
		$(if $(CCACHE),-DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache) $(NEXTPNR_CMAKE_ARGS)
	cmake --build $(BUILD_DIR)/nextpnr --parallel $(JOBS)
	cmake --install $(BUILD_DIR)/nextpnr > /dev/null

plugin: yosys
	$(MAKE) -C toolflow/yosys YOSYS_CONFIG=$(PREFIX)/bin/yosys-config BUILD=$(BUILD_DIR)/yosys-plugin

test: all
	bash test/run.sh
	bash test/bitstreams.sh

flow: all
	bash flow.sh $(DESIGN) $(ARGS)

clean:
	rm -rf $(BUILD_DIR)/yosys $(BUILD_DIR)/nextpnr $(BUILD_DIR)/yosys-plugin $(PREFIX)

distclean:
	rm -rf $(BUILD_DIR)
