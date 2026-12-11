# SPDX-License-Identifier: MIT
"""--auxkc: the kmutil-linked AuxKC of the record of rung 18 (docs/SP11-HELLO-KEXT.md; EXPERIMENTAL, host only, hardware NOT RUN).

Rung 18 is rung 14's guest with a code-bearing AuxKC, the SnapHello kext, handed to the guest kernel through the boot handoff (probes/xnuboot.py `aux_collection_linked`: a 16 MiB reservation after the monitor's
data, three handoff words). The collection is linked by the operator's own script (build/auxkc-hello, files/hello-link.sh of the session: the link needs root-owned inputs) and pinned by build/build-auxkc.py, which
writes `<kc>.json`; the loader reads the manifest and refuses a collection whose SHA-256 differs from it. What is added here is the form's gate, as for --isc-image: the option belongs to rung 18's label, box and
profile and to no other record, `--auxkc-sha256` states the collection's SHA-256 so that the command line names what the record approves, and the record names the collection by that digest, its size and its
bundle list, never its path. Whether the kext starts in the guest is UNKNOWN: this module only decides what a build may be given."""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sp11_stick_bundle_chunks as ch  # noqa: E402

REFUSALS = ('AUXKC_REFUSED',)
ch.KNOWN_REFUSALS.update(REFUSALS)
Refused = ch.Refused
MANIFEST_FORMAT = 'snapintosh-auxkc-v1'       # probes/auxkc.py MANIFEST_FORMAT
AUXKC_LABEL = 'M1RUN-ACKPANIC-Z-RUNG18'       # the pinned label of the record that takes --auxkc: LABEL_PREFIX + the profile's mark Z- + the facts' label RUNG18 (23 characters, as rung 14's)
AUXKC_PROFILE, AUXKC_BOX_S = ch.RUNG12_PROFILE, ch.RUNG18_BOX_S
AUXKC_BUNDLE = 'org.snapintosh.driver.SnapHello'
MAX_BYTES = 12 << 20            # the loader's reservation is 16 MiB (probes/xnuboot.py AUXKC_SPAN); a collection near it is not a hello kext
SHA256 = re.compile(r'[0-9a-f]{64}')


def check_args(a, profile, label, box_s):
    """AUXKC_REFUSED unless --auxkc and the record agree: the option, --auxkc-sha256 and the label of rung 18 (the pinned label) go together, and the option has the profile and the box of rung 18's form. Nothing for
    a build that has neither the option nor the label. `label` is the pinned label (m1.pinned_label)."""
    has, digest = bool(getattr(a, 'auxkc', None)), getattr(a, 'auxkc_sha256', None)
    if has != (label == AUXKC_LABEL):
        raise Refused('AUXKC_REFUSED', f'--auxkc is the guest of the record {AUXKC_LABEL} and of no other record, and that record is built with it: this build has the label {label} and ' + ('has' if has else 'has no') + ' --auxkc')
    if bool(digest) != has:
        raise Refused('AUXKC_REFUSED', '--auxkc and --auxkc-sha256 are given together: the command line names the collection that the record approves')
    if has and (profile != AUXKC_PROFILE or box_s != AUXKC_BOX_S):
        raise Refused('AUXKC_REFUSED', f'--auxkc belongs to --guest-profile {AUXKC_PROFILE} with --time-box-s {AUXKC_BOX_S} (rung 18); got {profile} and a box of {box_s}')


def read(a):
    """dict(sha256, bytes, bundles, top) of the collection of build `a`, from its bytes and its pinned manifest (probes/auxkc.py load, build/build-auxkc.py pin): AUXKC_REFUSED unless the file is a regular file
    whose SHA-256 is --auxkc-sha256 and the manifest's, the manifest says exactly the bundle of the hello kext, and the size is below MAX_BYTES. The loader admits the collection again (Mach-O, fixups, the BootKC's
    UUID) when it builds the guest. Nothing is returned for a build without the option."""
    if not getattr(a, 'auxkc', None):
        return None
    path = Path(a.auxkc)
    if not path.is_file() or path.is_symlink():
        raise Refused('AUXKC_REFUSED', '--auxkc is not a regular file')
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if not SHA256.fullmatch(a.auxkc_sha256 or ''):
        raise Refused('AUXKC_REFUSED', '--auxkc-sha256 is not 64 lowercase hex digits')
    if digest != a.auxkc_sha256:
        raise Refused('AUXKC_REFUSED', f'--auxkc is {digest}, not the {a.auxkc_sha256} that --auxkc-sha256 names')
    if not data or len(data) > MAX_BYTES:
        raise Refused('AUXKC_REFUSED', f'--auxkc is {len(data)} bytes: a hello collection is at most {MAX_BYTES}')
    manifest_path = path.with_name(path.name + '.json')
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        raise Refused('AUXKC_REFUSED', f'{manifest_path.name} is missing or not JSON: pin the collection with build/build-auxkc.py pin') from None
    if manifest.get('format') != MANIFEST_FORMAT or manifest.get('sha256') != digest or manifest.get('bytes') != len(data):
        raise Refused('AUXKC_REFUSED', 'the manifest is not this collection\'s (format, SHA-256 or size)')
    if manifest.get('bundles') != [AUXKC_BUNDLE]:
        raise Refused('AUXKC_REFUSED', f'the collection holds {manifest.get("bundles")}; rung 18 is for exactly [{AUXKC_BUNDLE!r}]')
    return dict(sha256=digest, bytes=len(data), bundles=tuple(manifest['bundles']), top=manifest['admission']['top'])
