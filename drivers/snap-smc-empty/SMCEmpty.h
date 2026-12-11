/* SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
#include <string.h>

#define SNAP_SMC_STRUCT_SIZE 168u
#define SNAP_SMC_RESULT_OFFSET 0x28u
#define SNAP_SMC_NO_MORE_KEYS 0xb8u
#define SNAP_SMC_METHOD_KEY 2u

static inline int snap_smc_empty_reply(uint32_t selector,const void *input,uint32_t input_size,
                                       void *output,uint32_t *output_size)
{
    if(selector!=SNAP_SMC_METHOD_KEY || !input || input_size!=SNAP_SMC_STRUCT_SIZE ||
       !output || !output_size || *output_size<SNAP_SMC_STRUCT_SIZE)
        return 0;
    memset(output,0,SNAP_SMC_STRUCT_SIZE);
    ((uint8_t *)output)[SNAP_SMC_RESULT_OFFSET]=SNAP_SMC_NO_MORE_KEYS;
    *output_size=SNAP_SMC_STRUCT_SIZE;
    return 1;
}
