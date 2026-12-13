/* SPDX-License-Identifier: MIT */
/*
 * Native C11 ASan+UBSan host test suite for SP11 UniXNU Stage 2 drivers:
 *   - unixnu/sp11/drivers/nvme/sp11_nvme_core.c (PCIe6a ECAM, NVMe 1.4, GPT CRC32 fence)
 *   - unixnu/sp11/drivers/sam-hid/sam-frame.c & sam-hid-parse.c (SSH, KBD, PTP, Battery)
 *
 * Build & run:
 *   cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
 *      -Iunixnu/sp11/include -Iunixnu/sp11/drivers/nvme -Iunixnu/sp11/drivers/sam-hid \
 *      tools/test-sp11-unixnu-stage2.c \
 *      unixnu/sp11/drivers/nvme/sp11_nvme_core.c \
 *      unixnu/sp11/drivers/sam-hid/sam-frame.c \
 *      unixnu/sp11/drivers/sam-hid/sam-hid-parse.c \
 *      -o /tmp/test-sp11-unixnu-stage2 && /tmp/test-sp11-unixnu-stage2
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sam-frame.h"
#include "sam-hid-parse.h"
#include "sam-mt2.h"
#include "sp11_hw_map.h"
#include "sp11_nvme_core.h"

/* =========================================================================
 * Mock PCIe6a ECAM + NVMe 1.4 Controller backed by an in-RAM disk
 * ========================================================================= */

#define MOCK_LBA_BYTES   512u
#define MOCK_TOTAL_LBAS  32768u
#define MOCK_DISK_BYTES  (MOCK_TOTAL_LBAS * MOCK_LBA_BYTES)
#define MOCK_DMA_PHYS    UINT64_C(0x900000000)

struct mock_nvme {
    uint8_t *disk;
    uint8_t *dma_virt;
    uint64_t dma_phys;

    /* PCIe config words */
    uint16_t rp_vid, rp_did, ep_vid, ep_did;
    uint32_t rp_class, ep_class;
    uint64_t bar0_phys;
    uint32_t rp_cmd, ep_cmd;
    uint32_t rp_pmcsr, ep_pmcsr;
    bool     has_pm_cap;

    /* NVMe BAR0 state */
    uint64_t cap;
    uint32_t cc, csts, aqa;
    uint64_t asq, acq;
    uint64_t iosq, iocq;
    uint16_t adm_cq_tail, io_cq_tail;
    uint8_t  adm_cq_phase, io_cq_phase;
    uint16_t adm_sq_head, io_sq_head;
    uint64_t now_us_val;

    /* Fault injection knobs */
    bool     inject_cfs;
    bool     inject_timeout;
    bool     inject_bad_cid;
    uint16_t inject_io_status;
    uint32_t flush_count;
};

static void wr32_le(uint8_t *p, size_t off, uint32_t v)
{
    p[off] = (uint8_t)(v & 0xFFu);
    p[off + 1u] = (uint8_t)((v >> 8) & 0xFFu);
    p[off + 2u] = (uint8_t)((v >> 16) & 0xFFu);
    p[off + 3u] = (uint8_t)((v >> 24) & 0xFFu);
}

static void wr64_le(uint8_t *p, size_t off, uint64_t v)
{
    wr32_le(p, off, (uint32_t)(v & 0xFFFFFFFFu));
    wr32_le(p, off + 4u, (uint32_t)(v >> 32));
}

static uint32_t rd32_le(const uint8_t *p, size_t off)
{
    return (uint32_t)p[off] | ((uint32_t)p[off + 1u] << 8) |
           ((uint32_t)p[off + 2u] << 16) | ((uint32_t)p[off + 3u] << 24);
}

static uint64_t rd64_le(const uint8_t *p, size_t off)
{
    return (uint64_t)rd32_le(p, off) | ((uint64_t)rd32_le(p, off + 4u) << 32);
}

static uint8_t *mock_pa_to_va(struct mock_nvme *m, uint64_t pa)
{
    assert(pa >= m->dma_phys && pa < m->dma_phys + SP11_NVME_ARENA_BYTES);
    return m->dma_virt + (pa - m->dma_phys);
}

static void mock_post_cqe(struct mock_nvme *m, bool is_admin, uint16_t cid, uint16_t status)
{
    if (m->inject_timeout)
        return;
    if (m->inject_bad_cid)
        cid ^= 0x1234u;
    uint64_t cq_pa = is_admin ? m->acq : m->iocq;
    uint16_t depth = is_admin ? SP11_NVME_ADMIN_DEPTH : SP11_NVME_IO_DEPTH;
    uint16_t *tail = is_admin ? &m->adm_cq_tail : &m->io_cq_tail;
    uint8_t  *phase = is_admin ? &m->adm_cq_phase : &m->io_cq_phase;
    uint16_t sqhd = is_admin ? m->adm_sq_head : m->io_sq_head;
    uint16_t sqid = is_admin ? 0u : 1u;

    uint8_t *cqe = mock_pa_to_va(m, cq_pa + (uint64_t)(*tail) * 16u);
    wr32_le(cqe, 0u, 0u);
    wr32_le(cqe, 4u, 0u);
    wr32_le(cqe, 8u, ((uint32_t)sqid << 16) | sqhd);
    wr32_le(cqe, 12u, ((uint32_t)status << 17) | ((uint32_t)(*phase) << 16) | cid);

    *tail = (uint16_t)((*tail + 1u) % depth);
    if (*tail == 0u)
        *phase ^= 1u;
}

