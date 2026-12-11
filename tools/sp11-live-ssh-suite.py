#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run a bounded userspace profiling suite through an SP11 guest's SSH."""
from __future__ import annotations

import argparse
import datetime as dt
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time


GUEST_SCRIPT = r'''
set -eu
label=$1
minutes=$2
base="$HOME/Library/Caches/snapintosh-live-suite"
out="$base/$label"
rm -rf "$out"
mkdir -p "$out/crashes"
printf '%s\n' "$out" > "$out/REMOTE_PATH"
exec > >(tee "$out/transcript.txt") 2>&1
touch "$out/STARTED"

stamp() { date '+%Y-%m-%dT%H:%M:%S%z'; }
seconds() { perl -MTime::HiRes=time -e 'printf "%.3f\n", time'; }
wait_for_console() {
    for _ in $(seq 1 240); do
        console_user=$(stat -f '%Su' /dev/console 2>/dev/null || true)
        [ -n "$console_user" ] && [ "$console_user" != root ] &&
            [ "$console_user" != loginwindow ] && return 0
        sleep 1
    done
    return 1
}
quit_owned_app() {
    process=$1
    for pid in $(pgrep -x "$process" 2>/dev/null || true); do
        owner=$(ps -o user= -p "$pid" 2>/dev/null | tr -d ' ' || true)
        [ "$owner" = "$USER" ] || continue
        kill "$pid" 2>/dev/null || true
    done
    for _ in $(seq 1 100); do
        pgrep -x "$process" >/dev/null 2>&1 || return 0
        sleep 0.05
    done
    return 0
}
capture_log() {
    output=$1
    window=$2
    log show --last "$window" --style compact \
        --predicate '(process == "PerfPowerServices" AND (eventMessage CONTAINS[c] "error" OR eventMessage CONTAINS[c] "fail" OR eventMessage CONTAINS[c] "could not")) OR (eventMessage CONTAINS[c] "IOGPU") OR ((process == "WindowServer" OR process == "iconservicesagent") AND (eventMessage CONTAINS[c] "error" OR eventMessage CONTAINS[c] "fail"))' \
        >"$output" 2>&1 &
    log_pid=$!
    for _ in $(seq 1 20); do
        if ! kill -0 "$log_pid" 2>/dev/null; then
            wait "$log_pid" || true
            return 0
        fi
        sleep 1
    done
    printf 'log show exceeded 20 seconds; partial output retained\n' >>"$output"
    kill "$log_pid" 2>/dev/null || true
    wait "$log_pid" 2>/dev/null || true
}
snapshot() {
    label=$1
    printf '=== SNAPSHOT %s %s ===\n' "$label" "$(stamp)"
    uptime
    sysctl -n hw.ncpu hw.memsize machdep.cpu.brand_string 2>/dev/null || true
    vm_stat 2>/dev/null || true
    netstat -ib 2>/dev/null | grep -E '^(Name|en1)' || true
    iostat -d 1 2 2>/dev/null || true
    ps -axo pid=,ppid=,%cpu=,time=,rss=,state=,command= -r | head -n 25
}
measure_open() {
    app=$1
    process=$2
    tag=$3
    was_running=0
    case "$tag" in
        *-first)
            pgrep -nx "$process" >/dev/null 2>&1 && was_running=1
            quit_owned_app "$process"
            ;;
    esac
    printf '=== OPEN %s %s %s ===\n' "$app" "$tag" "$(stamp)"
    before=$(seconds)
    open_rc=0
    open -a "$app" || open_rc=$?
    after_open=$(seconds)
    pid=
    for _ in $(seq 1 800); do
        pid=$(pgrep -nx "$process" 2>/dev/null || true)
        [ -n "$pid" ] && break
        sleep 0.025
    done
    after_seen=$(seconds)
    perl -e 'printf "open_call_seconds=%.3f\nprocess_seen_seconds=%.3f\n",
        $ARGV[1]-$ARGV[0], $ARGV[2]-$ARGV[0]' \
        "$before" "$after_open" "$after_seen"
    printf 'pid=%s was_running=%s open_rc=%s\n' "$pid" "$was_running" "$open_rc"
    [ -n "$pid" ] || return
    ps -p "$pid" -o pid=,ppid=,%cpu=,time=,rss=,state=,command=
    sample "$pid" 6 -file "$out/${tag}.sample" >/dev/null 2>&1 || true
}

caffeinate -dimsu &
caffeine=$!
trap 'kill "$caffeine" 2>/dev/null || true; touch "$out/EXITED"' EXIT

printf 'SNAPINTOSH_SSH_SUITE_START %s\n' "$(stamp)"
if ! wait_for_console; then
    echo 'console login did not become ready'
    exit 70
fi
hostname
sw_vers
snapshot initial

jsc=/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc
if [ -x "$jsc" ]; then
    "$jsc" -e 'print(1+2)' >"$out/jsc.txt" 2>&1
    printf 'JSC_RC=%s\n' "$?"
    cat "$out/jsc.txt"
fi
ping -c 5 1.1.1.1 >"$out/ping-initial.txt" 2>&1 || true
curl -sS -o /dev/null \
    -w 'HTTPS=%{http_code} CONNECT=%{time_connect} TTFB=%{time_starttransfer} TOTAL=%{time_total}\n' \
    https://example.com >"$out/https-initial.txt" 2>&1 || true
cat "$out/ping-initial.txt"
cat "$out/https-initial.txt"

measure_open 'System Settings' 'System Settings' system-settings-first
measure_open 'System Settings' 'System Settings' system-settings-second
measure_open Safari Safari safari-first
measure_open Safari Safari safari-second
measure_open Calculator Calculator calculator-first
snapshot after-launches

for process in iconservicesagent corespotlightd WindowServer; do
    pid=$(pgrep -nx "$process" 2>/dev/null || true)
    [ -n "$pid" ] || continue
    sample "$pid" 4 -file "$out/$process.sample" >/dev/null 2>&1 || true
done
ps -M -p "$(pgrep -nx PerfPowerServices 2>/dev/null || echo 1)" \
    >"$out/perfpower-threads.txt" 2>&1 || true
capture_log "$out/log-start.txt" 5m

periods=$minutes
for period in $(seq 1 "$periods"); do
    printf '=== PERIODIC %s %s ===\n' "$period" "$(stamp)"
    uptime
    ps -axo pid=,%cpu=,time=,rss=,state=,command= -r | head -n 15
    vm_stat 2>/dev/null | head -n 8
    ping -c 1 -W 2000 1.1.1.1 2>&1 | tail -n 3
    sleep 60
done

snapshot final
measure_open 'System Settings' 'System Settings' system-settings-late
measure_open Safari Safari safari-late
ping -c 10 1.1.1.1 >"$out/ping-final.txt" 2>&1 || true
curl -sS -o /dev/null \
    -w 'HTTPS=%{http_code} CONNECT=%{time_connect} TTFB=%{time_starttransfer} TOTAL=%{time_total}\n' \
    https://example.com >"$out/https-final.txt" 2>&1 || true
find /Library/Logs/DiagnosticReports "$HOME/Library/Logs/DiagnosticReports" \
    -maxdepth 1 -type f -mmin -$((minutes + 10)) -print 2>/dev/null |
    while read -r report; do cp "$report" "$out/crashes/" 2>/dev/null || true; done
capture_log "$out/log-final.txt" $((minutes + 10))m
sync
printf 'SNAPINTOSH_SSH_SUITE_END %s\n' "$(stamp)"
touch "$out/COMPLETE"
'''


