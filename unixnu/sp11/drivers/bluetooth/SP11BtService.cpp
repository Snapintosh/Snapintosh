/* SPDX-License-Identifier: MIT */
/*
 * Pure-MIT Surface Pro 11 WCN7850 Bluetooth 5.4 static XNU kernel archive.
 *
 * Opt-in only: dormant unless boot-arg `sp11-bt=1` is passed.
 * Probes GENI UART14 (0x00A98000, QUP1 SE6, SPI 806), GCC vote/halt registers,
 * and TLMM BT_EN (116) / WCN_SW_EN (214), and selects verified 3.2 Mbaud (51.2 MHz)
 * or 3.0 Mbaud (48 MHz) baud plan cleanly without GPL dependencies.
 */
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <IOKit/IOPlatformExpert.h>
#include <IOKit/IOService.h>
#include <pexpert/pexpert.h>

extern "C" {
#include "sp11_bt_uart14.h"
#include "sp11_hw_map.h"
int sp11_bt_tty_register(uint32_t source_clk_hz);
void sp11_bt_tty_unregister(void);
}

#define BT_LOG "SP11BtUart14: "

class SP11BtController : public IOService {
    OSDeclareDefaultStructors(SP11BtController)

public:
    bool start(IOService *provider) override;
    void stop(IOService *provider) override;
    void free() override;

private:
    static bool mapRoPage(uint64_t pa, IOMemoryDescriptor **d, IOMemoryMap **m, volatile uint8_t **v);

    IOMemoryDescriptor *fUartDesc = nullptr, *fVoteDesc = nullptr, *fHaltDesc = nullptr;
    IOMemoryDescriptor *fBtEnDesc = nullptr, *fWcnEnDesc = nullptr;
    IOMemoryMap *fUartMap = nullptr, *fVoteMap = nullptr, *fHaltMap = nullptr;
    IOMemoryMap *fBtEnMap = nullptr, *fWcnEnMap = nullptr;
    volatile uint8_t *fUart = nullptr, *fVote = nullptr, *fHalt = nullptr;
    volatile uint8_t *fBtEn = nullptr, *fWcnEn = nullptr;
    struct sp11_bt_baud_plan fBaud;
    struct sp11_bt_h4_parser fH4;
};

OSDefineMetaClassAndStructors(SP11BtController, IOService)

bool SP11BtController::mapRoPage(uint64_t pa, IOMemoryDescriptor **d, IOMemoryMap **m, volatile uint8_t **v)
{
    *d = IOMemoryDescriptor::withPhysicalAddress((IOPhysicalAddress)(pa & ~0xFFFULL), 0x1000u, kIODirectionIn);
    if (!*d) return false;
    *m = (*d)->map(kIOMapInhibitCache);
    if (!*m) return false;
    *v = reinterpret_cast<volatile uint8_t *>((*m)->getVirtualAddress());
    return *v != nullptr;
}

