/* SPDX-License-Identifier: MIT */
/*
 * Authoritative Surface Pro 11 (Denali, Snapdragon X Elite X1E80100 Hamoa)
 * hardware register map and architectural invariants for the experimental
 * UniXNU 4 KiB XNU port.
 *
 * Provenance & evidence discipline:
 * - Physical addresses, IRQs, display timings, SCMI addresses, GPU chip IDs,
 *   SAM UART2 constants, and WCN7850 Wi-Fi/BT constants are taken from
 *   live-verified SP11 runs on this unit (Snapintosh x-elite bring-up) and
 *   cross-checked against mainline Linux hamoa.dtsi / x1-microsoft-denali.dtsi
 *   (torvalds/linux@b3b75d4f18c4).
 * - UniXNU boot status on SP11 is UNIMPLEMENTED / NOT RUN; this header models
 *   hardware contracts for offline validation and future Stage 1-3 drivers.
 * - Freestanding C11 (stdint.h, stdbool.h, stddef.h only): usable in host
 *   tests, DarwinBoot helpers, and static XNU kernel archives without libc.
 */
#ifndef SNAP_UNIXNU_SP11_HW_MAP_H
#define SNAP_UNIXNU_SP11_HW_MAP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* =========================================================================
 * 1. SoC / CPU / GICv3 / Timer / PSCI / CPUCP SCMI (Stage 1)
 * ========================================================================= */

#define SP11_SOC_MIDR_ORYON_V1      UINT32_C(0x512F0011)
#define SP11_CPU_CLUSTERS           3u
#define SP11_CPU_CORES_PER_CLUSTER  4u
#define SP11_CPU_TOTAL_CORES        (SP11_CPU_CLUSTERS * SP11_CPU_CORES_PER_CLUSTER)

#define SP11_MPIDR_AFFINITY_MASK    UINT64_C(0x000000FF00FFFFFF)
#define SP11_MPIDR_CORE_SHIFT       8u   /* Aff1 */
#define SP11_MPIDR_CLUSTER_SHIFT    16u  /* Aff2 */

#define SP11_GICD_BASE              UINT64_C(0x17000000)
#define SP11_GICD_SIZE              UINT64_C(0x00010000)
#define SP11_GIC_ITS_BASE           UINT64_C(0x17040000)
#define SP11_GIC_ITS_SIZE           UINT64_C(0x00040000)
#define SP11_GICR_BASE              UINT64_C(0x17080000)
#define SP11_GICR_STRIDE            UINT64_C(0x00040000)
#define SP11_GICR_SIZE              (SP11_GICR_STRIDE * SP11_CPU_TOTAL_CORES)

/* GICv3 INTID helpers (SPI N => INTID 32 + N; PPI N => INTID 16 + N). */
#define SP11_GIC_SPI_TO_INTID(spi)  (32u + (uint32_t)(spi))
#define SP11_GIC_PPI_TO_INTID(ppi)  (16u + (uint32_t)(ppi))

/* Architected timer: 19.2 MHz hardware counter, scaled 5/4 to 24 MHz for Apple userland. */
#define SP11_CNTFRQ_HZ              UINT64_C(19200000)
#define SP11_APPLE_TIMEBASE_HZ      UINT64_C(24000000)
#define SP11_TIMER_VIRT_PPI_INTID   27u
#define SP11_TIMER_PHYS_PPI_INTID   30u
#define SP11_TIMER_HYP_PPI_INTID    26u

/* Software-pended SPI IPI range used by ArmCpu with armcpu-spi-ipi=1 (12 slots).
 * Live SP11 GIC-600AE GICD_TYPER=0xf87f051e -> ITLinesNumber=30 -> max INTID=991
 * (INTIDs 1008..1019 are RAZ/WI; INTIDs 960..971 verified writable & routable). */
