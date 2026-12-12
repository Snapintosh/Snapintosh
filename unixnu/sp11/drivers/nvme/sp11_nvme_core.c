/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 freestanding PCIe6a NVMe core & CRC32 GPT write fence.
 * Freestanding C11 (no libc): safe in XNU static kernel archives and host tests.
 */
#include "sp11_nvme_core.h"

/* Apple APFS GPT partition type GUID (7C3457EF-0000-11AA-AA11-00306543ECAC) in UEFI mixed-endian bytes. */
static const uint8_t kApfsTypeGuid[16] = {
    0xEF, 0x57, 0x34, 0x7C, 0x00, 0x00, 0xAA, 0x11,
    0xAA, 0x11, 0x00, 0x30, 0x65, 0x43, 0xEC, 0xAC,
};

static void zero_bytes(void *dst, size_t n)
{
    uint8_t *p = (uint8_t *)dst;
    for (size_t i = 0; i < n; i++)
        p[i] = 0u;
}

static void copy_bytes(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; i++)
        d[i] = s[i];
}

static bool bytes_equal(const uint8_t *a, const uint8_t *b, size_t n)
{
    for (size_t i = 0; i < n; i++)
        if (a[i] != b[i])
            return false;
    return true;
}

static bool is_zero_guid(const uint8_t g[16])
{
    for (size_t i = 0; i < 16; i++)
        if (g[i] != 0u)
            return false;
    return true;
}

static uint32_t rd_le32(const uint8_t *p, size_t off)
{
    return (uint32_t)p[off] |
           ((uint32_t)p[off + 1u] << 8) |
           ((uint32_t)p[off + 2u] << 16) |
           ((uint32_t)p[off + 3u] << 24);
}

static uint64_t rd_le64(const uint8_t *p, size_t off)
{
    return (uint64_t)rd_le32(p, off) | ((uint64_t)rd_le32(p, off + 4u) << 32);
}

static void wr_le32(uint8_t *p, size_t off, uint32_t v)
{
    p[off]      = (uint8_t)(v & 0xFFu);
    p[off + 1u] = (uint8_t)((v >> 8) & 0xFFu);
    p[off + 2u] = (uint8_t)((v >> 16) & 0xFFu);
    p[off + 3u] = (uint8_t)((v >> 24) & 0xFFu);
}

static void wr_le64(uint8_t *p, size_t off, uint64_t v)
{
    wr_le32(p, off, (uint32_t)(v & 0xFFFFFFFFu));
    wr_le32(p, off + 4u, (uint32_t)(v >> 32));
}

uint32_t sp11_nvme_crc32_update(uint32_t crc_state, const void *data, size_t len)
{
    const uint8_t *p = (const uint8_t *)data;
    uint32_t crc = crc_state;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint32_t)p[i];
        for (unsigned b = 0; b < 8u; b++) {
            uint32_t mask = (uint32_t)(-(int32_t)(crc & 1u));
            crc = (crc >> 1) ^ (0xEDB88320u & mask);
        }
    }
    return crc;
}

uint32_t sp11_nvme_crc32(const void *data, size_t len)
{
    return ~sp11_nvme_crc32_update(0xFFFFFFFFu, data, len);
}

static uint64_t bar_rd64(const struct sp11_nvme_ops *ops, uint32_t off)
{
    uint64_t lo = ops->bar_rd32(ops->ctx, off);
    uint64_t hi = ops->bar_rd32(ops->ctx, off + 4u);
    return lo | (hi << 32);
}

static void bar_wr64(const struct sp11_nvme_ops *ops, uint32_t off, uint64_t val)
{
    ops->bar_wr32(ops->ctx, off, (uint32_t)(val & 0xFFFFFFFFu));
    ops->bar_wr32(ops->ctx, off + 4u, (uint32_t)(val >> 32));
}

static uint32_t doorbell_off(uint32_t dstrd, uint32_t idx)
{
    return SP11_NVME_REG_DBS + (idx * (4u << dstrd));
}

static uint32_t ecam_bdf_off(uint8_t bus, uint8_t dev, uint8_t fn, uint16_t reg)
{
    return ((uint32_t)bus << 20) | ((uint32_t)dev << 15) | ((uint32_t)fn << 12) | (uint32_t)(reg & 0xFFCu);
}

