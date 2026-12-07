# ZCU104 block design qec_bd

Filled from the `QEC_BD_CELL`, `QEC_ADDR OK` and `QEC_IRQ` lines of the stub build log
(`build/zcu104_stub/build.log`, `boards/zcu104/build.sh boards/zcu104/stub build/zcu104_stub`,
2026-11-22 18:40 PST, rerun after the interrupt order was changed to the SPEC 5.4 order, Vivado 2025.2, rc 0, WNS 1.806 ns at 150 MHz, 0 of 11916 failing).

| cell | VLNV | address (ps/Data unless named) | interrupt bit (pl_ps_irq0) |
|---|---|---|---|
| ps | xilinx.com:ip:zynq_ultra_ps_e:3.5 | master: M_AXI_HPM0_FPD; slaves S_AXI_HP0_FPD, S_AXI_HP1_FPD | receives irq_cc/dout |
| rst_pl0 | xilinx.com:ip:proc_sys_reset:5.0 | none | none |
| sc_ctl | xilinx.com:ip:smartconnect:1.0 | none (1 SI x 2 MI: M00 qec/s_axi, M01 axi_dma_0/S_AXI_LITE) | none |
| sc_mm2s | xilinx.com:ip:smartconnect:1.0 | none (axi_dma_0/M_AXI_MM2S to ps/S_AXI_HP0_FPD) | none |
| sc_s2mm | xilinx.com:ip:smartconnect:1.0 | none (axi_dma_0/M_AXI_S2MM to ps/S_AXI_HP1_FPD) | none |
| qec | xilinx.com:module_ref:qec_axi:1.0 | s_axi at 0xA0000000, 4 KB, last byte 0xA0000FFF | bit 2 (qec/irq) |
| axi_dma_0 | xilinx.com:ip:axi_dma:7.1 | S_AXI_LITE at 0xA0010000, 64 KB, last byte 0xA001FFFF; Data_MM2S: ps/SAXIGP2/HP0_DDR_LOW at 0x00000000, 2 GB; Data_S2MM: ps/SAXIGP3/HP1_DDR_LOW at 0x00000000, 2 GB (LPS_OCM and QSPI segments excluded) | bit 0 (mm2s_introut), bit 1 (s2mm_introut) |
| irq_cc | xilinx.com:ip:xlconcat:2.1 | none | concat of 3 (In0 mm2s_introut, In1 s2mm_introut, In2 qec/irq, SPEC 5.4), dout to ps/pl_ps_irq0 |
