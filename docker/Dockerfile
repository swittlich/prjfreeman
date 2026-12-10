# syntax=docker/dockerfile:1
# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Image with the OSS CAD Suite and the XC2064 tools (build context: the repo root).
#   /opt/oss-cad-suite   the suite, release OSS_CAD_SUITE_DATE (default from scripts/upstream.mk)
#   /opt/prjfreeman      nextpnr-himbaechel-xc2064 with its chipdb, the yosys plugin xc2064 (built against the
#                        yosys of the suite and also installed into it: yosys -m xc2064) and the Python tools
#                        xc2064pack, xc2064unpack, xc2064lca, xc2064netlist, xc2064xnf
# Stages: suite (download), build, pack and dist (/opt/prjfreeman as the release archive), runtime (the image).
#   make docker                                  -> image prjfreeman
#   make dist                                    -> dist/prjfreeman-tools-<version>-linux-x64-suite<date>.tgz
#   docker build -f docker/Dockerfile -t prjfreeman .
# Build arguments: OSS_CAD_SUITE_DATE (YYYY-MM-DD), VERSION (shown in /opt/prjfreeman/VERSION), DIST_NAME (name of
# the archive and its top folder).
# Start: docker/run.sh. Details: docs/docker.md.

ARG BASE=ubuntu:26.04

# ---- suite: the OSS CAD Suite release from GitHub ------------------------------------------------------------
FROM ${BASE} AS suite
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
ARG OSS_CAD_SUITE_DATE
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
	&& rm -rf /var/lib/apt/lists/*
COPY scripts/upstream.mk /tmp/upstream.mk
RUN date="${OSS_CAD_SUITE_DATE:-$(sed -n 's/^OSS_CAD_SUITE_DATE *?= *//p' /tmp/upstream.mk)}"; \
	url="https://github.com/YosysHQ/oss-cad-suite-build/releases/download/$date/oss-cad-suite-linux-x64-${date//-/}.tgz"; \
	echo "OSS CAD Suite $date: $url"; \
	curl -fsSL --retry 3 "$url" | tar -xz -C /opt; \
	echo "$date" > /opt/oss-cad-suite-date