#define SP11_ARMCPU_SPI_IPI_BASE    960u
#define SP11_ARMCPU_SPI_IPI_LAST    (SP11_ARMCPU_SPI_IPI_BASE + SP11_CPU_TOTAL_CORES - 1u)

/* APSS watchdog (accessible only at EL2; never write at EL1 under Gunyah). */
#define SP11_APSS_WDOG_BASE         UINT64_C(0x17410000)

/* CPUCP SCMI v4 perf protocol (0x13), 3 domains PDP0..2, 13 OPPs (0.806..3.42 GHz).
 * Verified from hamoa.dtsi (cpucp_mbox@17430000/18830000, sram@18b4e000) & live SP11. */
#define SP11_CPUCP_SCMI_PAGE_BASE   UINT64_C(0x17430000)
#define SP11_CPUCP_SCMI_PAGE_SIZE   UINT64_C(0x00001000)
#define SP11_CPUCP_RX_MBOX_BASE     UINT64_C(0x17430000)
#define SP11_CPUCP_RX_MBOX_SIZE     UINT64_C(0x00010000)
#define SP11_CPUCP_TX_MBOX_BASE     UINT64_C(0x18830000)
#define SP11_CPUCP_TX_MBOX_SIZE     UINT64_C(0x00010000)
#define SP11_CPUCP_TX_DB_CH0_OFF    UINT32_C(0x00000104)
#define SP11_CPUCP_RX_STAT_OFF      UINT32_C(0x00004400)
#define SP11_CPUCP_RX_CLEAR_OFF     UINT32_C(0x00004800)
#define SP11_CPUCP_RX_ENABLE_OFF    UINT32_C(0x00004C00)
#define SP11_CPUCP_SHMEM_BASE       UINT64_C(0x18B4E000)
#define SP11_CPUCP_SHMEM_SIZE       UINT32_C(0x00000200)
#define SP11_CPUCP_SCMI_PROTO_BASE  0x10u
#define SP11_CPUCP_SCMI_PROTO_PERF  0x13u
#define SP11_CPUCP_SCMI_DOMAINS     3u
#define SP11_CPUCP_SCMI_OPP_COUNT   13u
#define SP11_CPUCP_OPP_MIN_KHZ      UINT32_C(806400)
#define SP11_CPUCP_OPP_MAX_KHZ      UINT32_C(3420000)
#define SP11_CPUCP_PDP0_LEVEL_GET   UINT64_C(0x17430118)
#define SP11_CPUCP_PDP1_LEVEL_GET   UINT64_C(0x17430120)
#define SP11_CPUCP_PDP2_LEVEL_GET   UINT64_C(0x17430128)

/* =========================================================================
 * 2. Memory & 4 KiB Bootstrap Constraints (Stage 1)
 * ========================================================================= */

#define SP11_PAGE_SHIFT_4K          12u
#define SP11_PAGE_SIZE_4K           (UINT64_C(1) << SP11_PAGE_SHIFT_4K)
#define SP11_DRAM_HIGH_BASE         UINT64_C(0x880000000)
#define SP11_DRAM_HIGH_END          UINT64_C(0x1000000000)
/* UniXNU 16-page 4 KiB bootstrap table pool maps at most 6 GiB initially. */
#define SP11_UNIXNU_STAGE1_MEM_MAX  UINT64_C(0x180000000)

/* =========================================================================
 * 3. Display: ATNA30DW01-1 2880x1920 OLED, DPU 9.2 INTF_5 / DP3 (Stage 1/3)
 * ========================================================================= */

#define SP11_DISP_WIDTH             2880u
#define SP11_DISP_HEIGHT            1920u
#define SP11_DISP_STRIDE_PX         2880u
#define SP11_DISP_BPP               4u      /* UEFI GOP FMT=1 (BGRA8888) */
#define SP11_DISP_DATABUS_WIDEN     1u      /* 2 pixels per DPU clock */
#define SP11_DISP_LINE_CLOCKS       1520u   /* INTF_HSYNC_CTL high half = 0x5F0 */
#define SP11_DISP_PCLK_HZ           UINT64_C(712091000)

