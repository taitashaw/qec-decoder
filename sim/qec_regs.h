// qec_regs.h: qec_top AXI4-Lite register offsets and bit masks (SPEC 1.1).
// The testbench uses the offsets only; QEC_BASE is the board address (SPEC 1.5).
#pragma once
#include <cstdint>

constexpr uint32_t QEC_BASE = 0xA0000000u;

constexpr uint32_t A_CTRL        = 0x000;
constexpr uint32_t A_STATUS      = 0x004;
constexpr uint32_t A_ID          = 0x008;
constexpr uint32_t A_D           = 0x010;
constexpr uint32_t A_ROUNDS      = 0x014;
constexpr uint32_t A_NZDET       = 0x018;
constexpr uint32_t A_BEATS       = 0x01C;
constexpr uint32_t A_BATCH_LEN   = 0x020;
constexpr uint32_t A_HIST_SHIFT  = 0x024;
constexpr uint32_t A_CLK_MHZ     = 0x028;
constexpr uint32_t A_RES_BEATS   = 0x02C;
constexpr uint32_t A_NEDGE       = 0x030;
constexpr uint32_t A_SHOTS_IN    = 0x040;
constexpr uint32_t A_SHOTS_DONE  = 0x044;
constexpr uint32_t A_LEN_ERRS    = 0x048;
constexpr uint32_t A_OVERFLOWS   = 0x04C;
constexpr uint32_t A_PRED_ONES   = 0x050;
constexpr uint32_t A_EVENTS_TOTAL = 0x054;
constexpr uint32_t A_CYCLES_LAST = 0x058;
constexpr uint32_t A_CYCLES_MAX  = 0x05C;
constexpr uint32_t A_CYCLES_SUM_LO = 0x060;
constexpr uint32_t A_CYCLES_SUM_HI = 0x064;
constexpr uint32_t A_HIST0       = 0x080;   // HIST[k] at A_HIST0 + 4k (SPEC 1.3)
constexpr int      HIST_BINS     = 16;

constexpr uint32_t ID_VALUE = 0x51454344u;  // "QECD", the real qec_top
constexpr uint32_t ID_STUB  = 0x51535442u;  // "QSTB", the Verilator stub

constexpr uint32_t CTRL_ENABLE = 1u;   // CTRL bit0
constexpr uint32_t STATUS_BUSY = 1u;   // STATUS bit0
