/* SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
#ifndef SNAP_NATIVE_PAUTH_BATCH
#define SNAP_NATIVE_PAUTH_BATCH 0
#endif

/* Physical AArch64 helper for a 47-bit lower address regime. This is a
 * signing/authentication primitive, not a guest key-selection policy.
 * No host key material is written to the result. The input must be a canonical
 * lower pointer, with a top-byte tag only when TBI applies to its key class.
 * Only the signature just produced here is authenticated: malformed
 * authentication can raise FPAC at EL2. */
struct pauth_native_request {
    uint64_t pointer,modifier,key_lo,key_hi,key,tbi,tbid;
};
struct pauth_native_result { uint64_t signed_pointer,authenticated,restored; };
int pauth_native_user(const struct pauth_native_request *,struct pauth_native_result *);
/* Sign arbitrary bits under the same47-bit PAC composition. Never execute
 * AUT: noncanonical inputs may intentionally produce unauthenticatable values.
 * authenticated is zero; signed_pointer is usable only after restored==15
 * and a zero return. This does not alter guest key-selection policy. */
int pauth_native_sign_user(const struct pauth_native_request *,struct pauth_native_result *);

/* Batch form of the same round-trip. The caller has already range-checked and
 * copied up to 64 pauth_batch_entry records. IA and DA keys are installed once
 * for the whole batch, and TCR/SCTLR/TLBI are changed/restored once rather
 * than once per record. */
struct pauth_native_batch_request {
    const void *entries;
    uint64_t count;
    uint64_t *output;
    uint64_t ia_lo,ia_hi,da_lo,da_hi;
    uint64_t tbi,tbid;
};
struct pauth_native_batch_result {
    uint64_t restored,signed_count;
};
_Static_assert(sizeof(struct pauth_native_batch_request)==72 &&
               sizeof(struct pauth_native_batch_result)==16,
               "native PAuth batch ABI");
#define PAUTH_NATIVE_BATCH_RESTORED UINT64_C(0x7f)
#if SNAP_NATIVE_PAUTH_BATCH
int pauth_native_batch_user(const struct pauth_native_batch_request *,
                            struct pauth_native_batch_result *);
#endif
