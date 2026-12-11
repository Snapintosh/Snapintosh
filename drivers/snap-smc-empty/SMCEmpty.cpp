/* SPDX-License-Identifier: MIT */
#include <IOKit/IOService.h>
#include <IOKit/IOUserClient.h>
#include "SMCEmpty.h"

class AppleSMCUserClient : public IOUserClient {
    OSDeclareDefaultStructors(AppleSMCUserClient)
public:
    bool initWithTask(task_t task, void *securityID, UInt32 type, OSDictionary *properties) override;
    IOReturn externalMethod(uint32_t selector, IOExternalMethodArguments *arguments,
                            IOExternalMethodDispatch *dispatch=nullptr, OSObject *target=nullptr,
                            void *reference=nullptr) override;
};

class AppleSMC : public IOService {
    OSDeclareDefaultStructors(AppleSMC)
public:
    bool start(IOService *provider) override;
    IOReturn newUserClient(task_t task, void *securityID, UInt32 type, OSDictionary *properties,
                           IOUserClient **handler) override;
};

OSDefineMetaClassAndStructors(AppleSMC, IOService)
OSDefineMetaClassAndStructors(AppleSMCUserClient, IOUserClient)

bool AppleSMCUserClient::initWithTask(task_t task,void *securityID,UInt32 type,OSDictionary *properties)
{
    return !type && IOUserClient::initWithTask(task,securityID,type,properties);
}

IOReturn AppleSMCUserClient::externalMethod(uint32_t selector,IOExternalMethodArguments *arguments,
                                            IOExternalMethodDispatch *,OSObject *,void *)
{
    if(!arguments || !snap_smc_empty_reply(selector,arguments->structureInput,
                                           arguments->structureInputSize,arguments->structureOutput,
                                           &arguments->structureOutputSize))
        return kIOReturnBadArgument;
    return kIOReturnSuccess;
}

bool AppleSMC::start(IOService *provider)
{
    if(!IOService::start(provider))return false;
    setProperty("SnapintoshEmptySMC", true);
    registerService();
    return true;
}

IOReturn AppleSMC::newUserClient(task_t task,void *securityID,UInt32 type,OSDictionary *properties,
                                 IOUserClient **handler)
{
    if(!handler || type)return kIOReturnBadArgument;
    *handler=nullptr;
    AppleSMCUserClient *client=OSTypeAlloc(AppleSMCUserClient);
    if(!client)return kIOReturnNoMemory;
    bool ready=client->initWithTask(task,securityID,type,properties) &&
               client->attach(this) && client->start(this);
    if(!ready) {client->release();return kIOReturnError;}
    *handler=client;
    return kIOReturnSuccess;
}