/* Force PCI Power Management capability (cap ID 0x01) from D3hot/D2/D1 back to D0. */
static uint16_t wake_pci_d0(const struct sp11_nvme_ops *ops, uint8_t bus, uint8_t dev, uint8_t fn)
{
    uint32_t st = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, fn, 0x04));
    if (st == 0xFFFFFFFFu || !(st & (1u << 20)))
        return 0u;
    uint32_t ptr = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, fn, 0x34)) & 0xFCu;
    for (unsigned hop = 0u; ptr >= 0x40u && ptr <= 0xFCu && hop < 48u; hop++) {
        uint32_t cap = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, fn, (uint16_t)ptr));
        if (cap == 0xFFFFFFFFu || cap == 0u)
            break;
        if ((cap & 0xFFu) == 0x01u) {
            uint16_t pmcsr_off = (uint16_t)(ptr + 4u);
            uint32_t pmcsr = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, fn, pmcsr_off));
            if ((pmcsr & 0x3u) != 0u) {
                ops->ecam_wr32(ops->ctx, ecam_bdf_off(bus, dev, fn, pmcsr_off), pmcsr & ~0x3u);
                if (ops->delay_us)
                    ops->delay_us(ops->ctx, 15000u);
                pmcsr = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, fn, pmcsr_off));
            }
            return (uint16_t)(pmcsr & 0xFFFFu);
        }
        uint32_t next = (cap >> 8) & 0xFCu;
        if (next == ptr)
            break;
        ptr = next;
    }
    return 0u;
}

int sp11_nvme_probe_ecam(const struct sp11_nvme_ops *ops, bool require_sp11_ids,
                         struct sp11_nvme_pci_info *out)
{
    if (!ops || !ops->ecam_rd32 || !ops->ecam_wr32 || !out)
        return SP11_NVME_ERR_ARG;

    zero_bytes(out, sizeof(*out));
    uint32_t rp_id = ops->ecam_rd32(ops->ctx, ecam_bdf_off(0, 0, 0, 0x00));
    uint32_t rp_cls = ops->ecam_rd32(ops->ctx, ecam_bdf_off(0, 0, 0, 0x08)) >> 8;
    out->rp_vid = (uint16_t)(rp_id & 0xFFFFu);
    out->rp_did = (uint16_t)(rp_id >> 16);

    uint8_t found_bus = 1u, found_dev = 0u, found_fn = 0u;
    uint32_t ep_id = 0xFFFFFFFFu, ep_cls = 0u;
    bool found = false;

    if (require_sp11_ids) {
        if (out->rp_vid != SP11_NVME_RP_VID || out->rp_did != SP11_NVME_RP_DID || rp_cls != 0x060400u)
            return SP11_NVME_ERR_ECAM;
        ep_id = ops->ecam_rd32(ops->ctx, ecam_bdf_off(1, 0, 0, 0x00));
        ep_cls = ops->ecam_rd32(ops->ctx, ecam_bdf_off(1, 0, 0, 0x08)) >> 8;
        if (ep_id != 0xFFFFFFFFu && ep_id != 0u && ep_cls == 0x010802u &&
            (uint16_t)(ep_id & 0xFFFFu) == SP11_NVME_EP_VID &&
            (uint16_t)(ep_id >> 16) == SP11_NVME_EP_DID) {
            found = true;
        }
    } else {
        for (uint8_t bus = 0u; bus <= 1u && !found; bus++) {
            for (uint8_t dev = 0u; dev < 16u && !found; dev++) {
                uint32_t id = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, 0, 0x00));
                if (id == 0xFFFFFFFFu || id == 0u)
                    continue;
                uint32_t cls = ops->ecam_rd32(ops->ctx, ecam_bdf_off(bus, dev, 0, 0x08)) >> 8;
                if (cls == 0x010802u) {
                    found_bus = bus;
                    found_dev = dev;
                    found_fn = 0u;
                    ep_id = id;
                    ep_cls = cls;
                    found = true;
                }
            }
        }
    }
    if (!found)
        return SP11_NVME_ERR_ECAM;

    out->ep_vid = (uint16_t)(ep_id & 0xFFFFu);
    out->ep_did = (uint16_t)(ep_id >> 16);
    out->ep_class = ep_cls;
    out->ep_bus = found_bus;
    out->ep_dev = found_dev;
    out->ep_fn = found_fn;

    /*
     * UEFI ExitBootServices() can clear Root Port MSE/BME or leave the Samsung
     * NVMe in D3hot. Wake both the Root Port and Endpoint to D0 and re-enable
     * Memory Space + Bus Master on both before reading BAR0 or issuing DMA.
     */
    if (found_bus != 0u) {
        out->rp_pmcsr = wake_pci_d0(ops, 0u, 0u, 0u);
        uint32_t rp_cmd = ops->ecam_rd32(ops->ctx, ecam_bdf_off(0u, 0u, 0u, 0x04));
        rp_cmd = (rp_cmd & 0xFFFFu) | (1u << 1) | (1u << 2);
        ops->ecam_wr32(ops->ctx, ecam_bdf_off(0u, 0u, 0u, 0x04), rp_cmd);
        out->rp_cmd = (uint16_t)(ops->ecam_rd32(ops->ctx, ecam_bdf_off(0u, 0u, 0u, 0x04)) & 0xFFFFu);
    }

    out->ep_pmcsr = wake_pci_d0(ops, found_bus, found_dev, found_fn);

    uint32_t bar0_lo = ops->ecam_rd32(ops->ctx, ecam_bdf_off(found_bus, found_dev, found_fn, 0x10));
    uint32_t bar0_hi = ((bar0_lo & 0x6u) == 0x4u)
                           ? ops->ecam_rd32(ops->ctx, ecam_bdf_off(found_bus, found_dev, found_fn, 0x14))
                           : 0u;
    uint64_t bar0 = ((uint64_t)bar0_hi << 32) | (uint64_t)(bar0_lo & ~0xFu);
    if (bar0 == 0u || (bar0 & (SP11_NVME_PAGE_SIZE - 1u)) != 0u)
        return SP11_NVME_ERR_BAR;
    out->bar0_phys = bar0;

    /* Enable Memory Space (bit 1), Bus Master (bit 2), and disable legacy INTx (bit 10). */
    uint32_t cmd = ops->ecam_rd32(ops->ctx, ecam_bdf_off(found_bus, found_dev, found_fn, 0x04));
    cmd = (cmd & 0xFFFFu) | (1u << 1) | (1u << 2) | (1u << 10);
    ops->ecam_wr32(ops->ctx, ecam_bdf_off(found_bus, found_dev, found_fn, 0x04), cmd);
    out->ep_cmd = (uint16_t)(ops->ecam_rd32(ops->ctx, ecam_bdf_off(found_bus, found_dev, found_fn, 0x04)) & 0xFFFFu);
    return SP11_NVME_OK;
}