static void mock_exec_admin(struct mock_nvme *m, uint16_t new_tail)
{
    while (m->adm_sq_head != new_tail) {
        const uint8_t *sqe = mock_pa_to_va(m, m->asq + (uint64_t)m->adm_sq_head * 64u);
        uint32_t cdw0 = rd32_le(sqe, 0u);
        uint8_t op = (uint8_t)(cdw0 & 0xFFu);
        uint16_t cid = (uint16_t)(cdw0 >> 16);
        uint64_t prp1 = rd64_le(sqe, 24u);
        uint32_t cdw10 = rd32_le(sqe, 40u);
        m->adm_sq_head = (uint16_t)((m->adm_sq_head + 1u) % SP11_NVME_ADMIN_DEPTH);

        if (op == SP11_NVME_ADM_IDENTIFY) {
            uint8_t *dst = mock_pa_to_va(m, prp1);
            memset(dst, 0, SP11_NVME_PAGE_SIZE);
            if ((cdw10 & 0xFFu) == 1u) {
                memcpy(dst + 4u, "SP11MOCK0001        ", 20u);
                memcpy(dst + 24u, "SAMSUNG MZVL81T0HELB-00BMV              ", 40u);
                dst[77u] = 5u; /* MDTS = 2^5 * 4 KiB = 128 KiB */
            } else {
                wr64_le(dst, 0u, MOCK_TOTAL_LBAS);
                dst[26u] = 0u; /* FLBAS = 0 */
                wr32_le(dst, 128u, 9u << 16); /* LBADS = 9 -> 512 B */
            }
            mock_post_cqe(m, true, cid, 0u);
        } else if (op == SP11_NVME_ADM_CREATE_IOCQ) {
            m->iocq = prp1;
            m->io_cq_tail = 0u;
            m->io_cq_phase = 1u;
            mock_post_cqe(m, true, cid, 0u);
        } else if (op == SP11_NVME_ADM_CREATE_IOSQ) {
            m->iosq = prp1;
            m->io_sq_head = 0u;
            mock_post_cqe(m, true, cid, 0u);
        } else {
            mock_post_cqe(m, true, cid, 1u);
        }
    }
}

static void mock_xfer_prp(struct mock_nvme *m, bool is_write, uint64_t lba, uint32_t count,
                          uint64_t prp1, uint64_t prp2)
{
    size_t total = (size_t)count * MOCK_LBA_BYTES;
    size_t pages = (total + SP11_NVME_PAGE_SIZE - 1u) / SP11_NVME_PAGE_SIZE;
    size_t done = 0u;
    const uint8_t *prp_list = (pages > 2u) ? mock_pa_to_va(m, prp2) : NULL;

    for (size_t p = 0u; p < pages; p++) {
        uint64_t page_pa = (p == 0u) ? prp1 : (pages == 2u ? prp2 : rd64_le(prp_list, (p - 1u) * 8u));
        size_t chunk = total - done;
        if (chunk > SP11_NVME_PAGE_SIZE)
            chunk = SP11_NVME_PAGE_SIZE;
        uint8_t *host_va = mock_pa_to_va(m, page_pa);
        uint8_t *disk_ptr = m->disk + lba * MOCK_LBA_BYTES + done;
        if (is_write)
            memcpy(disk_ptr, host_va, chunk);
        else
            memcpy(host_va, disk_ptr, chunk);
        done += chunk;
    }
}

static void mock_exec_io(struct mock_nvme *m, uint16_t new_tail)
{
    while (m->io_sq_head != new_tail) {
        const uint8_t *sqe = mock_pa_to_va(m, m->iosq + (uint64_t)m->io_sq_head * 64u);
        uint32_t cdw0 = rd32_le(sqe, 0u);
        uint8_t op = (uint8_t)(cdw0 & 0xFFu);
        uint16_t cid = (uint16_t)(cdw0 >> 16);
        uint64_t prp1 = rd64_le(sqe, 24u);
        uint64_t prp2 = rd64_le(sqe, 32u);
        uint64_t lba  = rd64_le(sqe, 40u);
        uint32_t count = (rd32_le(sqe, 48u) & 0xFFFFu) + 1u;
        m->io_sq_head = (uint16_t)((m->io_sq_head + 1u) % SP11_NVME_IO_DEPTH);

        if (m->inject_io_status) {
            mock_post_cqe(m, false, cid, m->inject_io_status);
            continue;
        }
        if (op == SP11_NVME_NVM_READ) {
            mock_xfer_prp(m, false, lba, count, prp1, prp2);
            mock_post_cqe(m, false, cid, 0u);
        } else if (op == SP11_NVME_NVM_WRITE) {
            mock_xfer_prp(m, true, lba, count, prp1, prp2);
            mock_post_cqe(m, false, cid, 0u);
        } else if (op == SP11_NVME_NVM_FLUSH) {
            m->flush_count++;
            mock_post_cqe(m, false, cid, 0u);
        } else {
            mock_post_cqe(m, false, cid, 1u);
        }
    }
}

static uint32_t mock_ecam_rd32(void *ctx, uint32_t off)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    uint32_t bus = (off >> 20) & 0xFFu;
    uint32_t reg = off & 0xFFCu;
    uint32_t cap_flag = m->has_pm_cap ? (1u << 20) : 0u;
    if (bus == 0u) {
        if (reg == 0x00u) return ((uint32_t)m->rp_did << 16) | m->rp_vid;
        if (reg == 0x04u) return (m->rp_cmd & 0xFFFFu) | cap_flag;
        if (reg == 0x08u) return m->rp_class << 8;
        if (m->has_pm_cap && reg == 0x34u) return 0x40u;
        if (m->has_pm_cap && reg == 0x40u) return 0x0001u; /* PM cap ID 0x01, next 0 */
        if (m->has_pm_cap && reg == 0x44u) return m->rp_pmcsr;
    } else if (bus == 1u) {
        if (reg == 0x00u) return ((uint32_t)m->ep_did << 16) | m->ep_vid;
        if (reg == 0x04u) return (m->ep_cmd & 0xFFFFu) | cap_flag;
        if (reg == 0x08u) return m->ep_class << 8;
        if (reg == 0x10u) return (uint32_t)(m->bar0_phys & 0xFFFFFFFFu) | 0x4u;
        if (reg == 0x14u) return (uint32_t)(m->bar0_phys >> 32);
        if (m->has_pm_cap && reg == 0x34u) return 0x40u;
        if (m->has_pm_cap && reg == 0x40u) return 0x0001u;
        if (m->has_pm_cap && reg == 0x44u) return m->ep_pmcsr;
    }
    return 0xFFFFFFFFu;
}

