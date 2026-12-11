/* SPDX-License-Identifier: MIT */
/*
 * Native C11 host test for unixnu/sp11/include/sp11_hw_map.h.
 *
 * Build & run (ASan + UBSan):
 *   mkdir -p build
 *   cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
 *      -Iunixnu/sp11/include tools/test-sp11-unixnu-hwmap.c -o build/test-sp11-unixnu-hwmap \
 *      && build/test-sp11-unixnu-hwmap
 */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

#include "sp11_hw_map.h"

struct mmio_region {
    const char *name;
    uint64_t base;
    uint64_t size;
};

static void test_cpu_mpidr_and_gicr(void)
{
    static const uint64_t expected[SP11_CPU_TOTAL_CORES] = {
        0x00000, 0x00100, 0x00200, 0x00300,
        0x10000, 0x10100, 0x10200, 0x10300,
        0x20000, 0x20100, 0x20200, 0x20300,
    };

    for (uint32_t i = 0; i < SP11_CPU_TOTAL_CORES; i++) {
        uint64_t mpidr = sp11_cpu_mpidr(i);
        assert(mpidr == expected[i]);
        assert(sp11_mpidr_to_logical(mpidr) == (int)i);
        /* Verify high MPIDR status bits (bit 31 RES1, bit 24 MT=0) are masked cleanly. */
        assert(sp11_mpidr_to_logical(mpidr | UINT64_C(0x80000000)) == (int)i);
        uint64_t gicr = sp11_gicr_addr(i);
        assert(gicr == SP11_GICR_BASE + (uint64_t)i * SP11_GICR_STRIDE);
        assert(gicr + SP11_GICR_STRIDE <= SP11_GICR_BASE + SP11_GICR_SIZE);
    }

    /* Negative cases: invalid affinities & out-of-range CPUs must fail closed. */
    assert(sp11_mpidr_to_logical(0x00001) == -1);   /* Aff0 non-zero */
    assert(sp11_mpidr_to_logical(0x00400) == -1);   /* core 4 out of cluster */
    assert(sp11_mpidr_to_logical(0x30000) == -1);   /* cluster 3 does not exist */
    assert(sp11_mpidr_to_logical(UINT64_C(1) << 32) == -1); /* Aff3 non-zero */
    assert(sp11_gicr_addr(SP11_CPU_TOTAL_CORES) == 0u);
    assert(SP11_ARMCPU_SPI_IPI_BASE == 1008u);
    assert(SP11_ARMCPU_SPI_IPI_LAST == 1019u);
}

static void test_display_60_120hz_math(void)
{
    uint32_t hz60 = sp11_disp_refresh_mhz(SP11_DISP_60HZ_VTOTAL);
    uint32_t hz120 = sp11_disp_refresh_mhz(SP11_DISP_120HZ_VTOTAL);
    assert(hz60 == 60000u);
    assert(hz120 == 120000u);
    assert(sp11_disp_refresh_mhz(0u) == 0u);
    assert(SP11_MDSS_DP3_AUX_BASE == SP11_MDSS_DP3_BASE + 0x200u);
    assert(SP11_DPCD_BL_REG_FIRST == 0x0721u && SP11_DPCD_BL_REG_LAST == 0x0723u);
    assert(SP11_DPU_CTL0_INTF5_FLUSH == 0x20u);
    assert(SP11_DPU_CTL0_FLUSH_TRIGGER == UINT32_C(0x80000000));
}

static void test_geni_uart_baud_tolerance(void)
{
    uint32_t div = 0;

    /* SAM UART2: 64 MHz / 16 = 4.0 Mbaud exact (div=1). */
    assert(sp11_geni_baud_within_1pct(SP11_SAM_UART2_SRC_CLK_HZ,
                                      SP11_SAM_UART2_OVERSAMPLE,
                                      SP11_SAM_UART2_BAUD, &div));
    assert(div == 1u);

    /* WCN7850 BT UART14 primary SP11 rate: 51.2 MHz / 16 = 3.2 Mbaud exact (div=1). */
    assert(sp11_geni_baud_within_1pct(SP11_BT_SRC_CLK_3M2_HZ,
                                      SP11_BT_UART_OVERSAMPLE,
                                      SP11_BT_FAST_BAUD_3M2, &div));
    assert(div == 1u);

    /* WCN7850 BT UART14 mainline Linux GCC fallback: 48 MHz / 16 = 3.0 Mbaud exact (div=1). */
    assert(sp11_geni_baud_within_1pct(SP11_BT_SRC_CLK_3M0_HZ,
                                      SP11_BT_UART_OVERSAMPLE,
                                      SP11_BT_FAST_BAUD_3M0, &div));
    assert(div == 1u);

    /* Negative case: 48 MHz cannot hit 3.2 Mbaud within 1% (6.25% error -> MUST reject). */
    assert(!sp11_geni_baud_within_1pct(SP11_BT_SRC_CLK_3M0_HZ,
                                       SP11_BT_UART_OVERSAMPLE,
                                       SP11_BT_FAST_BAUD_3M2, &div));
    /* Negative case: unsupported oversampling or zero inputs -> MUST reject. */
    assert(!sp11_geni_baud_within_1pct(SP11_BT_SRC_CLK_3M2_HZ, 8u, SP11_BT_FAST_BAUD_3M2, &div));
    assert(!sp11_geni_baud_within_1pct(0u, 16u, 115200u, &div));
    assert(!sp11_geni_baud_within_1pct(51200000u, 16u, 0u, &div));
}

