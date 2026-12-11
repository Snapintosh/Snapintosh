/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 WCN7850 Wi-Fi 7 (17cb:1107 on PCIe4) static XNU kernel archive.
 *
 * Opt-in only: dormant unless boot-arg `sp11-wifi=1` is passed.
 * Performs strictly read-only PCIe4 GCC/LTSSM/ECAM/BHI qualification first so
 * EL1 visibility under Gunyah is confirmed cleanly before MHI mission bring-up.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_hw_map.h"
#include "sp11_wcn7850_core.h"
}

#define WIFI_LOG "SP11Wifi: "

class SP11WifiController : public IOService {
    OSDeclareDefaultStructors(SP11WifiController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;

private:
    static bool mapRo(uint64_t pa, size_t len, IOMemoryDescriptor **d, IOMemoryMap **m, volatile uint8_t **v);

    IOMemoryDescriptor *fGccDesc = nullptr, *fParfDesc = nullptr, *fEcamDesc = nullptr, *fBarDesc = nullptr;
    IOMemoryMap *fGccMap = nullptr, *fParfMap = nullptr, *fEcamMap = nullptr, *fBarMap = nullptr;
    volatile uint8_t *fGcc = nullptr, *fParf = nullptr, *fEcam = nullptr, *fBar = nullptr;
    struct sp11_wifi_bhi_info fBhi;
};

OSDefineMetaClassAndStructors(SP11WifiController, IOService)

bool SP11WifiController::mapRo(uint64_t pa, size_t len, IOMemoryDescriptor **d, IOMemoryMap **m, volatile uint8_t **v)
{
    *d = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress)(pa & ~0xFFFULL), len, kIODirectionIn);
    if (!*d) return false;
    *m = (*d)->map(kIOMapInhibitCache);
    if (!*m) return false;
    *v = reinterpret_cast<volatile uint8_t *>((*m)->getVirtualAddress());
    return *v != nullptr;
}

bool SP11WifiController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-wifi", &enabled, sizeof(enabled)) || enabled != 1u)
        return false;

    if (!mapRo(SP11_GCC_PCIE4_GDSC, 0x2000u, &fGccDesc, &fGccMap, &fGcc) ||
        !mapRo(SP11_PCIE4_PARF_LTSSM, 0x1000u, &fParfDesc, &fParfMap, &fParf) ||
        !mapRo(SP11_WIFI_ECAM_BASE, SP11_WIFI_ECAM_SIZE, &fEcamDesc, &fEcamMap, &fEcam)) {
        IOLog(WIFI_LOG "failed to map PCIe4 GCC/PARF/ECAM windows\n");
        return false;
    }

    uint64_t gcc_base = SP11_GCC_PCIE4_GDSC & ~0xFFFULL;
    struct sp11_wifi_gates g = {
        *reinterpret_cast<volatile const uint32_t *>(fGcc + (SP11_GCC_PCIE4_GDSC - gcc_base)),
        *reinterpret_cast<volatile const uint32_t *>(fGcc + (SP11_GCC_PCIE4_PHY_GDSC - gcc_base)),
        *reinterpret_cast<volatile const uint32_t *>(fGcc + (SP11_WIFI_GCC_CFG_AHB_CLK - gcc_base)),
        *reinterpret_cast<volatile const uint32_t *>(fGcc + (SP11_WIFI_GCC_SLV_AXI_CLK - gcc_base)),
        *reinterpret_cast<volatile const uint32_t *>(fParf + (SP11_PCIE4_PARF_LTSSM & 0xFFFu)),
    };
    int rc = sp11_wcn7850_check_gates(&g);
    if (rc != SP11_WIFI_OK) {
        IOLog(WIFI_LOG "PCIe4 gate/link check refused rc=%d ltssm=0x%08x\n", rc, g.parf_ltssm);
        return false;
    }

    /* Bus 1 dev 0 fn 0 endpoint config at ECAM + 0x100000. */
    uint32_t id_word = *reinterpret_cast<volatile const uint32_t *>(fEcam + 0x100000u);
    uint32_t b0_lo = *reinterpret_cast<volatile const uint32_t *>(fEcam + 0x100010u);
    uint32_t b0_hi = ((b0_lo & 0x6u) == 0x4u)
                         ? *reinterpret_cast<volatile const uint32_t *>(fEcam + 0x100014u)
                         : 0u;
    uint64_t bar0 = ((uint64_t)b0_hi << 32) | (uint64_t)(b0_lo & ~0xFu);
    if (!bar0) bar0 = SP11_WIFI_BAR0_BASE;

    if (!mapRo(bar0, 0x4000u, &fBarDesc, &fBarMap, &fBar))
        return false;

    uint32_t bhi_off = *reinterpret_cast<volatile const uint32_t *>(fBar + SP11_WIFI_MHI_BHIOFF);
    uint32_t ee = (bhi_off > 0u && bhi_off < 0x1000u)
                      ? *reinterpret_cast<volatile const uint32_t *>(fBar + bhi_off + SP11_WIFI_BHI_EXECENV_OFF)
                      : 0xFFFFFFFFu;

    rc = sp11_wcn7850_validate_bhi(id_word, bar0, bhi_off, ee, &fBhi);
    if (rc != SP11_WIFI_OK) {
        IOLog(WIFI_LOG "WCN7850 BHI probe refused rc=%d id=0x%08x bar0=0x%llx bhi=0x%x ee=0x%x\n",
              rc, id_word, static_cast<unsigned long long>(bar0), bhi_off, ee);
        return false;
    }

    IOLog(WIFI_LOG "WCN7850 PCIe4 online (%04x:%04x bar0=0x%llx bhi=0x%x ee=%u)\n",
          fBhi.vid, fBhi.did, static_cast<unsigned long long>(fBhi.bar0_phys),
          fBhi.bhi_off, fBhi.exec_env);
    registerService();
    return true;
}

void SP11WifiController::stop(IOService *provider) { IOService::stop(provider); }

void SP11WifiController::free()
{
    if (fBarMap) { fBarMap->release(); fBarMap = nullptr; }
    if (fBarDesc) { fBarDesc->release(); fBarDesc = nullptr; }
    if (fEcamMap) { fEcamMap->release(); fEcamMap = nullptr; }
    if (fEcamDesc) { fEcamDesc->release(); fEcamDesc = nullptr; }
    if (fParfMap) { fParfMap->release(); fParfMap = nullptr; }
    if (fParfDesc) { fParfDesc->release(); fParfDesc = nullptr; }
    if (fGccMap) { fGccMap->release(); fGccMap = nullptr; }
    if (fGccDesc) { fGccDesc->release(); fGccDesc = nullptr; }
    IOService::free();
}

extern "C" {
int sp11_wifi_service_attach(void)
{
    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-wifi", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) return -1;
    SP11WifiController *w = OSTypeAlloc(SP11WifiController);
    if (!w || !w->init() || !w->attach(platform)) {
        if (w) w->release();
        return -1;
    }
    if (!w->start(platform)) {
        w->detach(platform);
        w->release();
        return -1;
    }
    w->release();
    return 1;
}
}  // extern "C"