#define SP11_MDSS_BASE              UINT64_C(0x0AE00000)
#define SP11_DPU_CTL0_BASE          UINT64_C(0x0AE16000)
#define SP11_DPU_INTF5_BASE         UINT64_C(0x0AE3A000)
#define SP11_MDSS_DP3_BASE          UINT64_C(0x0AEA0000)
#define SP11_MDSS_DP3_AUX_BASE      UINT64_C(0x0AEA0200)
#define SP11_DPU_HW_VER_9_2         UINT32_C(0x90020000)

/* Seamless 60 Hz <-> 120 Hz timing parameters (zero DP link retrain). */
#define SP11_DISP_60HZ_VTOTAL       3904u
#define SP11_DISP_120HZ_VTOTAL      1952u
#define SP11_DISP_120HZ_VSTART      24u
#define SP11_DPU_CTL0_INTF5_FLUSH   UINT32_C(0x00000020)
#define SP11_DPU_CTL0_FLUSH_TRIGGER UINT32_C(0x80000000)

/* DPCD 12-bit PWM backlight registers on DP3_AUX (0x721..0x723). */
#define SP11_DPCD_BL_REG_FIRST      0x0721u
#define SP11_DPCD_BL_REG_LAST       0x0723u
#define SP11_DPCD_BL_MAX_12BIT      0x0FFFu

/* =========================================================================
 * 4. Storage (NVMe PCIe6a) & USB-C (Stage 2)
 * ========================================================================= */

#define SP11_APPS_SMMU_BASE         UINT64_C(0x15000000)
#define SP11_APPS_SMMU_SIZE         UINT64_C(0x00100000)
#define SP11_PCIE_SMMU_BASE         UINT64_C(0x15400000)
#define SP11_PCIE_SMMU_SIZE         UINT64_C(0x00080000)

#define SP11_USB_1_SS0_BASE         UINT64_C(0x0A600000)
#define SP11_USB_1_SS0_SIZE         UINT64_C(0x000FD000)
#define SP11_USB_1_SS1_BASE         UINT64_C(0x0A800000)
#define SP11_USB_1_SS1_SIZE         UINT64_C(0x000FD000)

#define SP11_NVME_PCI_SEG           6u
#define SP11_NVME_ECAM_BASE         UINT64_C(0x70000000)
#define SP11_NVME_ECAM_SIZE         UINT64_C(0x00200000)
#define SP11_NVME_RP_VID            0x17CBu
#define SP11_NVME_RP_DID            0x0111u
#define SP11_NVME_EP_VID            0x144Du /* Samsung */
#define SP11_NVME_EP_DID            0xA80Bu
#define SP11_NVME_STREAM_ID_BASE    UINT32_C(0x00060000)
/* Existing macOS 27 APFS container lives on GPT Entry #5 (1-based). Entries 1..4 are protected. */
#define SP11_NVME_MACOS_GPT_ENTRY   5u
#define SP11_NVME_PROTECTED_MAX_GPT 4u

/* =========================================================================
 * 5. Input & Battery: Surface Serial Hub over GENI UART2 (Stage 2)
 * ========================================================================= */

#define SP11_SAM_UART2_BASE         UINT64_C(0x00B88000)
#define SP11_SAM_UART2_SIZE         UINT64_C(0x00004000)
#define SP11_SAM_UART2_SPI          584u
#define SP11_SAM_UART2_INTID        SP11_GIC_SPI_TO_INTID(SP11_SAM_UART2_SPI)
#define SP11_SAM_UART2_SRC_CLK_HZ   UINT32_C(64000000)
#define SP11_SAM_UART2_BAUD         UINT32_C(4000000)
#define SP11_SAM_UART2_OVERSAMPLE   16u
#define SP11_SAM_GPIO_FIRST         8u
#define SP11_SAM_GPIO_LAST          11u
#define SP11_SAM_GPIO_WAKE          91u
#define SP11_SAM_HID_IID_KEYBOARD   1u
#define SP11_SAM_HID_IID_TOUCHPAD   3u
#define SP11_SAM_TC_BATTERY         0x02u

