# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Builds the Yosys plugin of the xc2064 architecture. Usually called by the top-level Makefile (make plugin)
# and by flow.sh/test/run.sh (scripts/lib.sh), with BUILD=<build dir>/yosys-plugin.
#   make                                  -> build/xc2064.so against the yosys-config in PATH
#   make YOSYS_CONFIG=<yosys-build>/yosys-config BUILD=build-debug
#                                         -> against a specific yosys build (e.g. for debugging)
#   make install [YOSYS_CONFIG=...] [DATDIR=<share/yosys>] [DESTDIR=...]
#                                         -> optimized build for a distribution (Docker image, release archive):
#                                            plugins/xc2064.so and xc2064/cells_{sim,map}.v under DATDIR (default:
#                                            the share/yosys of that yosys); the plugin finds the cells via +/xc2064
# The plugin must be built with the same yosys that loads it.

YOSYS_CONFIG ?= yosys-config
BUILD        ?= build
NAME         := xc2064
SRCS         := synth_$(NAME).cc
EXTRA_FLAGS  ?= -ggdb -O0
DATDIR       ?= $(shell $(YOSYS_CONFIG) --datdir)
# Rebuild when a different yosys has been installed (e.g. with pyosys: different struct layouts)
YOSYS_HDRS   := $(wildcard $(shell $(YOSYS_CONFIG) --datdir 2>/dev/null)/include/kernel/*.h)

.PHONY: all install clean

all: $(BUILD)/$(NAME).so

$(BUILD)/$(NAME).so: $(SRCS) $(YOSYS_HDRS) | $(BUILD)
	$(YOSYS_CONFIG) --build $@ $(SRCS) $(EXTRA_FLAGS) -DXC2064_DATDIR='"$(CURDIR)"'

$(BUILD)/dist/$(NAME).so: $(SRCS) $(YOSYS_HDRS)
	mkdir -p $(@D)
	$(YOSYS_CONFIG) --build $@ $(SRCS) -O2

install: $(BUILD)/dist/$(NAME).so
	install -D -m 755 $< $(DESTDIR)$(DATDIR)/plugins/$(NAME).so
	install -D -m 644 cells_sim.v $(DESTDIR)$(DATDIR)/$(NAME)/cells_sim.v
	install -D -m 644 cells_map.v $(DESTDIR)$(DATDIR)/$(NAME)/cells_map.v

$(BUILD):
	mkdir -p $@

clean:
	rm -rf build build-debug