def ssh_args(args: argparse.Namespace) -> list[str]:
    return [
        "ssh",
        "-i",
        str(args.key),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "StrictHostKeyChecking=accept-new",
        f"{args.user}@{args.host}",
    ]


def run_checked(command: list[str], *, cwd: Path | None = None) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def remote_path(label: str) -> str:
    return f"~/Library/Caches/snapintosh-live-suite/{label}"


def remote_script_path(label: str) -> str:
    return f"~/Library/Caches/snapintosh-live-suite/runners/{label}.sh"


def remote_upload_runner(args: argparse.Namespace) -> None:
    destination = remote_script_path(args.label)
    command = (
        f'mkdir -p "$HOME/Library/Caches/snapintosh-live-suite/runners" '
        f'"$HOME/Library/Caches/snapintosh-live-suite/{args.label}" && '
        f'cat > "$HOME/Library/Caches/snapintosh-live-suite/runners/{args.label}.sh" && '
        f'chmod 700 "$HOME/Library/Caches/snapintosh-live-suite/runners/{args.label}.sh"'
    )
    subprocess.run(
        [*ssh_args(args), "/bin/bash", "-c", command],
        input=GUEST_SCRIPT.encode(),
        check=True,
    )


def remote_start_runner(args: argparse.Namespace) -> int:
    script = f"$HOME/Library/Caches/snapintosh-live-suite/runners/{args.label}.sh"
    log = f"$HOME/Library/Caches/snapintosh-live-suite/runners/{args.label}.log"
    command = (
        f'nohup /bin/bash "{script}" {shlex.quote(args.label)} {args.minutes} '
        f'>> "{log}" 2>&1 </dev/null & echo $!'
    )
    result = subprocess.run(
        [*ssh_args(args), "/bin/bash", "-c", command],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(result.stdout.strip())


def remote_complete(args: argparse.Namespace) -> bool:
    marker = f"$HOME/Library/Caches/snapintosh-live-suite/{args.label}/COMPLETE"
    result = subprocess.run(
        [*ssh_args(args), "/bin/bash", "-c", f'test -e "{marker}"'],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def copy_bundle(args: argparse.Namespace, label: str, output: Path) -> None:
    destination = output / label
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "scp",
        "-i",
        str(args.key),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-r",
        f"{args.user}@{args.host}:{remote_path(label)}",
        str(destination.parent),
    ]
    run_checked(command)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="guest SSH host or IP")
    parser.add_argument(
        "--user",
        default=os.environ.get("SP11_SSH_USER"),
        required=not bool(os.environ.get("SP11_SSH_USER")),
        help="guest SSH username (or set SP11_SSH_USER)",
    )
    parser.add_argument(
        "--key",
        type=Path,
        default=Path(os.environ["SP11_SSH_KEY"]).expanduser() if os.environ.get("SP11_SSH_KEY") else None,
        required=not bool(os.environ.get("SP11_SSH_KEY")),
        help="path to guest SSH private key (or set SP11_SSH_KEY)",
    )
    parser.add_argument("--minutes", type=int, default=20)
    parser.add_argument("--label", help="remote bundle name; default is a UTC timestamp")
    parser.add_argument("--output", type=Path, default=Path("build/sp11-ssh-suites"))
    parser.add_argument(
        "--recover",
        action="store_true",
        help="only copy an existing --label bundle; no guest commands run",
    )
    args = parser.parse_args()
    if args.minutes < 1:
        parser.error("--minutes must be positive")
    if not args.key.expanduser().is_file():
        parser.error(f"SSH key not found: {args.key}")
    args.key = args.key.expanduser().resolve()
    args.output = args.output.resolve()
    if args.recover and not args.label:
        parser.error("--recover requires --label")
    args.label = args.label or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.label):
        parser.error("--label may contain only letters, digits, dots, underscores and hyphens")
    return args