/* Verified Hamoa GCC_QUPV3_WRAP0_S2 clock control (Linux gcc-x1e80100.c + SP11 live Q1N1 a2dc45a):
 * Surface UEFI leaves GCC_QUPV3_WRAP0_S2_CLK gated OFF at handoff, so standalone UniXNU must
 * vote APCS bit 12 ON and program the 64 MHz engine clock (300 MHz GPLL0_EVEN * 16 / 75) for 4 Mbaud. */
#define SP11_SAM_GCC_S2_PAGE        UINT64_C(0x00142000)
#define SP11_SAM_GCC_S2_CBCR_OFF    0x274u      /* GCC + 0x42274, bit 31 = CLK_OFF */
#define SP11_SAM_GCC_S2_DIV_OFF     0x284u      /* GCC + 0x42284, RO divider (0 = /1) */
#define SP11_SAM_GCC_S2_RCG_CMD     0x288u      /* GCC + 0x42288, bit 0 = UPDATE */
#define SP11_SAM_GCC_S2_RCG_CFG     0x28Cu      /* GCC + 0x4228C */
#define SP11_SAM_GCC_S2_RCG_M       0x290u      /* GCC + 0x42290 */
#define SP11_SAM_GCC_S2_RCG_N       0x294u      /* GCC + 0x42294 */
#define SP11_SAM_GCC_S2_RCG_D       0x298u      /* GCC + 0x42298 */
#define SP11_SAM_GCC_S2_DFS_CMD     0x29Cu      /* GCC + 0x4229C, bit 0 = DFS_EN */
#define SP11_SAM_GCC_VOTE_PAGE      UINT64_C(0x00152000)
#define SP11_SAM_GCC_VOTE_OFF       0x020u      /* GCC + 0x52020 APCS_CLK_BRANCH_ENA_VOTE */
#define SP11_SAM_GCC_GPLL0_VOTE_OFF 0x030u      /* GCC + 0x52030 APCS_GPLL_ENA_VOTE (bit 0 = GPLL0) */
#define SP11_SAM_GCC_S2_VOTE_BIT    (1u << 12)
#define SP11_SAM_GCC_CBCR_CLK_OFF   (1u << 31)
#define SP11_SAM_RCG_CFG_MASK       UINT32_C(0x0010371F)
#define SP11_SAM_RCG_CFG_64MHZ      UINT32_C(0x00002601) /* GPLL0_EVEN(6)<<8 | DUAL_EDGE(2)<<12 | HID(1) */
#define SP11_SAM_RCG_M_64MHZ        UINT32_C(0x0010)
#define SP11_SAM_RCG_N_64MHZ        UINT32_C(0xFFC4)     /* ~(75 - 16) & 0xFFFF */
#define SP11_SAM_RCG_D_64MHZ        UINT32_C(0xFFB4)     /* ~75 & 0xFFFF */

/* =========================================================================
 * 6. GPU: Adreno X1-85 (chip_id 0x43050c01, gen70500) (Stage 3)
 * ========================================================================= */

