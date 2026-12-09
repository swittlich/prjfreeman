# SPDX-License-Identifier: ISC
# Copyright (C) 2026 Sebastian Wittlich
# Included by the Makefile into the nextpnr build (-DCMAKE_PROJECT_nextpnr_INCLUDE=<this file>, after project()).
# Registers the Himbaechel microarchitecture xc2064 without changing files in the nextpnr checkout.
#
# The Makefile links toolflow/nextpnr to himbaechel/uarch/xc2064. himbaechel/CMakeLists.txt, however, checks
# HIMBAECHEL_UARCH against a hard-coded list (set(HIMBAECHEL_UARCHES ...)). A variable_watch appends our
# uarches as soon as that list is set; the normal loop then loads them with add_subdirectory like any other.
if (PRJFREEMAN_UARCHES)
    # macro instead of function: runs in the scope of himbaechel/CMakeLists.txt and changes the list there
    macro(_prjfreeman_extend_uarches _var _access)
        if ("${_access}" STREQUAL "MODIFIED_ACCESS" AND NOT _PRJFREEMAN_UARCHES_EXTENDED)
            set(_PRJFREEMAN_UARCHES_EXTENDED TRUE)
            list(APPEND HIMBAECHEL_UARCHES ${PRJFREEMAN_UARCHES})
            message(STATUS "prjfreeman: Himbaechel uarches registered: ${PRJFREEMAN_UARCHES}")
        endif()
    endmacro()
    variable_watch(HIMBAECHEL_UARCHES _prjfreeman_extend_uarches)
endif()