static void mock_ecam_wr32(void *ctx, uint32_t off, uint32_t val)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    uint32_t bus = (off >> 20) & 0xFFu;
    uint32_t reg = off & 0xFFCu;
    if (bus == 0u) {
        if (reg == 0x04u) m->rp_cmd = val & 0xFFFFu;
        if (m->has_pm_cap && reg == 0x44u) m->rp_pmcsr = val & 0xFFFFu;
    } else if (bus == 1u) {
        if (reg == 0x04u) m->ep_cmd = val & 0xFFFFu;
        if (m->has_pm_cap && reg == 0x44u) m->ep_pmcsr = val & 0xFFFFu;
    }
}

static uint32_t mock_bar_rd32(void *ctx, uint32_t off)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    if (off == SP11_NVME_REG_CAP) return (uint32_t)(m->cap & 0xFFFFFFFFu);
    if (off == SP11_NVME_REG_CAP + 4u) return (uint32_t)(m->cap >> 32);
    if (off == SP11_NVME_REG_CC) return m->cc;
    if (off == SP11_NVME_REG_CSTS) return m->inject_cfs ? SP11_NVME_CSTS_CFS : m->csts;
    if (off == SP11_NVME_REG_AQA) return m->aqa;
    return 0u;
}

static void mock_bar_wr32(void *ctx, uint32_t off, uint32_t val)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    if (off == SP11_NVME_REG_CC) {
        m->cc = val;
        if (val & SP11_NVME_CC_EN) {
            m->csts = SP11_NVME_CSTS_RDY;
            m->adm_sq_head = 0u;
            m->adm_cq_tail = 0u;
            m->adm_cq_phase = 1u;
        } else {
            m->csts = 0u;
        }
    } else if (off == SP11_NVME_REG_AQA) {
        m->aqa = val;
    } else if (off == SP11_NVME_REG_ASQ) {
        m->asq = (m->asq & UINT64_C(0xFFFFFFFF00000000)) | val;
    } else if (off == SP11_NVME_REG_ASQ + 4u) {
        m->asq = (m->asq & UINT64_C(0x00000000FFFFFFFF)) | ((uint64_t)val << 32);
    } else if (off == SP11_NVME_REG_ACQ) {
        m->acq = (m->acq & UINT64_C(0xFFFFFFFF00000000)) | val;
    } else if (off == SP11_NVME_REG_ACQ + 4u) {
        m->acq = (m->acq & UINT64_C(0x00000000FFFFFFFF)) | ((uint64_t)val << 32);
    } else if (off == SP11_NVME_REG_DBS) {
        mock_exec_admin(m, (uint16_t)val);
    } else if (off == SP11_NVME_REG_DBS + 8u) {
        mock_exec_io(m, (uint16_t)val);
    }
}

static uint64_t mock_now_us(void *ctx)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    m->now_us_val += 1000u;
    return m->now_us_val;
}

static void mock_delay_us(void *ctx, uint32_t us)
{
    struct mock_nvme *m = (struct mock_nvme *)ctx;
    m->now_us_val += us;
}

static void build_sp11_gpt(uint8_t *disk, bool overlap_entry5_with_4, bool corrupt_hdr_crc, bool corrupt_arr_crc)
{
    static const uint8_t kEfiGuid[16]  = {0x28, 0x73, 0x2A, 0xC1, 0x1F, 0xF8, 0xD2, 0x11, 0xBA, 0x4B, 0, 0xA0, 0xC9, 0x3E, 0xC9, 0x3B};
    static const uint8_t kWinGuid[16]  = {0xA2, 0xA0, 0xD0, 0xEB, 0xE5, 0xB9, 0x33, 0x44, 0x87, 0xC0, 0x68, 0xB6, 0xB7, 0x26, 0x99, 0xC7};
    static const uint8_t kApfsGuid[16] = {0xEF, 0x57, 0x34, 0x7C, 0x00, 0x00, 0xAA, 0x11, 0xAA, 0x11, 0x00, 0x30, 0x65, 0x43, 0xEC, 0xAC};

    memset(disk, 0, 64u * MOCK_LBA_BYTES);
    uint8_t *arr = disk + 2u * MOCK_LBA_BYTES; /* 128 entries * 128 B = 16 KiB = LBAs 2..33 */

    struct { uint32_t idx; const uint8_t *guid; uint64_t first; uint64_t last; } parts[] = {
        {0u, kEfiGuid,  2048u,  4095u}, /* Entry #1: EFI */
        {1u, kWinGuid,  4096u,  6143u}, /* Entry #2: MSR */
        {2u, kWinGuid,  6144u, 12287u}, /* Entry #3: Windows */
        {3u, kWinGuid, 12288u, 14335u}, /* Entry #4: Recovery */
        {4u, kApfsGuid, overlap_entry5_with_4 ? 14000u : 16384u, 30000u}, /* Entry #5: macOS APFS */
        {5u, kWinGuid, 30100u, 31000u}, /* Entry #6: non-APFS extra partition */
    };
    for (size_t i = 0u; i < sizeof(parts) / sizeof(parts[0]); i++) {
        uint8_t *e = arr + (size_t)parts[i].idx * 128u;
        memcpy(e, parts[i].guid, 16u);
        e[16u] = (uint8_t)(i + 1u);
        wr64_le(e, 32u, parts[i].first);
        wr64_le(e, 40u, parts[i].last);
    }

    uint32_t arr_crc = sp11_nvme_crc32(arr, 128u * 128u);
    if (corrupt_arr_crc)
        arr_crc ^= 1u;

    uint8_t *hdr = disk + 1u * MOCK_LBA_BYTES;
    memcpy(hdr, "EFI PART", 8u);
    wr32_le(hdr, 8u, 0x00010000u);
    wr32_le(hdr, 12u, 92u);
    wr64_le(hdr, 24u, 1u);
    wr64_le(hdr, 32u, MOCK_TOTAL_LBAS - 1u);
    wr64_le(hdr, 40u, 34u);
    wr64_le(hdr, 48u, MOCK_TOTAL_LBAS - 34u);
    wr64_le(hdr, 72u, 2u);
    wr32_le(hdr, 80u, 128u);
    wr32_le(hdr, 84u, 128u);
    wr32_le(hdr, 88u, arr_crc);

    uint32_t hdr_crc = sp11_nvme_crc32(hdr, 92u);
    if (corrupt_hdr_crc)
        hdr_crc ^= 0x80000000u;
    wr32_le(hdr, 16u, hdr_crc);
}