static int wait_csts_rdy(struct sp11_nvme_ctrl *ctrl, bool want_rdy)
{
    uint64_t start = ctrl->ops.now_us(ctrl->ops.ctx);
    uint64_t limit_us = (uint64_t)ctrl->ready_timeout_ms * 1000u;
    for (;;) {
        uint32_t csts = ctrl->ops.bar_rd32(ctrl->ops.ctx, SP11_NVME_REG_CSTS);
        ctrl->init_csts = csts;
        if (want_rdy && (csts & SP11_NVME_CSTS_CFS)) {
            ctrl->dead = true;
            return SP11_NVME_ERR_CTRL;
        }
        bool rdy = (csts & SP11_NVME_CSTS_RDY) != 0u;
        if (rdy == want_rdy)
            return SP11_NVME_OK;
        if (ctrl->ops.now_us(ctrl->ops.ctx) - start >= limit_us) {
            ctrl->dead = true;
            return SP11_NVME_ERR_TIMEOUT;
        }
        if (ctrl->ops.delay_us)
            ctrl->ops.delay_us(ctrl->ops.ctx, 100u);
    }
}

static int submit_sync(struct sp11_nvme_ctrl *ctrl, bool is_admin, const uint32_t sqe_words[16])
{
    if (ctrl->dead)
        return SP11_NVME_ERR_DEAD;

    uint32_t sq_off = is_admin ? SP11_NVME_OFF_ASQ : SP11_NVME_OFF_IOSQ;
    uint32_t cq_off = is_admin ? SP11_NVME_OFF_ACQ : SP11_NVME_OFF_IOCQ;
    uint16_t depth  = is_admin ? SP11_NVME_ADMIN_DEPTH : SP11_NVME_IO_DEPTH;
    uint16_t *tail  = is_admin ? &ctrl->adm_sq_tail : &ctrl->io_sq_tail;
    uint16_t *head  = is_admin ? &ctrl->adm_cq_head : &ctrl->io_cq_head;
    uint8_t  *phase = is_admin ? &ctrl->adm_cq_phase : &ctrl->io_cq_phase;
    uint32_t sq_db  = is_admin ? 0u : 2u;
    uint32_t cq_db  = is_admin ? 1u : 3u;
    uint16_t expect_sqid = is_admin ? 0u : 1u;

    uint16_t cid = ctrl->next_cid;
    ctrl->next_cid = (uint16_t)((ctrl->next_cid % 0xFFFEu) + 1u);

    uint32_t slot_off = sq_off + (uint32_t)(*tail) * 64u;
    uint8_t *slot = ctrl->dma_virt + slot_off;
    uint32_t w0 = (sqe_words[0] & 0xFFFFu) | ((uint32_t)cid << 16);
    wr_le32(slot, 0u, w0);
    for (unsigned i = 1u; i < 16u; i++)
        wr_le32(slot, i * 4u, sqe_words[i]);

    if (ctrl->ops.dma_clean)
        ctrl->ops.dma_clean(ctrl->ops.ctx, slot_off, 64u);

    *tail = (uint16_t)((*tail + 1u) % depth);
    ctrl->ops.bar_wr32(ctrl->ops.ctx, doorbell_off(ctrl->dstrd, sq_db), *tail);

    uint32_t cqe_off = cq_off + (uint32_t)(*head) * 16u;
    uint8_t *cqe = ctrl->dma_virt + cqe_off;
    uint64_t start = ctrl->ops.now_us(ctrl->ops.ctx);
    uint64_t limit_us = (uint64_t)ctrl->ready_timeout_ms * 1000u;
    uint32_t dw3 = 0;

    for (;;) {
        if (ctrl->ops.dma_inval)
            ctrl->ops.dma_inval(ctrl->ops.ctx, cqe_off, 16u);
        dw3 = rd_le32(cqe, 12u);
        if (((dw3 >> 16) & 1u) == *phase)
            break;
        if (ctrl->ops.now_us(ctrl->ops.ctx) - start >= limit_us) {
            ctrl->errors++;
            ctrl->dead = true;
            return SP11_NVME_ERR_TIMEOUT;
        }
        if (ctrl->ops.delay_us)
            ctrl->ops.delay_us(ctrl->ops.ctx, 10u);
    }

    uint32_t dw2 = rd_le32(cqe, 8u);
    *head = (uint16_t)((*head + 1u) % depth);
    if (*head == 0u)
        *phase ^= 1u;
    ctrl->ops.bar_wr32(ctrl->ops.ctx, doorbell_off(ctrl->dstrd, cq_db), *head);

    uint16_t got_cid = (uint16_t)(dw3 & 0xFFFFu);
    uint16_t got_sqid = (uint16_t)(dw2 >> 16);
    uint16_t got_sqhd = (uint16_t)(dw2 & 0xFFFFu);
    uint16_t status = (uint16_t)((dw3 >> 17) & 0x7FFFu);
    ctrl->last_status = status;

    if (got_cid != cid || got_sqid != expect_sqid || got_sqhd >= depth) {
        ctrl->errors++;
        ctrl->dead = true;
        return SP11_NVME_ERR_STATUS;
    }
    if (status != 0u) {
        ctrl->errors++;
        return SP11_NVME_ERR_STATUS;
    }
    return SP11_NVME_OK;
}