static void test_nvme_gpt_fence_and_irqs(void)
{
    /* Protected Windows/EFI/MSR/Recovery partitions 1..4 must always be rejected. */
    assert(!sp11_nvme_gpt_write_allowed(0u));
    assert(!sp11_nvme_gpt_write_allowed(1u));
    assert(!sp11_nvme_gpt_write_allowed(2u));
    assert(!sp11_nvme_gpt_write_allowed(3u));
    assert(!sp11_nvme_gpt_write_allowed(4u));
    /* GPT Entry #5 (macOS 27 APFS container) and higher dedicated test partitions allowed. */
    assert(sp11_nvme_gpt_write_allowed(SP11_NVME_MACOS_GPT_ENTRY));
    assert(sp11_nvme_gpt_write_allowed(6u));

    /* Verify GIC SPI->INTID conversion (+32). */
    assert(SP11_GPU_INTID == 332u);
    assert(SP11_SAM_UART2_INTID == 616u);
    assert(SP11_BT_UART14_INTID == 838u);
}

static void test_non_overlapping_mmio_windows(void)
{
    static const struct mmio_region regions[] = {
        {"bt-uart14",    SP11_BT_UART14_BASE,       SP11_BT_UART14_SIZE},
        {"sam-uart2",    SP11_SAM_UART2_BASE,       SP11_SAM_UART2_SIZE},
        {"gpu",          SP11_GPU_BASE,             SP11_GPU_SIZE},
        {"gpu-rscc",     SP11_GPU_RSCC_BASE,        SP11_GPU_RSCC_SIZE},
        {"gpu-gmu",      SP11_GPU_GMU_BASE,         SP11_GPU_GMU_SIZE},
        {"gpu-cx-misc",  SP11_GPU_CX_MISC_BASE,     SP11_GPU_CX_MISC_SIZE},
        {"gpu-smmu",     SP11_GPU_SMMU_BASE,        SP11_GPU_SMMU_SIZE},
        {"usb-1-ss0",    SP11_USB_1_SS0_BASE,       SP11_USB_1_SS0_SIZE},
        {"usb-1-ss1",    SP11_USB_1_SS1_BASE,       SP11_USB_1_SS1_SIZE},
        {"mdss",         SP11_MDSS_BASE,            0x1000u},
        {"dpu-ctl0",     SP11_DPU_CTL0_BASE,        0x1000u},
        {"dpu-intf5",    SP11_DPU_INTF5_BASE,       0x1000u},
        {"mdss-dp3",     SP11_MDSS_DP3_BASE,        0x1000u},
        {"tsens-srot",   SP11_TSENS_SROT_BASE,      SP11_TSENS_TOTAL_SPAN},
        {"tsens-tm",     SP11_TSENS_TM_BASE,        SP11_TSENS_TOTAL_SPAN},
        {"apps-smmu",    SP11_APPS_SMMU_BASE,       SP11_APPS_SMMU_SIZE},
        {"pcie-smmu",    SP11_PCIE_SMMU_BASE,       SP11_PCIE_SMMU_SIZE},
        {"gicd",         SP11_GICD_BASE,            SP11_GICD_SIZE},
        {"gic-its",      SP11_GIC_ITS_BASE,         SP11_GIC_ITS_SIZE},
        {"gicr",         SP11_GICR_BASE,            SP11_GICR_SIZE},
        {"cpucp-scmi",   SP11_CPUCP_SCMI_PAGE_BASE, SP11_CPUCP_SCMI_PAGE_SIZE},
        {"nvme-ecam",    SP11_NVME_ECAM_BASE,       SP11_NVME_ECAM_SIZE},
        {"wifi-ecam",    SP11_WIFI_ECAM_BASE,       SP11_WIFI_ECAM_SIZE},
    };
    const size_t n = sizeof(regions) / sizeof(regions[0]);

    for (size_t i = 0; i < n; i++) {
        assert(regions[i].size > 0u);
        assert((regions[i].base & (SP11_PAGE_SIZE_4K - 1u)) == 0u);
        assert((regions[i].size & (SP11_PAGE_SIZE_4K - 1u)) == 0u);
        uint64_t end_i = regions[i].base + regions[i].size;
        assert(end_i > regions[i].base);
        for (size_t j = i + 1; j < n; j++) {
            uint64_t end_j = regions[j].base + regions[j].size;
            bool disjoint = (end_i <= regions[j].base) || (end_j <= regions[i].base);
            assert(disjoint);
        }
    }

    /* Verify CPUCP fastchannel offsets sit inside the mapped SCMI page. */
    assert(SP11_CPUCP_PDP0_LEVEL_GET >= SP11_CPUCP_SCMI_PAGE_BASE &&
           SP11_CPUCP_PDP2_LEVEL_GET + 4u <= SP11_CPUCP_SCMI_PAGE_BASE + SP11_CPUCP_SCMI_PAGE_SIZE);
}

int main(void)
{
    test_cpu_mpidr_and_gicr();
    test_display_60_120hz_math();
    test_geni_uart_baud_tolerance();
    test_nvme_gpt_fence_and_irqs();
    test_non_overlapping_mmio_windows();
    printf("PASS: sp11_hw_map invariants, timing math, baud dividers, GPT fence, and MMIO layout verified\n");
    return 0;
}
