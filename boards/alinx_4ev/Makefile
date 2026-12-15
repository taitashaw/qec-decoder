SHELL := /bin/bash

PROJECT := qec_alinx_4ev
HW_DIR := $(abspath $(CURDIR)/hw)
XPR := $(HW_DIR)/$(PROJECT).xpr
VIVADO ?= /media/shahbaaz/xpg_s70_nvme/xilinx_2025_1/2025.1/Vivado/bin/vivado
JOBS ?= 4

.PHONY: clean_hw open_hw build_hw

# Remove generated Vivado state, but preserve the project sources and .xpr.
clean_hw:
	@test -d "$(HW_DIR)" || { echo "Missing $(HW_DIR)" >&2; exit 1; }
	rm -rf -- \
		"$(HW_DIR)/$(PROJECT).cache" \
		"$(HW_DIR)/$(PROJECT).gen" \
		"$(HW_DIR)/$(PROJECT).hw" \
		"$(HW_DIR)/$(PROJECT).ip_user_files" \
		"$(HW_DIR)/$(PROJECT).sim" \
		"$(HW_DIR)/$(PROJECT).runs" \
		"$(CURDIR)/xsa" \
		"$(HW_DIR)/.Xil" \
		"$(HW_DIR)"/*.jou \
		"$(HW_DIR)"/*.log \
		"$(HW_DIR)"/vivado_pid*.str
	@test -d "$(HW_DIR)/$(PROJECT).srcs" && test -f "$(XPR)"
	@echo "Preserved $(PROJECT).srcs and $(PROJECT).xpr"

# Open the project and its block design in Vivado GUI mode.
open_hw:
	@test -x "$(VIVADO)" || { echo "Vivado not found: $(VIVADO)" >&2; exit 1; }
	@test -f "$(XPR)" || { echo "Project not found: $(XPR)" >&2; exit 1; }
	cd "$(HW_DIR)" && "$(VIVADO)" -mode gui -nojournal -log open_hw.log \
		-source "$(CURDIR)/scripts/open_hw.tcl" -tclargs "$(XPR)"

# Build the current project entirely through Vivado batch mode.
build_hw:
	@test -x "$(VIVADO)" || { echo "Vivado not found: $(VIVADO)" >&2; exit 1; }
	@test -f "$(XPR)" || { echo "Project not found: $(XPR)" >&2; exit 1; }
	cd "$(HW_DIR)" && "$(VIVADO)" -mode batch -nojournal -nolog \
		-source "$(CURDIR)/scripts/build_hw.tcl" -tclargs "$(XPR)" "$(JOBS)"