static void trim_ascii(char *dst, const uint8_t *src, size_t len)
{
    size_t end = len;
    while (end > 0u && (src[end - 1u] == ' ' || src[end - 1u] == 0u))
        end--;
    for (size_t i = 0; i < end; i++) {
        uint8_t c = src[i];
        dst[i] = (c >= 0x20u && c < 0x7Fu) ? (char)c : '?';
    }
    dst[end] = '\0';
}

int sp11_nvme_init(struct sp11_nvme_ctrl *ctrl, const struct sp11_nvme_ops *ops,
                   uint8_t *dma_virt, uint64_t dma_phys, size_t dma_size,
                   const struct sp11_nvme_pci_info *pci)
{
    if (!ctrl || !ops || !ops->bar_rd32 || !ops->bar_wr32 || !ops->now_us ||
        !dma_virt || !dma_phys || (dma_phys & (SP11_NVME_PAGE_SIZE - 1u)) != 0u ||
        dma_size < SP11_NVME_ARENA_BYTES) {
        return SP11_NVME_ERR_ARG;
    }

    zero_bytes(ctrl, sizeof(*ctrl));
    ctrl->ops = *ops;
    ctrl->dma_virt = dma_virt;
    ctrl->dma_phys = dma_phys;
    ctrl->dma_size = dma_size;
    if (pci)
        ctrl->pci = *pci;
    ctrl->adm_cq_phase = 1u;
    ctrl->io_cq_phase = 1u;
    ctrl->next_cid = 1u;

    ctrl->init_step = 1u;
    uint64_t cap = bar_rd64(ops, SP11_NVME_REG_CAP);
    if ((cap == 0u || cap == UINT64_MAX) && ops->delay_us) {
        ops->delay_us(ops->ctx, 15000u);
        cap = bar_rd64(ops, SP11_NVME_REG_CAP);
    }
    ctrl->init_cap = cap;
    if (cap == 0u || cap == UINT64_MAX)
        return SP11_NVME_ERR_CAP;
    uint32_t mqes = (uint32_t)(cap & 0xFFFFu) + 1u;
    uint32_t to_500ms = (uint32_t)((cap >> 24) & 0xFFu);
    uint32_t dstrd = (uint32_t)((cap >> 32) & 0xFu);
    uint32_t mpsmin = (uint32_t)((cap >> 48) & 0xFu);
    if (mqes < SP11_NVME_IO_DEPTH || dstrd > 4u || mpsmin > 0u)
        return SP11_NVME_ERR_CAP;

    ctrl->dstrd = dstrd;
    ctrl->ready_timeout_ms = to_500ms ? (to_500ms * 500u) : 5000u;
    if (ctrl->ready_timeout_ms < 5000u)
        ctrl->ready_timeout_ms = 5000u;

    /*
     * Mask legacy interrupts and cleanly reset the controller before reprogramming
     * admin queues. EDK2 NvmExpressDxe's ExitBootServices() leaves CC.SHN=01b and
     * CSTS.SHST=10b; per NVMe 1.4 s7.6.2, write CC=0 to clear both EN and SHN.
     */
    ctrl->init_step = 2u;
    ops->bar_wr32(ops->ctx, SP11_NVME_REG_INTMS, 0xFFFFFFFFu);
    uint32_t cc = ops->bar_rd32(ops->ctx, SP11_NVME_REG_CC);
    uint32_t csts = ops->bar_rd32(ops->ctx, SP11_NVME_REG_CSTS);
    ctrl->init_cc = cc;
    ctrl->init_csts = csts;
    if ((cc & (SP11_NVME_CC_EN | SP11_NVME_CC_SHN_MASK)) != 0u ||
        (csts & (SP11_NVME_CSTS_RDY | SP11_NVME_CSTS_SHST_MASK)) != 0u) {
        ops->bar_wr32(ops->ctx, SP11_NVME_REG_CC, 0u);
        int rc = wait_csts_rdy(ctrl, false);
        if (rc != SP11_NVME_OK)
            return rc;
    }

    /* Clear admin/I/O queues so phase bits start cleanly at 0 (controller writes 1). */
    zero_bytes(dma_virt + SP11_NVME_OFF_ASQ, SP11_NVME_OFF_IDENT - SP11_NVME_OFF_ASQ);
    if (ops->dma_clean)
        ops->dma_clean(ops->ctx, SP11_NVME_OFF_ASQ, SP11_NVME_OFF_IDENT - SP11_NVME_OFF_ASQ);

    ctrl->init_step = 3u;
    uint32_t aqa = ((SP11_NVME_ADMIN_DEPTH - 1u) << 16) | (SP11_NVME_ADMIN_DEPTH - 1u);
    ops->bar_wr32(ops->ctx, SP11_NVME_REG_AQA, aqa);
    bar_wr64(ops, SP11_NVME_REG_ASQ, dma_phys + SP11_NVME_OFF_ASQ);
    bar_wr64(ops, SP11_NVME_REG_ACQ, dma_phys + SP11_NVME_OFF_ACQ);

    uint32_t new_cc = SP11_NVME_CC_EN | SP11_NVME_CC_IOSQES_64 | SP11_NVME_CC_IOCQES_16;
    ops->bar_wr32(ops->ctx, SP11_NVME_REG_CC, new_cc);
    ctrl->init_cc = ops->bar_rd32(ops->ctx, SP11_NVME_REG_CC);
    int rc = wait_csts_rdy(ctrl, true);
    if (rc != SP11_NVME_OK)
        return rc;

    /* Identify Controller (CNS = 0x01). */
    ctrl->init_step = 4u;
    uint64_t id_pa = dma_phys + SP11_NVME_OFF_IDENT;
    zero_bytes(dma_virt + SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);
    if (ops->dma_clean)
        ops->dma_clean(ops->ctx, SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);
    uint32_t sqe[16] = {
        SP11_NVME_ADM_IDENTIFY, 0u, 0u, 0u, 0u, 0u,
        (uint32_t)id_pa, (uint32_t)(id_pa >> 32), 0u, 0u,
        1u, 0u, 0u, 0u, 0u, 0u,
    };
    rc = submit_sync(ctrl, true, sqe);
    if (rc != SP11_NVME_OK)
        return rc;
    if (ops->dma_inval)
        ops->dma_inval(ops->ctx, SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);

    const uint8_t *id_ctrl = dma_virt + SP11_NVME_OFF_IDENT;
    trim_ascii(ctrl->serial, id_ctrl + 4u, 20u);
    trim_ascii(ctrl->model, id_ctrl + 24u, 40u);
    uint8_t mdts = id_ctrl[77u];
    uint32_t max_xfer = SP11_NVME_DATA_MAX;
    if (mdts > 0u && mdts < 20u) {
        uint32_t ctrl_max = SP11_NVME_PAGE_SIZE << mdts;
        if (ctrl_max < max_xfer)
            max_xfer = ctrl_max;
    }
    ctrl->max_transfer_bytes = max_xfer;

    /* Identify Namespace 1 (CNS = 0x00, NSID = 1). */
    ctrl->init_step = 5u;
    zero_bytes(dma_virt + SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);
    if (ops->dma_clean)
        ops->dma_clean(ops->ctx, SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);
    sqe[1] = 1u;
    sqe[10] = 0u;
    rc = submit_sync(ctrl, true, sqe);
    if (rc != SP11_NVME_OK)
        return rc;
    if (ops->dma_inval)
        ops->dma_inval(ops->ctx, SP11_NVME_OFF_IDENT, SP11_NVME_PAGE_SIZE);

    const uint8_t *id_ns = dma_virt + SP11_NVME_OFF_IDENT;
    ctrl->total_lbas = rd_le64(id_ns, 0u);
    uint8_t flbas = id_ns[26u] & 0xFu;
    uint32_t lbaf = rd_le32(id_ns, 128u + (size_t)flbas * 4u);
    uint8_t lbads = (uint8_t)((lbaf >> 16) & 0xFFu);
    if (ctrl->total_lbas == 0u || (lbads != 9u && lbads != 12u))
        return SP11_NVME_ERR_IDENTIFY;
    ctrl->lba_bytes = 1u << lbads;

    /* Create I/O Completion Queue (QID = 1, PC = 1, polling mode IEN = 0). */
    ctrl->init_step = 6u;
    uint64_t iocq_pa = dma_phys + SP11_NVME_OFF_IOCQ;
    uint32_t cq_sqe[16] = {
        SP11_NVME_ADM_CREATE_IOCQ, 0u, 0u, 0u, 0u, 0u,
        (uint32_t)iocq_pa, (uint32_t)(iocq_pa >> 32), 0u, 0u,
        ((SP11_NVME_IO_DEPTH - 1u) << 16) | 1u, 1u, 0u, 0u, 0u, 0u,
    };
    rc = submit_sync(ctrl, true, cq_sqe);
    if (rc != SP11_NVME_OK)
        return rc;

    /* Create I/O Submission Queue (QID = 1, CQID = 1, PC = 1). */
    ctrl->init_step = 7u;
    uint64_t iosq_pa = dma_phys + SP11_NVME_OFF_IOSQ;
    uint32_t sq_sqe[16] = {
        SP11_NVME_ADM_CREATE_IOSQ, 0u, 0u, 0u, 0u, 0u,
        (uint32_t)iosq_pa, (uint32_t)(iosq_pa >> 32), 0u, 0u,
        ((SP11_NVME_IO_DEPTH - 1u) << 16) | 1u, (1u << 16) | 1u, 0u, 0u, 0u, 0u,
    };
    rc = submit_sync(ctrl, true, sq_sqe);
    if (rc != SP11_NVME_OK)
        return rc;

    ctrl->init_step = 8u;
    ctrl->initialized = true;
    return SP11_NVME_OK;
}

