/* SPDX-License-Identifier: MIT */
/*
 * Surface Pro 11 Samsung NVMe (PCIe6a) transport adapter for UniXNU's
 * ShengUfs + NativeRamBlock + VerifiedRoot source storage runtime.
 *
 * Safety invariant:
 *   All writes are hard-fenced exclusively to GPT Entry #6 ("userdata",
 *   LBA 1722257408..1997883391). GPT Entries #1..#5 (EFI, MSR, Windows 11,
 *   WinRE, and Snapintosh macOS) are strictly protected and unwritable.
 */
#ifndef SP11_NVME_ROOT_TRANSPORT_H
#define SP11_NVME_ROOT_TRANSPORT_H

#include <IOKit/IOReturn.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Initialize PCIe6a NVMe, parse 512 B GPT, and lock write fence to Entry #6. */
bool sp11NvmeRootStart(const char **why);

/* Return Entry #6 ("userdata") bounds in 4096-byte logical blocks. */
bool sp11NvmeRootRange(uint64_t *first4k, uint64_t *last4k, const char **why);

/* Read `blocks4k` 4096-byte blocks starting at 4 KiB LBA `lba4k` on LUN 0. */
IOReturn sp11NvmeRootRead4k(uint8_t lun, uint64_t lba4k, uint32_t blocks4k, void *dst);

/* Write `blocks4k` 4096-byte blocks inside Entry #6 (FUA flushes immediately). */
IOReturn sp11NvmeRootWrite4k(uint8_t lun, uint64_t lba4k, uint32_t blocks4k, const void *src, bool fua);

/* Flush NVMe volatile write cache to non-volatile media. */
IOReturn sp11NvmeRootSyncCache(void);

/* Re-verify 512 B Primary GPT header & entry array CRC32s (0 = unchanged). */
unsigned sp11NvmeRootGptCheck(void);

#ifdef __cplusplus
}
#endif

#endif /* SP11_NVME_ROOT_TRANSPORT_H */