#define SP11_GPU_CHIP_ID            UINT32_C(0x43050C01)
#define SP11_GPU_GMU_CHIP_ID        UINT32_C(0x07050001)
#define SP11_GPU_BASE               UINT64_C(0x03D00000)
#define SP11_GPU_SIZE               UINT64_C(0x00040000)
#define SP11_GPU_RSCC_BASE          UINT64_C(0x03D50000)
#define SP11_GPU_RSCC_SIZE          UINT64_C(0x00010000)
#define SP11_GPU_GMU_BASE           UINT64_C(0x03D6A000)
#define SP11_GPU_GMU_SIZE           UINT64_C(0x00034000)
#define SP11_GPU_CX_MISC_BASE       UINT64_C(0x03D9E000)
#define SP11_GPU_CX_MISC_SIZE       UINT64_C(0x00001000)
#define SP11_GPU_SMMU_BASE          UINT64_C(0x03DA0000)
#define SP11_GPU_SMMU_SIZE          UINT64_C(0x00040000)
#define SP11_GPU_SPI                300u
#define SP11_GPU_INTID              SP11_GIC_SPI_TO_INTID(SP11_GPU_SPI)
#define SP11_GPU_SAFE_OPP_INDEX     4u
#define SP11_GPU_SAFE_OPP_MHZ       687u
/* Hardware safety rule (AGENTS.md): single CP_MEMCPY > 1 MiB previously hung the GPU. */
#define SP11_GPU_MAX_CP_MEMCPY      (UINT32_C(1) << 20)
/* Verified A7xx / X1-85 rendering requirements (Snapintosh-X1E & SP11 bring-up). */
#define SP11_GPU_NUM_SAMPLER_PREFETCH 0u
#define SP11_GPU_BUFFERS_IN_SYSMEM    3u

/* =========================================================================
 * 7. Wireless: WCN7850 Wi-Fi 7 (PCIe4) & Bluetooth 5.4 (UART14) (Stage 3)
 * ========================================================================= */

#define SP11_GCC_BASE               UINT64_C(0x00100000)
#define SP11_TLMM_BASE              UINT64_C(0x0F100000)

/* Wi-Fi 7 (WCN7850 17cb:1107 on PCIe4) */
#define SP11_WIFI_PCI_SEG           4u
#define SP11_WIFI_ECAM_BASE         UINT64_C(0x7C000000)
#define SP11_WIFI_ECAM_SIZE         UINT64_C(0x00200000)
#define SP11_WIFI_BAR0_BASE         UINT64_C(0x7C400000)
#define SP11_WIFI_VID               0x17CBu
#define SP11_WIFI_DID               0x1107u
#define SP11_GCC_PCIE4_GDSC         UINT64_C(0x0016B004)
#define SP11_GCC_PCIE4_PHY_GDSC     UINT64_C(0x0016C000)
#define SP11_PCIE4_PARF_LTSSM       UINT64_C(0x01C081B0)

/* Bluetooth 5.4 (WCN7850 SoC ID 0x40170200 v2.0 on GENI UART14 / QUP1 SE6) */
#define SP11_BT_SOC_ID              UINT32_C(0x40170200)
#define SP11_BT_BOARD_ID            UINT32_C(0x00000000)
#define SP11_BT_UART14_BASE         UINT64_C(0x00A98000)
#define SP11_BT_UART14_SIZE         UINT64_C(0x00004000)
#define SP11_BT_UART14_SPI          806u
#define SP11_BT_UART14_INTID        SP11_GIC_SPI_TO_INTID(SP11_BT_UART14_SPI)
#define SP11_BT_GCC_VOTE_OFF        UINT32_C(0x00052008)
#define SP11_BT_GCC_VOTE_MASK       UINT32_C(0x103C0000)
#define SP11_BT_GCC_VOTE_BIT        28u
#define SP11_BT_GCC_CMD_RCGR_OFF    UINT32_C(0x00018770)
#define SP11_BT_GCC_HALT_OFF        UINT32_C(0x00018764)
#define SP11_BT_GPIO_CTS            56u
#define SP11_BT_GPIO_RTS            57u
#define SP11_BT_GPIO_TX             58u
#define SP11_BT_GPIO_RX             59u
#define SP11_BT_GPIO_FUNC_QUP1_SE6  1u
#define SP11_GPIO_BT_EN             116u
#define SP11_GPIO_WLAN_EN           117u
#define SP11_GPIO_WCN_SW_EN         214u
#define SP11_GPIO_PCIE4_PERST_N     146u
#define SP11_GPIO_PCIE4_CLKREQ_N    147u
#define SP11_GPIO_PCIE4_WAKE_N      148u