static int nvme_rw_chunk(struct sp11_nvme_ctrl *ctrl, uint8_t opcode,
                         uint64_t lba, uint32_t count, void *buf)
{
    uint64_t bytes = (uint64_t)count * (uint64_t)ctrl->lba_bytes;
    if (bytes == 0u || bytes > ctrl->max_transfer_bytes || bytes > SP11_NVME_DATA_MAX)
        return SP11_NVME_ERR_RANGE;

    uint64_t data_pa = ctrl->dma_phys + SP11_NVME_OFF_DATA;
    uint8_t *data_va = ctrl->dma_virt + SP11_NVME_OFF_DATA;
    if (opcode == SP11_NVME_NVM_WRITE)
        copy_bytes(data_va, buf, (size_t)bytes);
    if (ctrl->ops.dma_clean)
        ctrl->ops.dma_clean(ctrl->ops.ctx, SP11_NVME_OFF_DATA, (size_t)bytes);

    uint64_t pages = (bytes + SP11_NVME_PAGE_SIZE - 1u) / SP11_NVME_PAGE_SIZE;
    uint64_t prp2 = 0u;
    if (pages == 2u) {
        prp2 = data_pa + SP11_NVME_PAGE_SIZE;
    } else if (pages > 2u) {
        uint8_t *prp_va = ctrl->dma_virt + SP11_NVME_OFF_PRP;
        for (uint64_t i = 1u; i < pages; i++)
            wr_le64(prp_va, (size_t)(i - 1u) * 8u, data_pa + i * SP11_NVME_PAGE_SIZE);
        if (ctrl->ops.dma_clean)
            ctrl->ops.dma_clean(ctrl->ops.ctx, SP11_NVME_OFF_PRP, (size_t)(pages - 1u) * 8u);
        prp2 = ctrl->dma_phys + SP11_NVME_OFF_PRP;
    }

    uint32_t cdw12 = (count - 1u) | (opcode == SP11_NVME_NVM_WRITE ? (1u << 30) : 0u);
    uint32_t sqe[16] = {
        opcode, 1u, 0u, 0u, 0u, 0u,
        (uint32_t)data_pa, (uint32_t)(data_pa >> 32),
        (uint32_t)prp2, (uint32_t)(prp2 >> 32),
        (uint32_t)lba, (uint32_t)(lba >> 32),
        cdw12, 0u, 0u, 0u,
    };
    int rc = submit_sync(ctrl, false, sqe);
    if (rc != SP11_NVME_OK)
        return rc;

    if (opcode == SP11_NVME_NVM_READ) {
        if (ctrl->ops.dma_inval)
            ctrl->ops.dma_inval(ctrl->ops.ctx, SP11_NVME_OFF_DATA, (size_t)bytes);
        copy_bytes(buf, data_va, (size_t)bytes);
        ctrl->reads++;
    } else {
        ctrl->writes++;
    }
    return SP11_NVME_OK;
}