def main() -> int:
    args = parse_args()
    if args.recover:
        copy_bundle(args, args.label, args.output)
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    transcript = args.output / f"{args.label}.transcript.txt"
    metadata = args.output / f"{args.label}.remote.txt"
    metadata.write_text(remote_path(args.label) + "\n")
    try:
        remote_upload_runner(args)
        pid = remote_start_runner(args)
        (args.output / f"{args.label}.remote-pid.txt").write_text(f"{pid}\n")
    except (subprocess.CalledProcessError, ValueError):
        print(
            "could not upload/start the remote suite; retry or recover its existing label with "
            f"{shlex.quote(sys.argv[0])} --host {shlex.quote(args.host)} "
            f"--key {shlex.quote(str(args.key))} --user {shlex.quote(args.user)} "
            f"--recover --label {shlex.quote(args.label)}",
            file=sys.stderr,
        )
        return 1
    deadline = time.monotonic() + args.minutes * 60 + 600
    while time.monotonic() < deadline:
        if remote_complete(args):
            break
        time.sleep(10)
    else:
        print(
            "remote suite did not complete before the host deadline; recover with "
            f"{shlex.quote(sys.argv[0])} --host {shlex.quote(args.host)} "
            f"--key {shlex.quote(str(args.key))} --user {shlex.quote(args.user)} "
            f"--recover --label {shlex.quote(args.label)}",
            file=sys.stderr,
        )
        return 1
    copy_bundle(args, args.label, args.output)
    remote_transcript = args.output / args.label / "transcript.txt"
    if remote_transcript.exists():
        transcript.write_bytes(remote_transcript.read_bytes())
    print(f"copied {args.label} to {args.output / args.label}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
