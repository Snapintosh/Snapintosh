/* SPDX-License-Identifier: MIT */
/* ADRENO_KCMD_IB kext core. Contract, policy and the list of what is deliberately not enforced: adreno-ib-command.h.
 * Every table comes from generated headers: AdrenoA8xxRegs.h / adreno-a7xx-regs.h (Mesa XML: registers, fields,
 * enums, PM4 headers) and adreno-ib-tables.h / adreno-a7xx-protect-tables.h (CP_PROTECT ranges). No register number
 * is typed here. */
#include "adreno-ib-command.h"
#if SNAP_ADRENO_A7XX
#define A7XX_REGS_TABLES 1
#include "adreno-a7xx-regs.h"
#include "adreno-a7xx-protect-tables.h"
typedef struct a7xx_reg_info adreno_ib_reg_info_t;
#define IB_REGS_TABLE                            a7xx_ib_regs
#define IB_REGS_COUNT                            A7XX_REGS_IB_COUNT
#define IB_REG_FLAG_ADDRESS                      A7XX_REG_FLAG_ADDRESS
#define IB_REG_FLAG_WADDRESS                     A7XX_REG_FLAG_WADDRESS
#define IB_REG(x)                                A7XX_REG_##x
#define IB_PKT(x)                                A7XX_PKT_##x
#define IB_DESC(x)                               A7XX_DESC_##x
#define IB_E(x)                                  A7XX_E_##x
#define IB_PKT4_COUNT_MASK                       A7XX_PKT4_COUNT_MASK
#define IB_PKT4_REG_MASK                         A7XX_PKT4_REG_MASK
#define IB_PKT7_COUNT_MASK                       A7XX_PKT7_COUNT_MASK
#define IB_PKT7_OPCODE_MASK                      A7XX_PKT7_OPCODE_MASK
#define ib_pkt4_hdr                              a7xx_pkt4_hdr
#define ib_pkt7_hdr                              a7xx_pkt7_hdr
#define ADRENO_IB_FIREWALL_PROTECT               adreno_a7xx_protect
#define ADRENO_IB_FIREWALL_PROTECT_COUNT         ADRENO_A7XX_PROTECT_COUNT
#define ADRENO_IB_FIREWALL_PROTECT_LAST_SPAN_INF ADRENO_A7XX_PROTECT_LAST_SPAN_INF
#define ADRENO_IB_FIREWALL_PROTECT_REG(w)        ADRENO_A7XX_PROTECT_REG(w)
#define ADRENO_IB_FIREWALL_PROTECT_LEN(w)        ADRENO_A7XX_PROTECT_LEN(w)
#define ADRENO_IB_FIREWALL_KNOWN_OFFSETS         A7XX_REGS_KNOWN_OFFSETS
#define ADRENO_IB_FIREWALL_KNOWN_PROTECTED       0u
#else
#define A8XX_REGS_TABLES 1
#include "../gpu/adreno-kext/include/AdrenoA8xxRegs.h"
#include "adreno-ib-tables.h"
typedef struct a8xx_reg_info adreno_ib_reg_info_t;
#define IB_REGS_TABLE                            a8xx_ib_regs
#define IB_REGS_COUNT                            A8XX_REGS_IB_COUNT
#define IB_REG_FLAG_ADDRESS                      A8XX_REG_FLAG_ADDRESS
#define IB_REG_FLAG_WADDRESS                     A8XX_REG_FLAG_WADDRESS
#define IB_REG(x)                                A8XX_REG_##x
#define IB_PKT(x)                                A8XX_PKT_##x
#define IB_DESC(x)                               A8XX_DESC_##x
#define IB_E(x)                                  A8XX_E_##x
#define IB_PKT4_COUNT_MASK                       A8XX_PKT4_COUNT_MASK
#define IB_PKT4_REG_MASK                         A8XX_PKT4_REG_MASK
#define IB_PKT7_COUNT_MASK                       A8XX_PKT7_COUNT_MASK
#define IB_PKT7_OPCODE_MASK                      A8XX_PKT7_OPCODE_MASK
#define ib_pkt4_hdr                              a8xx_pkt4_hdr
#define ib_pkt7_hdr                              a8xx_pkt7_hdr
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