int sp11_nvme_read(struct sp11_nvme_ctrl *ctrl, uint64_t lba, uint32_t count, void *dst)
{
    if (!ctrl || !ctrl->initialized || ctrl->dead)
        return SP11_NVME_ERR_DEAD;
    if (!dst || count == 0u || lba >= ctrl->total_lbas || count > ctrl->total_lbas - lba) {
        ctrl->refused++;
        return SP11_NVME_ERR_RANGE;
    }
    uint32_t max_lbas = ctrl->max_transfer_bytes / ctrl->lba_bytes;
    uint8_t *out = (uint8_t *)dst;
    while (count > 0u) {
        uint32_t chunk = count > max_lbas ? max_lbas : count;
        int rc = nvme_rw_chunk(ctrl, SP11_NVME_NVM_READ, lba, chunk, out);
        if (rc != SP11_NVME_OK)
            return rc;
        out += (size_t)chunk * ctrl->lba_bytes;
        lba += chunk;
        count -= chunk;
    }
    return SP11_NVME_OK;
}

int sp11_nvme_write(struct sp11_nvme_ctrl *ctrl, uint64_t lba, uint32_t count, const void *src)
{
    if (!ctrl || !ctrl->initialized || ctrl->dead)
        return SP11_NVME_ERR_DEAD;
    if (!ctrl->allow_write) {
        ctrl->refused++;
        return SP11_NVME_ERR_READONLY;
    }
    if (!src || count == 0u || lba >= ctrl->total_lbas || count > ctrl->total_lbas - lba) {
        ctrl->refused++;
        return SP11_NVME_ERR_RANGE;
    }
    /* Hard SP11 write fence: reject anything outside the armed GPT Entry >= 5 window. */
    if (!ctrl->gpt_valid || !ctrl->fence_armed ||
        !sp11_nvme_gpt_write_allowed(ctrl->write_gpt_entry) ||
        lba < ctrl->write_first_lba || lba > ctrl->write_last_lba ||
        (uint64_t)(count - 1u) > ctrl->write_last_lba - lba) {
        ctrl->refused++;
        return SP11_NVME_ERR_FENCE;
    }
    uint32_t max_lbas = ctrl->max_transfer_bytes / ctrl->lba_bytes;
    const uint8_t *in = (const uint8_t *)src;
    while (count > 0u) {
        uint32_t chunk = count > max_lbas ? max_lbas : count;
        int rc = nvme_rw_chunk(ctrl, SP11_NVME_NVM_WRITE, lba, chunk, (void *)in);
        if (rc != SP11_NVME_OK)
            return rc;
        in += (size_t)chunk * ctrl->lba_bytes;
        lba += chunk;
        count -= chunk;
    }
    return SP11_NVME_OK;
}

