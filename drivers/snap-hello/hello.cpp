/* SPDX-License-Identifier: MIT */
#include <IOKit/IOService.h>
#include <IOKit/IOLib.h>
#include <libkern/libkern.h>

#ifndef SNAPHELLO_BUILD
#define SNAPHELLO_BUILD "dev"
#endif

/*
 * The one line that proves a code-bearing AuxKC kext ran in the guest
 * kernel. The film search string is the prefix up to "OK". The kernel's own
 * KextLog lines reach the panel through printf (OBSERVED, boot 37); that
 * IOLog reaches it too is not shown for a third-party kext (UNKNOWN), so the
 * line is also printed with printf and tagged to tell the two apart.
 */
class SnapHello : public IOService {
    OSDeclareDefaultStructors(SnapHello)
public:
    bool start(IOService *provider) override {
        if (!IOService::start(provider)) return false;
        IOLog("SNAPHELLO: start OK %s\n", SNAPHELLO_BUILD);
        printf("SNAPHELLO: start OK %s (printf)\n", SNAPHELLO_BUILD);
        registerService();
        return true;
    }
};
OSDefineMetaClassAndStructors(SnapHello, IOService)