# ---- build: nextpnr-himbaechel-xc2064, the yosys plugin, the Python tools -------------------------------------
FROM ${BASE} AS build
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
# Only the Boost parts nextpnr needs: libboost-all-dev pulls in GCC 16 without its C++ headers (via MPI and
# Fortran), clang then picks it and finds no <array>. clang compiles the plugin (see below).
RUN apt-get update && apt-get install -y --no-install-recommends \
		build-essential clang cmake ninja-build git ca-certificates pkg-config python3 python3-dev \
		libboost-dev libboost-program-options-dev libboost-iostreams-dev libboost-thread-dev \
		libeigen3-dev qt6-base-dev libgl-dev \
	&& rm -rf /var/lib/apt/lists/*
COPY --from=suite /opt/oss-cad-suite /opt/oss-cad-suite
COPY --from=suite /opt/oss-cad-suite-date /opt/oss-cad-suite-date
WORKDIR /src
COPY Makefile ./
COPY scripts scripts
RUN make fetch-nextpnr BUILD_DIR=/build
COPY toolflow toolflow
# nextpnr with only the uarch xc2064 as its own program (HIMBAECHEL_SPLIT), chipdb in share/nextpnr
RUN make nextpnr BUILD_DIR=/build PREFIX=/opt/prjfreeman GUI=ON NEXTPNR_CMAKE_ARGS=-DHIMBAECHEL_SPLIT=ON
# the plugin against the yosys of the suite; its yosys-config compiles with /usr/bin/clang++ (the compiler of that
# yosys). The plugin finds its cells via +/xc2064.
RUN make -C toolflow/yosys install BUILD=/build/yosys-plugin \
		YOSYS_CONFIG=/opt/oss-cad-suite/bin/yosys-config DATDIR=/opt/prjfreeman/share/yosys
# the Python tools with the package xc2064db (they find it next to themselves)
RUN mkdir -p /opt/prjfreeman/lib/prjfreeman \
	&& cp -r toolflow/tools toolflow/xc2064db /opt/prjfreeman/lib/prjfreeman/ \
	&& find /opt/prjfreeman/lib -name __pycache__ -prune -exec rm -rf {} + \
	&& chmod 755 /opt/prjfreeman/lib/prjfreeman/tools/* \
	&& for t in /opt/prjfreeman/lib/prjfreeman/tools/*; do \
		ln -s "../lib/prjfreeman/tools/$(basename "$t")" /opt/prjfreeman/bin/; \
	done
COPY docker/README.dist.md /opt/prjfreeman/README.md
ARG VERSION=dev
RUN { echo "prjfreeman $VERSION"; \
		echo "OSS CAD Suite $(cat /opt/oss-cad-suite-date) (linux-x64)"; \
		/opt/oss-cad-suite/bin/yosys -V; \
		/opt/prjfreeman/bin/nextpnr-himbaechel-xc2064 --version 2>&1; \
	} | tee /opt/prjfreeman/VERSION
# the Ubuntu packages that nextpnr needs at runtime (for the runtime stage)
RUN ldd /opt/prjfreeman/bin/nextpnr-himbaechel-xc2064 | awk '/=> \// { print $3 }' | xargs realpath \
	| xargs dpkg -S 2>/dev/null | cut -d: -f1 | sort -u | tee /opt/runtime-packages.txt

# ---- dist: only the XC2064 tools as the release archive <DIST_NAME>.tgz (make dist) --------------------------
# Packed here and not on the host: there file modes can get lost (e.g. under Windows).
FROM build AS pack
ARG DIST_NAME=prjfreeman-tools
RUN mkdir /out && cp -a /opt/prjfreeman "/tmp/$DIST_NAME" && tar -C /tmp -czf "/out/$DIST_NAME.tgz" "$DIST_NAME"

FROM scratch AS dist
COPY --from=pack /out/ /

# ---- runtime: the image ---------------------------------------------------------------------------------------
FROM ${BASE} AS runtime
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
COPY --from=build /opt/runtime-packages.txt /tmp/
RUN apt-get update && apt-get install -y --no-install-recommends $(cat /tmp/runtime-packages.txt) \
		qt6-qpa-plugins libgl1-mesa-dri fonts-dejavu-core \
		python3 python3-serial python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets \
		make git ca-certificates less \
	&& rm -rf /var/lib/apt/lists/* /tmp/runtime-packages.txt
COPY --from=suite /opt/oss-cad-suite /opt/oss-cad-suite
COPY --from=build /opt/prjfreeman /opt/prjfreeman
# the plugin and its cells where the yosys of the suite looks for them (yosys -m xc2064, +/xc2064)
COPY --from=build /opt/prjfreeman/share/yosys /opt/oss-cad-suite/share/yosys
ENV PATH=/opt/prjfreeman/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/opt/oss-cad-suite/bin \
	NEXTPNR=nextpnr-himbaechel-xc2064 \
	XC2064_PLUGIN=xc2064 \
	LANG=C.UTF-8
RUN ! ldd /opt/prjfreeman/bin/nextpnr-himbaechel-xc2064 | grep "not found" \
	&& yosys -q -m xc2064 -p "help synth_xc2064" >/dev/null \
	&& xc2064pack --help >/dev/null \
	&& python3 -c "import serial, PySide6.QtWidgets"
LABEL org.opencontainers.image.source="https://github.com/swittlich/prjfreeman" \
	org.opencontainers.image.description="OSS CAD Suite with the XC2064 tools of prjfreeman" \
	org.opencontainers.image.licenses="ISC"
WORKDIR /work
CMD ["bash"]