int sp11_nvme_flush(struct sp11_nvme_ctrl *ctrl)
{
    if (!ctrl || !ctrl->initialized || ctrl->dead)
        return SP11_NVME_ERR_DEAD;
    uint32_t sqe[16] = {SP11_NVME_NVM_FLUSH, 1u, 0u};
    int rc = submit_sync(ctrl, false, sqe);
    if (rc == SP11_NVME_OK)
        ctrl->flushes++;
    return rc;
}

int sp11_nvme_parse_gpt(struct sp11_nvme_ctrl *ctrl)
{
    if (!ctrl || !ctrl->initialized || ctrl->dead)
        return SP11_NVME_ERR_DEAD;

    ctrl->gpt_valid = false;
    ctrl->fence_armed = false;
    ctrl->gpt_part_count = 0u;

    /* Reuse the 4 KiB Identify scratch page to keep XNU kernel stack usage tiny (<256 B). */
    uint8_t *sec = ctrl->dma_virt + SP11_NVME_OFF_IDENT;
    int rc = sp11_nvme_read(ctrl, 1u, 1u, sec);
    if (rc != SP11_NVME_OK)
        return rc;

    static const uint8_t kGptSig[8] = {'E', 'F', 'I', ' ', 'P', 'A', 'R', 'T'};
    if (!bytes_equal(sec, kGptSig, 8u))
        return SP11_NVME_ERR_GPT;

    uint32_t hdr_size = rd_le32(sec, 12u);
    if (hdr_size < 92u || hdr_size > ctrl->lba_bytes)
        return SP11_NVME_ERR_GPT;

    uint32_t saved_hdr_crc = rd_le32(sec, 16u);
    wr_le32(sec, 16u, 0u);
    uint32_t calc_hdr_crc = sp11_nvme_crc32(sec, hdr_size);
    wr_le32(sec, 16u, saved_hdr_crc);
    if (calc_hdr_crc != saved_hdr_crc)
        return SP11_NVME_ERR_GPT;

    uint64_t first_usable = rd_le64(sec, 40u);
    uint64_t last_usable  = rd_le64(sec, 48u);
    uint64_t part_lba     = rd_le64(sec, 72u);
    uint32_t num_entries  = rd_le32(sec, 80u);
    uint32_t entry_size   = rd_le32(sec, 84u);
    uint32_t saved_arr_crc = rd_le32(sec, 88u);

    if (first_usable < 2u || last_usable < first_usable || last_usable >= ctrl->total_lbas ||
        entry_size < 128u || entry_size > 512u || (entry_size & 7u) != 0u ||
        (ctrl->lba_bytes % entry_size) != 0u || num_entries == 0u || num_entries > 128u) {
        return SP11_NVME_ERR_GPT;
    }

    uint64_t arr_bytes = (uint64_t)num_entries * (uint64_t)entry_size;
    uint32_t arr_lbas = (uint32_t)((arr_bytes + ctrl->lba_bytes - 1u) / ctrl->lba_bytes);
    if (part_lba < 2u || part_lba + arr_lbas > first_usable)
        return SP11_NVME_ERR_GPT;

    /* Stream the partition array one LBA at a time (zero large stack buffers). */
    uint32_t arr_crc_state = 0xFFFFFFFFu;
    uint32_t entries_per_lba = ctrl->lba_bytes / entry_size;
    uint32_t entry_idx = 0u;
    uint64_t bytes_left = arr_bytes;

    for (uint32_t l = 0u; l < arr_lbas; l++) {
        rc = sp11_nvme_read(ctrl, part_lba + l, 1u, sec);
        if (rc != SP11_NVME_OK)
            return rc;
        size_t take_bytes = (bytes_left < ctrl->lba_bytes) ? (size_t)bytes_left : (size_t)ctrl->lba_bytes;
        arr_crc_state = sp11_nvme_crc32_update(arr_crc_state, sec, take_bytes);
        bytes_left -= take_bytes;

        for (uint32_t slot = 0u; slot < entries_per_lba && entry_idx < num_entries; slot++, entry_idx++) {
            const uint8_t *e = sec + (size_t)slot * entry_size;
            if (is_zero_guid(e))
                continue;
            uint64_t p_first = rd_le64(e, 32u);
            uint64_t p_last  = rd_le64(e, 40u);
            if (p_first < first_usable || p_last < p_first || p_last > last_usable)
                return SP11_NVME_ERR_GPT;
            if (ctrl->gpt_part_count < SP11_NVME_MAX_GPT_PARTS) {
                struct sp11_gpt_partition *dst = &ctrl->gpt_parts[ctrl->gpt_part_count++];
                dst->entry_1based = entry_idx + 1u;
                copy_bytes(dst->type_guid, e, 16u);
                copy_bytes(dst->unique_guid, e + 16u, 16u);
                dst->first_lba = p_first;
                dst->last_lba = p_last;
                dst->is_apfs = bytes_equal(dst->type_guid, kApfsTypeGuid, 16u);
            }
        }
    }

    if (~arr_crc_state != saved_arr_crc)
        return SP11_NVME_ERR_GPT;

    ctrl->gpt_first_usable = first_usable;
    ctrl->gpt_last_usable = last_usable;
    ctrl->gpt_valid = true;
    return SP11_NVME_OK;
}

