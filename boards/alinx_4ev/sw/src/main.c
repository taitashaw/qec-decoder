#include "xaxidma.h"
#include "xil_cache.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "xil_types.h"
#include "xparameters.h"
#include "xstatus.h"

#include <stdint.h>

#define QEC_BASE 0x80010000
#define QEC_CTRL 0x000U
#define QEC_STATUS 0x004U
#define QEC_ID 0x008U
#define QEC_D 0x010U
#define QEC_ROUNDS 0x014U
#define QEC_NZDET 0x018U
#define QEC_BEATS 0x01CU
#define QEC_BATCH_LEN 0x020U
#define QEC_RES_BEATS 0x02CU
#define QEC_NEDGE 0x030U
#define QEC_CTRL_ENABLE 1U
#define QEC_CTRL_CLEAR 2U
#define QEC_STATUS_BUSY 1U

typedef struct { uint64_t correction; uint32_t prediction; } model_result_t;

/* C reference oracle for the current d=3, ROUNDS=1 bitstream. */
static model_result_t model_decode(uint64_t syndrome)
{
    model_result_t r;
    switch (syndrome & 0xFU) {
    case 0x00U: r.correction = 0x000U; r.prediction = 0U; break;
    case 0x06U: r.correction = 0x010U; r.prediction = 0U; break;
    case 0x08U: r.correction = 0x004U; r.prediction = 1U; break;
    case 0x02U: r.correction = 0x001U; r.prediction = 1U; break;
    default: r.correction = 0U; r.prediction = 0xFFFFFFFFU; break;
    }
    return r;
}

static uint32_t qec_read(uint32_t offset) { return Xil_In32(QEC_BASE + offset); }
static void qec_write(uint32_t offset, uint32_t value) { Xil_Out32(QEC_BASE + offset, value); }

static int wait_qec_idle(void)
{
    uint32_t i;
    for (i = 0U; i < 100000000U; ++i)
        if ((qec_read(QEC_STATUS) & QEC_STATUS_BUSY) == 0U) return 1;
    return 0;
}

static int check_qec_identity(void)
{
    uint32_t id = qec_read(QEC_ID);
    uint32_t d = qec_read(QEC_D);
    uint32_t rounds = qec_read(QEC_ROUNDS);
    uint32_t nzdet = qec_read(QEC_NZDET);
    uint32_t beats = qec_read(QEC_BEATS);
    uint32_t res_beats = qec_read(QEC_RES_BEATS);
    uint32_t nedge = qec_read(QEC_NEDGE);
    xil_printf("QEC ID=%08x D=%d R=%d NZDET=%d BEATS=%d RES_BEATS=%d NEDGE=%d\r\n",
               id, d, rounds, nzdet, beats, res_beats, nedge);
    return id == 0x51454344U && d == 3U && rounds == 1U && nzdet == 4U &&
           beats == 1U && res_beats == 2U && nedge == 9U;
}

static int run_case(XAxiDma *dma, uint64_t syndrome)
{
    static uint64_t input __attribute__((aligned(64)));
    static uint64_t output[2] __attribute__((aligned(64)));
    model_result_t expected = model_decode(syndrome);
    uint32_t header;
    uint64_t correction;
    uint32_t i;
    int status, tx_done = 0, rx_done = 0, pass;

    input = syndrome;
    output[0] = UINT64_MAX;
    output[1] = UINT64_MAX;
    Xil_DCacheFlushRange((UINTPTR)&input, sizeof(input));
    Xil_DCacheFlushRange((UINTPTR)output, sizeof(output));

    qec_write(QEC_CTRL, 0U);
    if (!wait_qec_idle()) return 0;
    qec_write(QEC_CTRL, QEC_CTRL_CLEAR);
    qec_write(QEC_BATCH_LEN, 1U);

    status = XAxiDma_SimpleTransfer(dma, (UINTPTR)output, sizeof(output),
                                    XAXIDMA_DEVICE_TO_DMA);
    if (status != XST_SUCCESS) { xil_printf("S2MM setup failed: %d\r\n", status); return 0; }
    qec_write(QEC_CTRL, QEC_CTRL_ENABLE);
    status = XAxiDma_SimpleTransfer(dma, (UINTPTR)&input, sizeof(input),
                                    XAXIDMA_DMA_TO_DEVICE);
    if (status != XST_SUCCESS) {
        xil_printf("MM2S setup failed: %d\r\n", status);
        qec_write(QEC_CTRL, 0U);
        return 0;
    }

    for (i = 0U; i < 100000000U; ++i) {
        tx_done = !XAxiDma_Busy(dma, XAXIDMA_DMA_TO_DEVICE);
        rx_done = !XAxiDma_Busy(dma, XAXIDMA_DEVICE_TO_DMA);
        if (tx_done && rx_done) break;
    }
    Xil_DCacheInvalidateRange((UINTPTR)output, sizeof(output));
    qec_write(QEC_CTRL, 0U);

    header = (uint32_t)output[0];
    correction = output[1];
    pass = tx_done && rx_done && (header & 1U) == expected.prediction &&
           correction == expected.correction && (header & 7U) == expected.prediction;
    xil_printf("CASE syn=%02x header=%08x corr=%08x%08x exp=%08x%08x %s\r\n",
               (unsigned)syndrome, header, (uint32_t)(correction >> 32),
               (uint32_t)correction, (uint32_t)(expected.correction >> 32),
               (uint32_t)expected.correction, pass ? "PASS" : "FAIL");
    return pass;
}

int main(void)
{
#ifndef XPAR_XAXIDMA_0_BASEADDR
    xil_printf("XPAR_XAXIDMA_0_BASEADDR is not defined\r\n");
    return 1;
#else
    XAxiDma dma;
    XAxiDma_Config *config;
    static const uint64_t tests[] = {0x00U, 0x06U, 0x08U, 0x02U};
    unsigned i;
    int status, pass = 1;

    xil_printf("qec_hw_test: ALINX 4EV standalone C smoke test\r\n");
    config = XAxiDma_LookupConfig(XPAR_XAXIDMA_0_BASEADDR);
    if (config == NULL) { xil_printf("XAxiDma configuration not found\r\n"); return 1; }
    status = XAxiDma_CfgInitialize(&dma, config);
    if (status != XST_SUCCESS) { xil_printf("XAxiDma initialization failed: %d\r\n", status); return 1; }
    if (XAxiDma_HasSg(&dma)) { xil_printf("Scatter-gather DMA enabled; simple mode required\r\n"); return 1; }
    XAxiDma_IntrDisable(&dma, XAXIDMA_IRQ_ALL_MASK, XAXIDMA_DMA_TO_DEVICE);
    XAxiDma_IntrDisable(&dma, XAXIDMA_IRQ_ALL_MASK, XAXIDMA_DEVICE_TO_DMA);
    XAxiDma_Reset(&dma);
    while (!XAxiDma_ResetIsDone(&dma)) { }

    // if (!check_qec_identity()) { xil_printf("QEC identity/configuration check FAILED\r\n"); return 2; }
    for (i = 0U; i < sizeof(tests) / sizeof(tests[0]); ++i)
        pass = run_case(&dma, tests[i]) && pass;
    qec_write(QEC_CTRL, 0U);
    xil_printf("qec_hw_test: %s\r\n", pass ? "PASS" : "FAIL");
    return pass ? 0 : 3;
#endif
}