static void test_nvme_and_gpt_fence(void)
{
    static uint8_t disk[MOCK_DISK_BYTES];
    static uint8_t dma_arena[SP11_NVME_ARENA_BYTES];

    struct mock_nvme m;
    memset(&m, 0, sizeof(m));
    m.disk = disk;
    m.dma_virt = dma_arena;
    m.dma_phys = MOCK_DMA_PHYS;
    m.rp_vid = SP11_NVME_RP_VID;
    m.rp_did = SP11_NVME_RP_DID;
    m.rp_class = 0x060400u;
    m.ep_vid = SP11_NVME_EP_VID;
    m.ep_did = SP11_NVME_EP_DID;
    m.ep_class = 0x010802u;
    m.bar0_phys = UINT64_C(0x70200000);
    m.cap = UINT64_C(0x00000000010003FF); /* MQES=1023, TO=1 (500ms), DSTRD=0, MPSMIN=0 */

    struct sp11_nvme_ops ops = {
        .ctx = &m,
        .ecam_rd32 = mock_ecam_rd32,
        .ecam_wr32 = mock_ecam_wr32,
        .bar_rd32 = mock_bar_rd32,
        .bar_wr32 = mock_bar_wr32,
        .dma_clean = NULL,
        .dma_inval = NULL,
        .now_us = mock_now_us,
        .delay_us = mock_delay_us,
    };

    /* 1. ECAM positive + negative probes (including UEFI ExitBootServices D3hot & RP MSE/BME=0 wake) */
    struct sp11_nvme_pci_info pci;
    m.has_pm_cap = true;
    m.rp_cmd = 0u;
    m.ep_cmd = 0u;
    m.rp_pmcsr = 3u; /* D3hot */
    m.ep_pmcsr = 3u; /* D3hot */
    assert(sp11_nvme_probe_ecam(&ops, true, &pci) == SP11_NVME_OK);
    assert(pci.bar0_phys == m.bar0_phys);
    assert((m.rp_cmd & 0x6u) == 0x6u);
    assert((m.ep_cmd & 0x406u) == 0x406u);
    assert((m.rp_pmcsr & 0x3u) == 0u);
    assert((m.ep_pmcsr & 0x3u) == 0u);

    /* Simulate UEFI NvmExpressDxe ExitBootServices() leaving CC.SHN=01b + CSTS.SHST=10b */
    m.cc = SP11_NVME_CC_EN | (1u << 14);
    m.csts = SP11_NVME_CSTS_RDY | (2u << 2);
    assert((m.ep_cmd & 0x406u) == 0x406u); /* MEM_EN | BME | INTX_DIS */

    m.ep_vid = 0x1234u;
    assert(sp11_nvme_probe_ecam(&ops, true, &pci) == SP11_NVME_ERR_ECAM);
    assert(sp11_nvme_probe_ecam(&ops, false, &pci) == SP11_NVME_OK);
    m.ep_vid = SP11_NVME_EP_VID;

    m.bar0_phys = UINT64_C(0x70200100); /* unaligned BAR0 must fail */
    assert(sp11_nvme_probe_ecam(&ops, true, &pci) == SP11_NVME_ERR_BAR);
    m.bar0_phys = UINT64_C(0x70200000);

    /* 2. Init + Identify + multi-page PRP + GPT fence positive/negative tests */
    build_sp11_gpt(disk, false, false, false);
    struct sp11_nvme_ctrl ctrl;
    assert(sp11_nvme_init(&ctrl, &ops, dma_arena, MOCK_DMA_PHYS, sizeof(dma_arena), &pci) == SP11_NVME_OK);
    assert(ctrl.lba_bytes == 512u);
    assert(ctrl.total_lbas == MOCK_TOTAL_LBAS);
    assert(strstr(ctrl.model, "SAMSUNG") != NULL);

    /* Parse valid GPT */
    assert(sp11_nvme_parse_gpt(&ctrl) == SP11_NVME_OK);
    assert(ctrl.gpt_part_count == 6u);
    assert(ctrl.gpt_parts[4].entry_1based == 5u && ctrl.gpt_parts[4].is_apfs);

    /* Writes must fail closed while read-only */
    uint8_t wbuf[12288], rbuf[12288];
    memset(wbuf, 0xA5, sizeof(wbuf));
    assert(sp11_nvme_write(&ctrl, 16384u, 1u, wbuf) == SP11_NVME_ERR_READONLY);

    /* Protected Entries 1..4 and non-APFS Entry #6 must be refused by write fence */
    for (uint32_t e = 1u; e <= 4u; e++)
        assert(sp11_nvme_arm_write_fence(&ctrl, e, false, true) == SP11_NVME_ERR_FENCE);
    assert(sp11_nvme_arm_write_fence(&ctrl, 6u, true, true) == SP11_NVME_ERR_FENCE);

    /* Arm fence to Entry #5 APFS with writes enabled */
    assert(sp11_nvme_arm_write_fence(&ctrl, 5u, true, true) == SP11_NVME_OK);

    /* Any write outside Entry #5 (16384..30000) MUST fail with SP11_NVME_ERR_FENCE */
    assert(sp11_nvme_write(&ctrl, 0u, 1u, wbuf) == SP11_NVME_ERR_FENCE);     /* PMBR */
    assert(sp11_nvme_write(&ctrl, 1u, 1u, wbuf) == SP11_NVME_ERR_FENCE);     /* GPT hdr */
    assert(sp11_nvme_write(&ctrl, 2048u, 1u, wbuf) == SP11_NVME_ERR_FENCE);  /* EFI */
    assert(sp11_nvme_write(&ctrl, 6144u, 1u, wbuf) == SP11_NVME_ERR_FENCE);  /* Windows */
    assert(sp11_nvme_write(&ctrl, 16383u, 2u, wbuf) == SP11_NVME_ERR_FENCE); /* straddles lower bound */
    assert(sp11_nvme_write(&ctrl, 30000u, 2u, wbuf) == SP11_NVME_ERR_FENCE); /* straddles upper bound */

    /* Multi-page PRP list write (24 LBAs = 12 KiB = 3 pages -> exercises PRP2 list!) inside Entry #5 */
    for (size_t i = 0u; i < sizeof(wbuf); i++)
        wbuf[i] = (uint8_t)((i * 37u) ^ 0x5Au);
    assert(sp11_nvme_write(&ctrl, 16384u, 24u, wbuf) == SP11_NVME_OK);
    assert(sp11_nvme_flush(&ctrl) == SP11_NVME_OK);
    assert(m.flush_count == 1u);
    memset(rbuf, 0, sizeof(rbuf));
    assert(sp11_nvme_read(&ctrl, 16384u, 24u, rbuf) == SP11_NVME_OK);
    assert(memcmp(wbuf, rbuf, sizeof(wbuf)) == 0);

    /* Queue wraparound test (> 64 I/O completions) */
    for (uint32_t i = 0u; i < 80u; i++) {
        uint8_t sec[512];
        assert(sp11_nvme_read(&ctrl, 16384u + i, 1u, sec) == SP11_NVME_OK);
    }

    /* Negative GPT cases: overlapping Entry #5, corrupt header CRC, corrupt array CRC */
    build_sp11_gpt(disk, true, false, false);
    assert(sp11_nvme_parse_gpt(&ctrl) == SP11_NVME_OK);
    assert(sp11_nvme_arm_write_fence(&ctrl, 5u, true, true) == SP11_NVME_ERR_FENCE);

    build_sp11_gpt(disk, false, true, false);
    assert(sp11_nvme_parse_gpt(&ctrl) == SP11_NVME_ERR_GPT);

    build_sp11_gpt(disk, false, false, true);
    assert(sp11_nvme_parse_gpt(&ctrl) == SP11_NVME_ERR_GPT);

    /* Fault injection: bad CID must latch controller dead; CFS must fail init */
    m.inject_bad_cid = true;
    assert(sp11_nvme_read(&ctrl, 16384u, 1u, rbuf) == SP11_NVME_ERR_STATUS);
    assert(ctrl.dead);
    assert(sp11_nvme_read(&ctrl, 16384u, 1u, rbuf) == SP11_NVME_ERR_DEAD);
    m.inject_bad_cid = false;

    m.inject_cfs = true;
    assert(sp11_nvme_init(&ctrl, &ops, dma_arena, MOCK_DMA_PHYS, sizeof(dma_arena), &pci) == SP11_NVME_ERR_CTRL);
    m.inject_cfs = false;

    m.inject_timeout = true;
    assert(sp11_nvme_init(&ctrl, &ops, dma_arena, MOCK_DMA_PHYS, sizeof(dma_arena), &pci) == SP11_NVME_ERR_TIMEOUT);
    m.inject_timeout = false;
}

