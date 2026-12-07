#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Parser and reader of the page of the payload `llink` (the live-link ladder, fork docs/SP11-PAYLOAD-LLINK.md). It turns the film transcription into fields, refuses a page whose
lines are out of their order or contradict each other, and, given what the film shows of a dark panel, reads the stage code from the time between the dark and the restart.

    python3 tools/sp11_llink_parse.py film.txt                      # the transcription (lines that do not start with `PAYLOAD LLINK ` are ignored)
    python3 tools/sp11_llink_parse.py film.txt --partial            # a page that stops (a hang, a dark panel): the lines it has, and the last one
    python3 tools/sp11_llink_parse.py film.txt --json out.json
    python3 tools/sp11_llink_parse.py film.txt --dark-to-restart 52 # seconds from the panel going dark to the first light of the restart

The order is the payload's: U0|U1 lines, SMMU STREAM, SMMU0, WITNESS, then the fix (NEXT SMMU, SMMU FIX), then NEXT ARENA, NEXT RESET, NEXT PROGRAM, NEXT RUN, NEXT NOOP, RS, BEACON, the
port and device lines, VERDICT, then RESET (if R/S was stored) and END (if the payload returned). `--dark-to-restart` reads the code from 30, 45, 60 or 75 s plus the firmware's own
start-up time L, which is UNKNOWN: the windows assume 3 s <= L <= 12 s (INFERRED, never measured on the unit) and a time in no window is said to be in none. Evidence: EXPERIMENTAL; hardware NOT RUN;
nothing here says what a word means for a later stage."""
import argparse
import json
from pathlib import Path
import re
import sys

PREFIX = 'PAYLOAD LLINK '
CODES = ('RS', 'NOOP', 'CONNECTED', 'ENUMERATED')
BASE, STEP, L_MIN, L_MAX = 30, 15, 3, 12
HEX = r'0X[0-9A-F]+'
# (name, regex, optional, repeatable) in the order the payload prints them.
ORDER = (
    ('ID', rf'^U([01]) ID=({HEX}) CAPL=({HEX}) VER=({HEX}) HCS1=({HEX}) HCS2=({HEX}) HCC1=({HEX})$', False, False),
    ('STATE', rf'^U([01]) CMD=({HEX}) STS=({HEX})(?::[A-Z.]+)? DCBAAP=({HEX}) SCRATCH=(\d+) CSZ=(\d+)$', False, False),
    ('PORTS', rf'^U([01]) PORTS P1=({HEX})\S* P2=({HEX})\S*$', False, False),
    ('STREAM', rf'^SMMU STREAM=({HEX}) (?:SMR=(\d+) (TRANS|BYPASS|FAULT) CB=(\d+) NCB=({HEX})|MATCH=NONE)$', False, False),
    ('SMMU0', rf'^SMMU0 GFSR=({HEX})', False, True),
    ('WITNESS', r'^WITNESS PSCI_RESET=(OK|MISSING) ARENA=(\d) PAGES=(\d+) RESET_AFTER_RS=(\d+)\.\.(\d+) S$', True, False),
    ('NEXT_SMMU', r'^NEXT SMMU S2CR(\d) BYPASS AFTER 8 S$', True, False),
    ('FIX', rf'^SMMU FIX=(APPLIED|NONE|STOPPED)(?: S2CR(\d)=({HEX})| RC=(\d+)| WHY=OPEN RC=(\d+))$', True, False),
    ('NEXT_ARENA', rf'^NEXT ARENA (\d) (\w+) ({HEX}) PAGES (\d+) AFTER 3 S$', True, False),
    ('NEXT_RESET', r'^NEXT RESET AFTER 3 S$', True, False),
    ('NEXT_PROGRAM', r'^NEXT PROGRAM AFTER 3 S$', True, False),
    ('NEXT_RUN', r'^NEXT RUN AFTER 8 S$', True, False),
    ('NEXT_NOOP', r'^NEXT NOOP AFTER 2 S$', True, False),
    ('RS', rf'^RS ARENA=(\d) (\w+) STAGE=(\w+)(?: WHY=(\w+))?(?: CC=(\d+))? STS=({HEX})\S* EV=(\d+) PSC=(\d+) SMMU=(SAME|CHANGED|UNREAD)$', True, False),
    ('BEACON', rf'^BEACON GFSR=({HEX})', True, True),
    ('PORT', rf'^(?:PORT P(\d) ({HEX})\S*|NEXT PORT RESET P(\d) AFTER 3 S|NEXT WARM RESET P(\d) AFTER 3 S|PORT P(\d) RESET NOT_ENABLED ({HEX})\S*)$', True, True),
    ('ENUM', r'^(?:NEXT ENUMERATE P(\d) AFTER 3 S|LINK STOPPED=(\w+))$', True, True),
    ('DEV', rf'^DEV P(\d) (?:USB=({HEX}) CLASS=({HEX}) MPS0=(\d+) VID=({HEX}) PID=({HEX})( MAC_GADGET)?|CONNECTED SPEED=(\d+) NO_DESCRIPTOR)$', True, False),
    ('VERDICT', rf'^VERDICT (?:NOOP_OK ARENA=(\d) CODE=(\d) (\w+)|(\w+) STAGE=(\w+)(?: WHY=(\w+))? CODE=(\d)|REFUSED=(\w+)(?: (\w+)=(\S+))?|STOPPED=SMMU_FIX WHY=(\d+))$', False, False),
    ('RESET', r'^RESET CODE=(\d) AFTER=(\d+) S FIX=(\w+) STORES=(\d+) LOADS=(\d+)( STORE_REFUSED)?$', True, False),
    ('RESET_RETURNED', r'^RESET RETURNED$', True, False),
    ('UNDO_FAILED', r'^SMMU UNDO FAILED$', True, False),
    ('END', r'^END (?:HALTED=(YES|NO|UNKNOWN) FIX=(\w+) STORES=(\d+) LOADS=(\d+)( STORE_REFUSED)?|FIX=STOPPED WRITES=(\d+) LOADS=(\d+))$', True, False),
)


class PageError(Exception):
    pass


def lines_of(text):
    return [line[len(PREFIX):].strip() for line in text.splitlines() if line.startswith(PREFIX)]


def classify(line):
    for index, (name, pattern, _, _) in enumerate(ORDER):
        found = re.match(pattern, line)
        if found:
            return index, name, found.groups()
    raise PageError(f'a line that is not the payload\'s: {line!r}')


def parse_page(text, partial=False):
    rows = lines_of(text)
    if not rows:
        raise PageError('no line starts with `PAYLOAD LLINK `')
    out = {'lines': rows}
    by = {}
    last = -1
    for line in rows:
        index, name, groups = classify(line)
        repeat = ORDER[index][3]
        if index < last or (index == last and not repeat):
            raise PageError(f'out of order or repeated: {line!r}')
        last = index
        by.setdefault(name, []).append((line, groups))
    refused_first = bool(by.get('VERDICT')) and by['VERDICT'][0][1][7] is not None and len(by) == 1
    if 'ID' not in by and not refused_first:
        raise PageError('the first line is the identity of the controller (or a refusal before any read)')
    verdict = by.get('VERDICT')
    if not verdict and not partial:
        raise PageError('no VERDICT line: a page that stops is read with --partial')
    if 'NEXT_RUN' in by:
        if 'WITNESS' not in by or by['WITNESS'][0][1][0] != 'OK':
            raise PageError('R/S was announced without a witness')
        if 'FIX' not in by:
            raise PageError('R/S was announced before the SMMU step ended')
        for need in ('NEXT_ARENA', 'NEXT_RESET', 'NEXT_PROGRAM'):
            if need not in by:
                raise PageError(f'R/S was announced without {need}')
    if 'RS' in by and 'NEXT_NOOP' not in by:
        raise PageError('a No Op result without its NEXT line')
    if 'DEV' in by and 'RS' not in by:
        raise PageError('a device without a completed No Op')
    out.update(decode(by))
    out['by'] = {name: [line for line, _ in items] for name, items in by.items()}
    if verdict:
        g = verdict[0][1]
        out['code'] = int(g[1]) if g[1] is not None else int(g[6]) if g[6] is not None else None
        if g[1] is not None and CODES[out['code']] != g[2]:
            raise PageError('the code and its name differ on the VERDICT line')
        if 'RESET' in by:
            if out['code'] is None or int(by['RESET'][0][1][0]) != out['code']:
                raise PageError('the RESET line names another code than the VERDICT')
            if 'NEXT_RUN' not in by:
                raise PageError('a reset without R/S')
        elif 'NEXT_RUN' in by and 'RS' in by and not partial:
            raise PageError('R/S was stored and the page has no RESET line')
        if out['code'] is not None and out['code'] >= 3 and 'DEV' not in by:
            raise PageError('code 3 without a device line')
        if out['code'] is not None and out['code'] < 3 and any(g[1] is not None for _, g in by.get('DEV', [])):
            raise PageError('a device descriptor with a code below 3')
    out['last_line'] = rows[-1]
    return out


def decode(by):
    d = {}
    if 'ID' in by:
        g = by['ID'][0][1]
        d['controller'] = int(g[0])
        d['dwc3_id'] = int(g[1], 16)
    if 'STREAM' in by:
        g = by['STREAM'][0][1]
        d['smmu'] = {'stream': int(g[0], 16), 'entry': int(g[1]) if g[1] else None, 'type': g[2], 'bank': int(g[3]) if g[3] else None}
    if 'FIX' in by:
        g = by['FIX'][0][1]
        d['fix'] = g[0]
        d['s2cr'] = int(g[2], 16) if g[2] else None
    if 'NEXT_ARENA' in by:
        d['arena'] = int(by['NEXT_ARENA'][0][1][0])
    if 'RS' in by:
        g = by['RS'][0][1]
        d['noop'] = {'verdict': g[1], 'stage': g[2], 'why': g[3], 'cc': int(g[4]) if g[4] else None, 'events': int(g[6]), 'psc': int(g[7]), 'smmu': g[8]}
    if 'DEV' in by:
        g = by['DEV'][0][1]
        d['device'] = {'port': int(g[0])}
        if g[1]:
            d['device'].update(usb=int(g[1], 16), cls=int(g[2], 16), mps0=int(g[3]), vid=int(g[4], 16), pid=int(g[5], 16), mac_gadget=bool(g[6]))
    if 'RESET' in by:
        d['reset_after_s'] = int(by['RESET'][0][1][1])
    d['reset_returned'] = 'RESET_RETURNED' in by
    return d


def read_dark(seconds):
    """The code a restart `seconds` after the dark names: windows BASE + STEP * code + [L_MIN, L_MAX]; None when it is in none."""
    for code in range(4):
        if BASE + STEP * code + L_MIN <= seconds <= BASE + STEP * code + L_MAX:
            return code
    return None


def reading(page, dark_to_restart=None):
    said = []
    if page.get('code') is not None:
        said.append(f"page: code {page['code']} ({CODES[page['code']]}), fix {page.get('fix', 'n/a')}")
    elif page['by'].get('VERDICT'):
        said.append('page: ' + page['by']['VERDICT'][0])
    else:
        said.append(f"page stops after: {page['last_line']}")
    if dark_to_restart is not None:
        code = read_dark(dark_to_restart)
        said.append(f'film: restart {dark_to_restart:g} s after the dark: ' + (f'code {code} ({CODES[code]})' if code is not None else
                    f'in no window (30/45/60/75 s plus {L_MIN} to {L_MAX} s): L is not what was assumed, or this is not the payload\'s reset'))
    return said


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('film')
    parser.add_argument('--partial', action='store_true')
    parser.add_argument('--json')
    parser.add_argument('--dark-to-restart', type=float)
    args = parser.parse_args(argv)
    text = sys.stdin.read() if args.film == '-' else Path(args.film).read_text(encoding='utf-8')
    try:
        page = parse_page(text, partial=args.partial)
    except PageError as error:
        print(f'PAGE REFUSED: {error}', file=sys.stderr)
        return 1
    for line in reading(page, args.dark_to_restart):
        print(line)
    if args.json:
        Path(args.json).write_text(json.dumps({k: v for k, v in page.items()}, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
