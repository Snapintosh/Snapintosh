/* SPDX-License-Identifier: MIT */
/* ADRENO_KCMD_IB kext core. Contract, policy and the list of what is deliberately not enforced: adreno-ib-command.h.
 * Every table comes from generated headers: AdrenoA8xxRegs.h (Mesa XML: registers, fields, enums, PM4 headers)
 * and adreno-ib-tables.h (q1n1: CP_PROTECT ranges). No register number is typed here. */
#define A8XX_REGS_TABLES 1
#include "../gpu/adreno-kext/include/AdrenoA8xxRegs.h"
#include "adreno-ib-command.h"
#if SNAP_ADRENO_A7XX
#include "adreno-a7xx-protect-tables.h"
#define ADRENO_IB_FIREWALL_PROTECT               adreno_a7xx_protect
#define ADRENO_IB_FIREWALL_PROTECT_COUNT         ADRENO_A7XX_PROTECT_COUNT
#define ADRENO_IB_FIREWALL_PROTECT_LAST_SPAN_INF ADRENO_A7XX_PROTECT_LAST_SPAN_INF
#define ADRENO_IB_FIREWALL_PROTECT_REG(w)        ADRENO_A7XX_PROTECT_REG(w)
#define ADRENO_IB_FIREWALL_PROTECT_LEN(w)        ADRENO_A7XX_PROTECT_LEN(w)
#define ADRENO_IB_FIREWALL_KNOWN_OFFSETS         930u
#define ADRENO_IB_FIREWALL_KNOWN_PROTECTED       0u
#else
#include "adreno-ib-tables.h"
#define ADRENO_IB_FIREWALL_PROTECT               adreno_ib_protect
#define ADRENO_IB_FIREWALL_PROTECT_COUNT         ADRENO_IB_PROTECT_COUNT
#define ADRENO_IB_FIREWALL_PROTECT_LAST_SPAN_INF ADRENO_IB_PROTECT_LAST_SPAN_INF
#define ADRENO_IB_FIREWALL_PROTECT_REG(w)        ADRENO_IB_PROTECT_REG(w)
#define ADRENO_IB_FIREWALL_PROTECT_LEN(w)        ADRENO_IB_PROTECT_LEN(w)
#define ADRENO_IB_FIREWALL_KNOWN_OFFSETS         ADRENO_IB_KNOWN_OFFSETS
#define ADRENO_IB_FIREWALL_KNOWN_PROTECTED       ADRENO_IB_KNOWN_PROTECTED
#endif

#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "the kernel-command wire format is little endian and relocation records are read in place"
#endif

#define NONE ADRENO_IB_RELOC_NO_HI
#define KIND(k) (1u << (k))
#define READ_KINDS (KIND(ADRENO_IB_RELOC_RESOURCE) | KIND(ADRENO_IB_RELOC_PACKAGE) | KIND(ADRENO_IB_RELOC_ZERO))
#define RING_LIMIT ADRENO_RING_DWORDS(ADRENO_RING_BUFSZ)

#include "adreno-ib-command/stage_relocate.c"
#include "adreno-ib-command/validate.c"
#include "adreno-ib-command/submit.c"