/* =========================================================================
 * Surface SAM SSH Framing + Type Cover KBD/PTP + Battery Decoders
 * ========================================================================= */

struct kbd_log { uint32_t count, last_usage, last_down; };
static void kbd_cb(void *ctx, uint32_t page, uint32_t usage, uint32_t down)
{
    struct kbd_log *l = (struct kbd_log *)ctx;
    assert(page == SAM_HID_PAGE_KEYBOARD);
    l->count++;
    l->last_usage = usage;
    l->last_down = down;
}

struct ptr_log { int32_t dx, dy, s1, s2; uint32_t btn, ptrs, scrolls; };
static void ptr_cb(void *ctx, int32_t dx, int32_t dy, uint32_t buttons)
{
    struct ptr_log *l = (struct ptr_log *)ctx;
    l->dx += dx; l->dy += dy; l->btn = buttons; l->ptrs++;
}
static void scroll_cb(void *ctx, int32_t a1, int32_t a2)
{
    struct ptr_log *l = (struct ptr_log *)ctx;
    l->s1 += a1; l->s2 += a2; l->scrolls++;
}

static void test_sam_hid_and_battery(void)
{
    /* 1. SSH frame build -> corrupt rejection -> clean stream parse */
    uint8_t wire[64];
    size_t wlen = 0u;
    struct sam_command cmd = {0x15u, 0x02u, 0x00u, 0x01u, 0x0101u, 0x00u};
    const uint8_t kbd_rep[4] = {0x01u, 0x02u, 0x04u, 0x00u}; /* LShift + 'A' */
    assert(sam_build_command(wire, sizeof(wire), SAM_FRAME_DATA_SEQ, 7u, &cmd, kbd_rep, sizeof(kbd_rep), &wlen) == SAM_OK);

    struct sam_parser p;
    uint8_t pbuf[256];
    assert(sam_parser_init(&p, pbuf, sizeof(pbuf), 128u) == SAM_OK);

    /* Inject garbage + flipped payload CRC before valid frame */
    uint8_t bad[64];
    memcpy(bad, wire, wlen);
    bad[wlen - 1u] ^= 0xFFu;
    const uint8_t junk[3] = {0xDE, 0xAD, 0xBE};
    assert(sam_parser_push(&p, junk, sizeof(junk)) == sizeof(junk));
    assert(sam_parser_push(&p, bad, wlen) == wlen);
    assert(sam_parser_push(&p, wire, wlen) == wlen);

    struct sam_frame fr;
    assert(sam_parser_next(&p, &fr) == SAM_OK);
    assert(fr.seq == 7u && p.stats.rej_bad_sync >= 1u && p.stats.rej_payload_crc >= 1u);

    struct sam_command out_cmd;
    const uint8_t *payload = NULL;
    size_t plen = 0u;
    assert(sam_command_decode(fr.payload, fr.payload_len, &out_cmd, &payload, &plen) == SAM_OK);
    assert(out_cmd.tc == 0x15u && out_cmd.iid == 1u && plen == sizeof(kbd_rep));

    /* 2. Keyboard press + release */
    struct sam_kbd_state kst;
    memset(&kst, 0, sizeof(kst));
    struct kbd_log klog = {0};
    assert(sam_kbd_decode(&kst, payload, plen, kbd_cb, &klog) == 2); /* LShift + 'A' */
    assert(klog.count == 2u && klog.last_usage == 0x04u && klog.last_down == 1u);
    sam_kbd_release_all(&kst, kbd_cb, &klog);
    assert(klog.count == 4u && klog.last_down == 0u);

    /* 3. Touchpad mouse-emulation + PTP 2-finger scroll */
    struct ptr_log plog = {0};
    const uint8_t mouse_rep[4] = {0x02u, 0x01u, (uint8_t)5, (uint8_t)(int8_t)-3};
    assert(sam_ptr_decode(mouse_rep, sizeof(mouse_rep), ptr_cb, &plog) == 1);
    assert(plog.dx == 5 && plog.dy == -3 && plog.btn == 1u);

    struct sam_ptp_state ptp;
    memset(&ptp, 0, sizeof(ptp));
    /* Two-finger PTP frames (Report ID 0x81, 19 bytes): finger0+finger1 move +40 in Y -> scroll */
    uint8_t ptp1[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x64u, 0x00u, 0x07u, 0xC8u, 0x00u, 0x64u, 0x00u, 0, 0, 2u, 0};
    uint8_t ptp2[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x8Cu, 0x00u, 0x07u, 0xC8u, 0x00u, 0x8Cu, 0x00u, 0, 0, 2u, 0};
    assert(sam_ptp_decode(&ptp, ptp1, sizeof(ptp1), ptr_cb, scroll_cb, &plog) == 1);
    assert(sam_ptp_decode(&ptp, ptp2, sizeof(ptp2), ptr_cb, scroll_cb, &plog) == 1);
    assert(plog.scrolls == 1u && plog.s1 == (40 * 65536) / 20);

    /* Non-continuation contact_count==0 must reset mode and release held buttons (commit 33dfcf9) */
    uint8_t ptp_click[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x64u, 0x00u, 0, 0, 0, 0, 0, 0x10, 0x00, 1u, 1u};
    uint8_t ptp_lift[19]  = {0x81u, 0x00u, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x20, 0x00, 0u, 0u};
    assert(sam_ptp_decode(&ptp, ptp_click, sizeof(ptp_click), ptr_cb, scroll_cb, &plog) == 1);
    assert(ptp.mode == 1u && plog.btn == 1u);
    assert(sam_ptp_decode(&ptp, ptp_lift, sizeof(ptp_lift), ptr_cb, scroll_cb, &plog) == 1);
    assert(ptp.mode == 0u && plog.btn == 0u);

    /* Phantom slot-1 (0,0) must not trigger 2-finger mode even if contact_count==2 */
    uint8_t ptp_phantom[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x64u, 0x00u, 0x07u, 0x00u, 0x00u, 0x00u, 0x00u, 0x30, 0x00, 2u, 0u};
    assert(sam_ptp_decode(&ptp, ptp_phantom, sizeof(ptp_phantom), ptr_cb, scroll_cb, &plog) == 1);
    assert(ptp.mode == 1u);

    /* Hybrid continuation packet (contact_count==0 with matching scan_time after contact_count>=3) keeps mode */
    uint8_t ptp_3f[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x64u, 0x00u, 0x07u, 0xC8u, 0x00u, 0x64u, 0x00u, 0x44, 0x01, 3u, 0u};
    uint8_t ptp_cont[19] = {0x81u, 0x0Bu, 0x30u, 0x01u, 0x64u, 0x00u, 0, 0, 0, 0, 0, 0x44, 0x01, 0u, 0u};
    assert(sam_ptp_decode(&ptp, ptp_3f, sizeof(ptp_3f), ptr_cb, scroll_cb, &plog) == 1);
    assert(ptp.mode == 2u && ptp.expect_cont == 1u);
    assert(sam_ptp_decode(&ptp, ptp_cont, sizeof(ptp_cont), ptr_cb, scroll_cb, &plog) == 1);
    assert(ptp.mode == 2u && ptp.expect_cont == 0u);

    /* sam_rqid_next_request must skip reserved event IDs 1..38 on wraparound */
    assert(sam_rqid_next_request(0xFFFFu) == 0u);
    assert(sam_rqid_next_request(0u) == (SAM_EVENT_ID_COUNT + 1u));
    assert(!sam_rqid_is_event(sam_rqid_next_request(0u)));

    /* 4. Battery decoding (mWh -> mAh conversion + charging state) */
    uint8_t present = 0u, ac = 0u;
    const uint8_t sta[4] = {0x1Fu, 0, 0, 0};
    const uint8_t psr[4] = {0x01u, 0, 0, 0};
    assert(sam_bat_decode_sta(sta, sizeof(sta), &present) == 1 && present == 1u);
    assert(sam_bat_decode_psr(psr, sizeof(psr), &ac) == 1 && ac == 1u);

    struct sam_bat_bix bix = {0, 0u, 53000u, 50000u, 11500u, 12u}; /* mWh */
    struct sam_bat_bst bst = {0x02u, 23000u, 40000u, 11500u};      /* charging, 80% */
    struct sam_bat_iokit bio;
    sam_bat_compute_iokit(&bix, 1, &bst, 1, present, ac, &bio);
    assert(bio.present == 1u && bio.external_connected == 1u && bio.is_charging == 1u);
    assert(bio.pct == 80u && bio.amperage_ma > 0 && bio.max_mah > 0u);
}

