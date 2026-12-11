/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "../drivers/snap-smc-empty/SMCEmpty.h"

int main(void)
{
    uint8_t input[SNAP_SMC_STRUCT_SIZE]={0};
    uint8_t output[SNAP_SMC_STRUCT_SIZE];
    uint32_t output_size=sizeof output;
    memset(output,0xa5,sizeof output);
    assert(snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,input,sizeof input,output,&output_size));
    assert(output_size==SNAP_SMC_STRUCT_SIZE);
    assert(output[SNAP_SMC_RESULT_OFFSET]==SNAP_SMC_NO_MORE_KEYS);
    for(unsigned i=0;i<sizeof output;i++)
        if(i!=SNAP_SMC_RESULT_OFFSET)assert(output[i]==0);

    output_size=sizeof output;
    assert(!snap_smc_empty_reply(0,input,sizeof input,output,&output_size));
    assert(!snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,0,sizeof input,output,&output_size));
    assert(!snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,input,sizeof input-1,output,&output_size));
    assert(!snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,input,sizeof input,0,&output_size));
    output_size=sizeof output-1;
    assert(!snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,input,sizeof input,output,&output_size));
    assert(!snap_smc_empty_reply(SNAP_SMC_METHOD_KEY,input,sizeof input,output,0));
    puts("PASS: SnapSMCEmpty selector, structure bounds and end-of-keys response");
    return 0;
}