bool SP11BtController::start(IOService *provider)
{
    if (!IOService::start(provider))
        return false;

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-bt", &enabled, sizeof(enabled)) || enabled != 1u)
        return false;

    uint64_t vote_pa  = SP11_GCC_BASE + SP11_BT_GCC_VOTE_OFF;
    uint64_t halt_pa  = SP11_GCC_BASE + SP11_BT_GCC_HALT_OFF;
    uint64_t bten_pa  = SP11_TLMM_BASE + (uint64_t)SP11_GPIO_BT_EN * 0x1000u + 4u;
    uint64_t wcnen_pa = SP11_TLMM_BASE + (uint64_t)SP11_GPIO_WCN_SW_EN * 0x1000u + 4u;

    if (!mapRoPage(SP11_BT_UART14_BASE, &fUartDesc, &fUartMap, &fUart) ||
        !mapRoPage(vote_pa, &fVoteDesc, &fVoteMap, &fVote) ||
        !mapRoPage(halt_pa, &fHaltDesc, &fHaltMap, &fHalt) ||
        !mapRoPage(bten_pa, &fBtEnDesc, &fBtEnMap, &fBtEn) ||
        !mapRoPage(wcnen_pa, &fWcnEnDesc, &fWcnEnMap, &fWcnEn)) {
        IOLog(BT_LOG "failed to map UART14 / GCC / TLMM pages\n");
        return false;
    }

    struct sp11_bt_hw_check hw = {
        *reinterpret_cast<volatile const uint32_t *>(fUart + SP11_BT_GENI_FW_REV_RO),
        *reinterpret_cast<volatile const uint32_t *>(fVote + (vote_pa & 0xFFFu)),
        *reinterpret_cast<volatile const uint32_t *>(fHalt + (halt_pa & 0xFFFu)),
        *reinterpret_cast<volatile const uint32_t *>(fBtEn + (bten_pa & 0xFFFu)),
        *reinterpret_cast<volatile const uint32_t *>(fWcnEn + (wcnen_pa & 0xFFFu)),
    };
    int rc = sp11_bt_check_hw_ready(&hw);
    if (rc != SP11_BT_OK) {
        IOLog(BT_LOG "UART14 hardware readiness refused rc=%d fw=0x%08x vote=0x%08x halt=0x%08x\n",
              rc, hw.geni_fw_rev, hw.gcc_vote_reg, hw.gcc_halt_reg);
        return false;
    }

    unsigned use_3m0 = 0;
    PE_parse_boot_argn("sp11-bt-3m0", &use_3m0, sizeof(use_3m0));
    uint32_t target_baud = use_3m0 ? SP11_BT_FAST_BAUD_3M0 : SP11_BT_FAST_BAUD_3M2;
    uint32_t src_clk = use_3m0 ? SP11_BT_SRC_CLK_3M0_HZ : SP11_BT_SRC_CLK_3M2_HZ;
    if (sp11_bt_select_baud(target_baud, src_clk, &fBaud) != SP11_BT_OK)
        return false;

    sp11_bt_h4_init(&fH4);
    (void)sp11_bt_tty_register(src_clk);
    IOLog(BT_LOG "WCN7850 UART14 ready (fw=0x%08x baud=%u src=%uHz div=%u code=0x%02x)\n",
          hw.geni_fw_rev, fBaud.target_baud, fBaud.source_clk_hz, fBaud.geni_div, fBaud.qca_baud_code);
    registerService();
    return true;
}

void SP11BtController::stop(IOService *provider)
{
    sp11_bt_tty_unregister();
    IOService::stop(provider);
}

void SP11BtController::free()
{
    if (fWcnEnMap) { fWcnEnMap->release(); fWcnEnMap = nullptr; }
    if (fWcnEnDesc) { fWcnEnDesc->release(); fWcnEnDesc = nullptr; }
    if (fBtEnMap) { fBtEnMap->release(); fBtEnMap = nullptr; }
    if (fBtEnDesc) { fBtEnDesc->release(); fBtEnDesc = nullptr; }
    if (fHaltMap) { fHaltMap->release(); fHaltMap = nullptr; }
    if (fHaltDesc) { fHaltDesc->release(); fHaltDesc = nullptr; }
    if (fVoteMap) { fVoteMap->release(); fVoteMap = nullptr; }
    if (fVoteDesc) { fVoteDesc->release(); fVoteDesc = nullptr; }
    if (fUartMap) { fUartMap->release(); fUartMap = nullptr; }
    if (fUartDesc) { fUartDesc->release(); fUartDesc = nullptr; }
    IOService::free();
}

extern "C" {
int sp11_bt_service_attach(void)
{
    unsigned tty_only = 0;
    if (PE_parse_boot_argn("sp11-bt-tty", &tty_only, sizeof(tty_only)) && tty_only == 1u)
        (void)sp11_bt_tty_register(SP11_BT_SRC_CLK_3M2_HZ);

    unsigned enabled = 0;
    if (!PE_parse_boot_argn("sp11-bt", &enabled, sizeof(enabled)) || enabled != 1u)
        return 0;
    IOPlatformExpert *platform = IOService::getPlatform();
    if (!platform) return -1;
    SP11BtController *b = OSTypeAlloc(SP11BtController);
    if (!b || !b->init() || !b->attach(platform)) {
        if (b) b->release();
        return -1;
    }
    if (!b->start(platform)) {
        b->detach(platform);
        b->release();
        return -1;
    }
    b->release();
    return 1;
}
}  // extern "C"