#define SP11_BT_BOOT_BAUD           UINT32_C(115200)
#define SP11_BT_HCI_OP_SET_BAUD     0xFC48u
#define SP11_BT_BAUD_CODE_3M2       0x11u
#define SP11_BT_FAST_BAUD_3M2       UINT32_C(3200000)
#define SP11_BT_SRC_CLK_3M2_HZ      UINT32_C(51200000)
/* Fallback rate using mainline Linux gcc-x1e80100 48 MHz table entry (exact 3.0 Mbaud @ 16x). */
#define SP11_BT_FAST_BAUD_3M0       UINT32_C(3000000)
#define SP11_BT_SRC_CLK_3M0_HZ      UINT32_C(48000000)
#define SP11_BT_UART_OVERSAMPLE     16u

/* =========================================================================
 * 8. Read-only Thermal Guard Windows: Hamoa TSENS0..3 (Safety)
 * ========================================================================= */

#define SP11_TSENS_INSTANCES        4u
#define SP11_TSENS_SROT_BASE        UINT64_C(0x0C222000)
#define SP11_TSENS_TM_BASE          UINT64_C(0x0C271000)
#define SP11_TSENS_STRIDE           UINT64_C(0x00001000)
#define SP11_TSENS_TOTAL_SPAN       (SP11_TSENS_STRIDE * SP11_TSENS_INSTANCES)

/* =========================================================================
 * Compile-time architectural assertions
 * ========================================================================= */

_Static_assert(SP11_CPU_TOTAL_CORES == 12u, "Hamoa X1E80100 has 12 Oryon v1 cores");
_Static_assert(SP11_GICR_SIZE == UINT64_C(0x300000), "12 redistributors * 0x40000 stride");
_Static_assert(SP11_ARMCPU_SPI_IPI_LAST <= 1019u, "SPI IPIs must stay within valid GIC SPI INTIDs");
_Static_assert(SP11_CNTFRQ_HZ * 5u == SP11_APPLE_TIMEBASE_HZ * 4u, "exact 5/4 timebase ratio");
_Static_assert(SP11_DRAM_HIGH_BASE + SP11_UNIXNU_STAGE1_MEM_MAX <= SP11_DRAM_HIGH_END,
               "Stage 1 6 GiB window must fit inside SP11 verified high bank");
_Static_assert(SP11_DISP_60HZ_VTOTAL == 2u * SP11_DISP_120HZ_VTOTAL,
               "60 Hz Vtotal is exactly 2x 120 Hz Vtotal at constant pixel clock");
_Static_assert(SP11_DISP_120HZ_VSTART + SP11_DISP_HEIGHT <= SP11_DISP_120HZ_VTOTAL,
               "120 Hz active window must fit inside 1952-line Vtotal");
_Static_assert(SP11_GPU_GMU_BASE + SP11_GPU_GMU_SIZE == SP11_GPU_CX_MISC_BASE,
               "GMU and CX_MISC sub-windows partition the 0x35000 GMU range cleanly");
_Static_assert((SP11_BT_GCC_VOTE_MASK & (1u << SP11_BT_GCC_VOTE_BIT)) != 0u,
               "QUP1 SE6 clock vote mask must include bit 28");
_Static_assert(SP11_NVME_MACOS_GPT_ENTRY > SP11_NVME_PROTECTED_MAX_GPT,
               "macOS GPT entry must stay above protected Windows/EFI partitions 1..4");
_Static_assert(SP11_GPU_MAX_CP_MEMCPY == 1048576u, "CP_MEMCPY ceiling is 1 MiB");

/* =========================================================================
 * Inline hardware contract helpers (used by host verifier & future drivers)
 * ========================================================================= */