struct mock_gcc_s2 {
    uint32_t s2[0x400 / 4];
    uint32_t vote[0x100 / 4];
    uint32_t rcg_writes;
    bool stick_cbcr;
    bool stick_rcg_update;
};

static uint32_t mock_gcc_rd_s2(void *c, uint32_t off)
{
    struct mock_gcc_s2 *g = (struct mock_gcc_s2 *)c;
    assert((off & 3u) == 0u && off < sizeof(g->s2));
    return g->s2[off / 4u];
}

static void mock_gcc_wr_s2(void *c, uint32_t off, uint32_t val)
{
    struct mock_gcc_s2 *g = (struct mock_gcc_s2 *)c;
    assert((off & 3u) == 0u && off < sizeof(g->s2));
    if (off >= SP11_SAM_GCC_S2_RCG_CMD && off <= SP11_SAM_GCC_S2_RCG_D)
        g->rcg_writes++;
    if (off == SP11_SAM_GCC_S2_RCG_CMD && (val & 1u) != 0u) {
        g->s2[off / 4u] = g->stick_rcg_update ? 1u : 0u;
        return;
    }
    g->s2[off / 4u] = val;
}

static uint32_t mock_gcc_rd_vote(void *c, uint32_t off)
{
    struct mock_gcc_s2 *g = (struct mock_gcc_s2 *)c;
    assert((off & 3u) == 0u && off < sizeof(g->vote));
    return g->vote[off / 4u];
}

