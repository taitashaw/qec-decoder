# qec Verilator build.
#   make D=3 ROUNDS=1             -> obj_dir_d3_r1/Vqec_top
#   make ... TRACE=1              -> obj_dir_trace_d3_r1/Vqec_top (FST trace)
#   make ... STUB=1               -> obj_dir_stub_d3_r1/Vqec_top (port-exact stub, QSTB id)
#   make ... lint                 -> verilator --lint-only -Wall
#   make print-bin|print-vflags|print-rtl
#   make UNIT=<u> D=3 ROUNDS=1 unit -> obj_dir_unit_<u>_d3_r1/Vtb_<u> (self-checking SV testbench)
#   make UNIT=<u> ... print-unit-bin
VERILATOR ?= /usr/bin/verilator
HERE      := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
RTL_DIR   ?= $(HERE)../rtl
OBJ_ROOT  ?= $(HERE)
D         ?= 3
ROUNDS    ?= 1
TRACE     ?= 0
STUB      ?= 0

RTL := $(RTL_DIR)/qec_pkg.sv \
       $(RTL_DIR)/qec_reduce.sv \
       $(RTL_DIR)/qec_edge.sv \
       $(RTL_DIR)/qec_pe.sv \
       $(RTL_DIR)/qec_ctrl.sv \
       $(RTL_DIR)/qec_core.sv \
       $(RTL_DIR)/qec_axil.sv \
       $(RTL_DIR)/qec_stats.sv \
       $(RTL_DIR)/qec_axis_in.sv \
       $(RTL_DIR)/qec_axis_out.sv \
       $(RTL_DIR)/qec_top.sv \
       $(RTL_DIR)/qec_axi.v
TB  := $(HERE)tb_qec.cpp

VFLAGS := --cc --exe --build -j 8 -O3 --x-assign unique --x-initial unique \
          --top-module qec_top -CFLAGS "-O2 -std=c++17" \
          +define+QEC_D=$(D) +define+QEC_ROUNDS=$(ROUNDS)

OBJ_NAME := obj_dir
ifeq ($(TRACE),1)
OBJ_NAME := $(OBJ_NAME)_trace
VFLAGS   += --trace-fst --trace-structs
endif

ifeq ($(STUB),1)
OBJ_NAME := $(OBJ_NAME)_stub
GRAPH    := $(HERE)graphs/d$(D)_r$(ROUNDS).edges
NEDGE    := $(shell awk 'NR==1{print $$6}' $(GRAPH) 2>/dev/null)
RTL      := $(HERE)stub/qec_top_stub.sv
VFLAGS   += +define+QEC_NEDGE=$(NEDGE)
endif

OBJ := $(OBJ_ROOT)$(OBJ_NAME)_d$(D)_r$(ROUNDS)
BIN := $(OBJ)/Vqec_top

.PHONY: all lint clean print-bin print-vflags print-rtl check-nedge unit print-unit-bin
all: $(BIN)

check-nedge:
ifeq ($(STUB),1)
	@test -n "$(NEDGE)" || { echo "missing or empty graph header: $(GRAPH)" >&2; exit 1; }
endif

$(BIN): check-nedge $(RTL) $(TB) $(HERE)Makefile
	$(VERILATOR) $(VFLAGS) -Mdir $(OBJ) $(RTL) $(TB)

lint: check-nedge
	$(VERILATOR) --lint-only -Wall --top-module qec_top +define+QEC_D=$(D) +define+QEC_ROUNDS=$(ROUNDS) \
	  $(if $(filter 1,$(STUB)),+define+QEC_NEDGE=$(NEDGE)) $(RTL)

clean:
	rm -rf $(OBJ_ROOT)obj_dir_*

print-bin:
	@echo $(BIN)

print-vflags:
	@echo $(VFLAGS)

print-rtl:
	@echo $(RTL)

# Unit-test testbenches (sim/unit/tb_<UNIT>.sv), built with --binary --timing.
UNIT     ?=
UNIT_RTL := $(wildcard $(RTL_DIR)/qec_pkg.sv) $(filter-out %/qec_pkg.sv,$(sort $(wildcard $(RTL_DIR)/qec_*.sv)))
UNIT_OBJ := $(OBJ_ROOT)obj_dir_unit_$(UNIT)_d$(D)_r$(ROUNDS)
UNIT_BIN := $(UNIT_OBJ)/Vtb_$(UNIT)

unit: $(UNIT_BIN)

$(UNIT_BIN): $(UNIT_RTL) $(HERE)unit/tb_$(UNIT).sv $(HERE)unit/tb_common.svh $(HERE)Makefile
	$(VERILATOR) --binary --timing -j 8 -O3 --x-assign unique --x-initial unique \
	  +define+QEC_D=$(D) +define+QEC_ROUNDS=$(ROUNDS) -I$(HERE)unit --top-module tb_$(UNIT) \
	  -Mdir $(UNIT_OBJ) $(UNIT_RTL) $(HERE)unit/tb_$(UNIT).sv

print-unit-bin:
	@echo $(UNIT_BIN)