static inline uint64_t sp11_cpu_mpidr(uint32_t logical_cpu)
{
    uint32_t cluster = logical_cpu / SP11_CPU_CORES_PER_CLUSTER;
    uint32_t core = logical_cpu % SP11_CPU_CORES_PER_CLUSTER;
    return ((uint64_t)cluster << SP11_MPIDR_CLUSTER_SHIFT) |
           ((uint64_t)core << SP11_MPIDR_CORE_SHIFT);
}

static inline int sp11_mpidr_to_logical(uint64_t mpidr)
{
    uint64_t aff = mpidr & SP11_MPIDR_AFFINITY_MASK;
    uint32_t aff0 = (uint32_t)(aff & 0xFFu);
    uint32_t core = (uint32_t)((aff >> SP11_MPIDR_CORE_SHIFT) & 0xFFu);
    uint32_t cluster = (uint32_t)((aff >> SP11_MPIDR_CLUSTER_SHIFT) & 0xFFu);
    if (aff0 != 0u || (aff >> 24) != 0u ||
        cluster >= SP11_CPU_CLUSTERS || core >= SP11_CPU_CORES_PER_CLUSTER) {
        return -1;
    }
    return (int)(cluster * SP11_CPU_CORES_PER_CLUSTER + core);
}

static inline uint64_t sp11_gicr_addr(uint32_t logical_cpu)
{
    if (logical_cpu >= SP11_CPU_TOTAL_CORES)
        return 0u;
    return SP11_GICR_BASE + (uint64_t)logical_cpu * SP11_GICR_STRIDE;
}

/*
 * Check whether a GENI UART (source_hz, oversampling, target_baud) yields an
 * integer clock divider within QcaBluetooth's 1% tolerance (10,000 ppm).
 * Returns true iff valid and sets *out_div when non-NULL.
 */
static inline bool sp11_geni_baud_within_1pct(uint32_t source_hz, uint32_t oversampling,
                                              uint32_t target_baud, uint32_t *out_div)
{
    if (source_hz == 0u || target_baud == 0u ||
        (oversampling != 16u && oversampling != 32u)) {
        return false;
    }
    uint64_t denom = (uint64_t)target_baud * (uint64_t)oversampling;
    uint64_t div = ((uint64_t)source_hz + (denom / 2u)) / denom;
    if (div == 0u || div > 0xFFFu)
        return false;
    uint64_t actual = (uint64_t)source_hz / (div * (uint64_t)oversampling);
    uint64_t diff = actual > target_baud ? (actual - target_baud) : (target_baud - actual);
    /* diff / target_baud <= 1 / 100 */
    if (diff * 100u > target_baud)
        return false;
    if (out_div != NULL)
        *out_div = (uint32_t)div;
    return true;
}

/* Returns refresh rate in milli-Hertz for a given Vtotal at constant Htotal and PCLK. */
static inline uint32_t sp11_disp_refresh_mhz(uint32_t vtotal)
{
    if (vtotal == 0u)
        return 0u;
    /* With DATABUS_WIDEN=1, line period is SP11_DISP_LINE_CLOCKS dual-pixel clocks. */
    uint64_t frame_clocks = (uint64_t)SP11_DISP_LINE_CLOCKS * (uint64_t)vtotal;
    /* PCLK is pixel clock (2 pixels / DPU clock); DPU clock = PCLK / 2. */
    uint64_t dpu_clk_hz = SP11_DISP_PCLK_HZ / (SP11_DISP_DATABUS_WIDEN ? 2u : 1u);
    return (uint32_t)((dpu_clk_hz * UINT64_C(1000)) / frame_clocks);
}

/* Refuse any write targeting protected Windows/EFI GPT partitions (1..4). */
static inline bool sp11_nvme_gpt_write_allowed(uint32_t gpt_entry_1based)
{
    return gpt_entry_1based >= SP11_NVME_MACOS_GPT_ENTRY;
}

#endif /* SNAP_UNIXNU_SP11_HW_MAP_H */