static void mock_gcc_wr_vote(void *c, uint32_t off, uint32_t val)
{
    struct mock_gcc_s2 *g = (struct mock_gcc_s2 *)c;
    assert((off & 3u) == 0u && off < sizeof(g->vote));
    g->vote[off / 4u] = val;
    if (off == SP11_SAM_GCC_VOTE_OFF && !g->stick_cbcr) {
        if (val & SP11_SAM_GCC_S2_VOTE_BIT)
            g->s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] &= ~SP11_SAM_GCC_CBCR_CLK_OFF;
        else
            g->s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] |= SP11_SAM_GCC_CBCR_CLK_OFF;
    }
}

static void mock_gcc_delay(void *c, uint32_t us) { (void)c; (void)us; }

static void test_sam_s2_clock_bringup(void)
{
    /* Verify 64 MHz plain RCG math matches 300 MHz * 16 / 75 = 64,000,000 Hz */
    assert(sam_s2_rcg2_decode_hz(SP11_SAM_RCG_CFG_64MHZ, SP11_SAM_RCG_M_64MHZ, SP11_SAM_RCG_N_64MHZ) == 64000000u);

    /* 1. Plain RCG cold start (UEFI leaves CBCR CLK_OFF=1, vote bit 12=0, DFS=0) */
    struct mock_gcc_s2 g;
    memset(&g, 0, sizeof(g));
    g.vote[SP11_SAM_GCC_GPLL0_VOTE_OFF / 4u] = 1u;
    g.s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] = SP11_SAM_GCC_CBCR_CLK_OFF;
    g.s2[SP11_SAM_GCC_S2_RCG_CFG / 4u] = 0xAA000000u; /* preserve unrelated upper bits */
    struct sam_s2_clk_ops ops = {&g, mock_gcc_rd_s2, mock_gcc_wr_s2, mock_gcc_rd_vote, mock_gcc_wr_vote, mock_gcc_delay};
    struct sam_s2_clk_result res;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_OK);
    assert(res.voted_here == 1u && res.dfs_mode == 0u && res.m_clk_cfg == 0x11u);
    assert((g.vote[SP11_SAM_GCC_VOTE_OFF / 4u] & SP11_SAM_GCC_S2_VOTE_BIT) != 0u);
    assert((res.cbcr_after & SP11_SAM_GCC_CBCR_CLK_OFF) == 0u);
    assert(g.s2[SP11_SAM_GCC_S2_RCG_M / 4u] == SP11_SAM_RCG_M_64MHZ);
    assert(g.s2[SP11_SAM_GCC_S2_RCG_N / 4u] == SP11_SAM_RCG_N_64MHZ);
    assert(g.s2[SP11_SAM_GCC_S2_RCG_D / 4u] == SP11_SAM_RCG_D_64MHZ);
    assert(res.rcg_cfg_after == (0xAA000000u | SP11_SAM_RCG_CFG_64MHZ));

    /* 2. DFS RCG mode: MUST select level without writing any RCG M/N/D/CFG/CMD register */
    memset(&g, 0, sizeof(g));
    g.vote[SP11_SAM_GCC_GPLL0_VOTE_OFF / 4u] = 1u;
    g.s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] = SP11_SAM_GCC_CBCR_CLK_OFF;
    g.s2[SP11_SAM_GCC_S2_DFS_CMD / 4u] = 1u;
    /* Program DFS level 5 = 64 MHz */
    g.s2[(SP11_SAM_GCC_S2_RCG_CMD + 0x1Cu + 4u * 5u) / 4u] = SP11_SAM_RCG_CFG_64MHZ;
    g.s2[(SP11_SAM_GCC_S2_RCG_CMD + 0x5Cu + 4u * 5u) / 4u] = SP11_SAM_RCG_M_64MHZ;
    g.s2[(SP11_SAM_GCC_S2_RCG_CMD + 0x9Cu + 4u * 5u) / 4u] = SP11_SAM_RCG_N_64MHZ;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_OK);
    assert(res.dfs_mode == 1u && res.clk_sel == 5u && res.m_clk_cfg == 0x11u);
    assert(g.rcg_writes == 0u);

    /* 3. Negative fault cases: must fail closed */
    /* 3a. Bus fault (0xFFFFFFFF) */
    g.s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] = 0xFFFFFFFFu;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_BUS_FAULT);
    /* 3b. Non-/1 RO divider */
    g.s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] = 0u;
    g.s2[SP11_SAM_GCC_S2_DIV_OFF / 4u] = 2u;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_BAD_DIV);
    g.s2[SP11_SAM_GCC_S2_DIV_OFF / 4u] = 0u;
    /* 3c. GPLL0 not voted */
    g.vote[SP11_SAM_GCC_GPLL0_VOTE_OFF / 4u] = 0u;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_GPLL0_OFF);
    g.vote[SP11_SAM_GCC_GPLL0_VOTE_OFF / 4u] = 1u;
    /* 3d. CBCR stuck CLK_OFF -> must roll back vote bit 12 */
    g.vote[SP11_SAM_GCC_VOTE_OFF / 4u] = 0u;
    g.s2[SP11_SAM_GCC_S2_CBCR_OFF / 4u] = SP11_SAM_GCC_CBCR_CLK_OFF;
    g.stick_cbcr = true;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_CBCR_TMO);
    assert((g.vote[SP11_SAM_GCC_VOTE_OFF / 4u] & SP11_SAM_GCC_S2_VOTE_BIT) == 0u);
    g.stick_cbcr = false;
    /* 3e. RCG UPDATE stuck in plain mode */
    g.s2[SP11_SAM_GCC_S2_DFS_CMD / 4u] = 0u;
    g.stick_rcg_update = true;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_RCG_TMO);
    g.stick_rcg_update = false;
    /* 3f. DFS mode with no 64 MHz level */
    memset(&g, 0, sizeof(g));
    g.vote[SP11_SAM_GCC_GPLL0_VOTE_OFF / 4u] = 1u;
    g.s2[SP11_SAM_GCC_S2_DFS_CMD / 4u] = 1u;
    assert(sam_s2_enable_clock_64mhz(&ops, &res) == SAM_CLK_ERR_NO_DFS);
}