int sp11_nvme_arm_write_fence(struct sp11_nvme_ctrl *ctrl, uint32_t entry_1based,
                              bool require_apfs, bool enable_writes)
{
    if (!ctrl || !ctrl->gpt_valid)
        return SP11_NVME_ERR_GPT;
    if (!sp11_nvme_gpt_write_allowed(entry_1based))
        return SP11_NVME_ERR_FENCE;

    const struct sp11_gpt_partition *target = NULL;
    for (uint32_t i = 0u; i < ctrl->gpt_part_count; i++) {
        if (ctrl->gpt_parts[i].entry_1based == entry_1based) {
            target = &ctrl->gpt_parts[i];
            break;
        }
    }
    if (!target)
        return SP11_NVME_ERR_FENCE;
    if (require_apfs && !target->is_apfs)
        return SP11_NVME_ERR_FENCE;

    /* Refuse if target overlaps any protected GPT entry (1..4) or GPT metadata. */
    if (target->first_lba < ctrl->gpt_first_usable || target->last_lba > ctrl->gpt_last_usable)
        return SP11_NVME_ERR_FENCE;
    for (uint32_t i = 0u; i < ctrl->gpt_part_count; i++) {
        const struct sp11_gpt_partition *other = &ctrl->gpt_parts[i];
        if (other->entry_1based == entry_1based)
            continue;
        bool disjoint = (target->last_lba < other->first_lba) || (other->last_lba < target->first_lba);
        if (!disjoint)
            return SP11_NVME_ERR_FENCE;
    }

    ctrl->write_gpt_entry = entry_1based;
    ctrl->write_first_lba = target->first_lba;
    ctrl->write_last_lba = target->last_lba;
    ctrl->fence_armed = true;
    ctrl->allow_write = enable_writes;
    return SP11_NVME_OK;
}