struct mt2_log {
    uint32_t count;
    size_t last_len;
    uint8_t last_pkt[SAM_MT2_MAX_REPORT_LEN];
};

static void mt2_cb(void *ctx, const uint8_t *pkt, size_t len)
{
    struct mt2_log *m = (struct mt2_log *)ctx;
    assert(pkt && len >= SAM_MT2_HEADER_LEN && len <= SAM_MT2_MAX_REPORT_LEN);
    assert(pkt[0] == 0x02u);
    m->count++;
    m->last_len = len;
    memcpy(m->last_pkt, pkt, len);
}

static void test_sam_mt2_trackpad(void)
{
    size_t dlen = 0u;
    const uint8_t *desc = sam_mt2_report_descriptor(&dlen);
    assert(desc != NULL && dlen > 64u);

    struct sam_mt2_state st;
    sam_mt2_init(&st);

    /* AppleMultitouchDriver feature-report length query handshake */
    const uint8_t q[2] = {0x01u, 0xD9u};
    sam_mt2_handle_set_report(&st, 0x01u, q, sizeof(q));
    uint8_t rbuf[80];
    assert(sam_mt2_handle_get_report(&st, 0x01u, rbuf, sizeof(rbuf)) == 5u && rbuf[1] == 0xD9u && rbuf[3] == 0x10u);
    assert(sam_mt2_handle_get_report(&st, 0xD9u, rbuf, sizeof(rbuf)) == 17u);
    assert(sam_mt2_handle_get_report(&st, 0xDBu, rbuf, sizeof(rbuf)) == 74u);
    assert(sam_mt2_handle_get_report(&st, 0xFEu, rbuf, sizeof(rbuf)) == 0u);

    /* 1-finger touch, move, physical click, and lift */
    struct mt2_log mlog = {0};
    uint8_t f_down[19] = {0x81u, 0x03u, 0x20u, 0x04u, 0x10u, 0x02u, 0, 0, 0, 0, 0, 0x10, 0x00, 1u, 0u};
    uint8_t f_click[19] = {0x81u, 0x03u, 0x40u, 0x04u, 0x30u, 0x02u, 0, 0, 0, 0, 0, 0x20, 0x00, 1u, 1u};
    uint8_t f_up[19] = {0x81u, 0x00u, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x30, 0x00, 0u, 0u};
    assert(sam_mt2_feed_ptp(&st, f_down, sizeof(f_down), 100u, mt2_cb, &mlog) == 1);
    assert(mlog.count >= 1u && mlog.last_len == SAM_MT2_HEADER_LEN + SAM_MT2_FINGER_LEN);
    assert(sam_mt2_feed_ptp(&st, f_click, sizeof(f_click), 108u, mt2_cb, &mlog) == 1);
    assert(mlog.last_pkt[1] == 1u);
    assert(sam_mt2_feed_ptp(&st, f_up, sizeof(f_up), 116u, mt2_cb, &mlog) == 1);
    assert(mlog.last_pkt[1] == 0u);

    /* 3-finger gesture via hybrid primary + continuation packet (matching scan_time 0x0144) */
    uint8_t f3_a[19] = {0x81u, 0x03u, 0x64u, 0x00u, 0x64u, 0x00u, 0x07u, 0xC8u, 0x00u, 0x64u, 0x00u, 0x44, 0x01, 3u, 0u};
    uint8_t f3_b[19] = {0x81u, 0x0Bu, 0x2Cu, 0x01u, 0x64u, 0x00u, 0, 0, 0, 0, 0, 0x44, 0x01, 0u, 0u};
    assert(sam_mt2_feed_ptp(&st, f3_a, sizeof(f3_a), 200u, mt2_cb, &mlog) == 1);
    assert(sam_mt2_feed_ptp(&st, f3_b, sizeof(f3_b), 201u, mt2_cb, &mlog) == 1);
    assert(st.stat_max_mt2_fingers == 3u && st.stat_cont_matched == 1u);

    sam_mt2_release_all(&st, 220u, mt2_cb, &mlog);
    assert(st.was_active == 0u);
}

int main(void)
{
    test_nvme_and_gpt_fence();
    test_sam_hid_and_battery();
    test_sam_s2_clock_bringup();
    test_sam_mt2_trackpad();
    printf("PASS: SP11 Stage 2 NVMe core, CRC32 GPT fence, SAM HID/battery, GCC S2 64 MHz clock, and Apple MT2 trackpad verified\n");
    return 0;
}
