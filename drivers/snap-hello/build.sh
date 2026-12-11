#!/bin/bash
# SPDX-License-Identifier: MIT
# Build SnapHello.kext (arm64e) with a kmod_info, as kmutil requires.
set -eu
cd "$(dirname "$0")"
mkdir -p SnapHello.kext/Contents/MacOS
# The build id the kext logs: the source commit unless SNAPHELLO_BUILD is set; a tag of [A-Za-z0-9._-] only.
BUILD=${SNAPHELLO_BUILD:-$(git rev-parse --short=8 HEAD 2>/dev/null || echo dev)}
case $BUILD in *[!A-Za-z0-9._-]*|'') echo "SNAPHELLO_BUILD must be [A-Za-z0-9._-]+" >&2; exit 2;; esac
SDK=$(xcrun --show-sdk-path); KH=$SDK/System/Library/Frameworks/Kernel.framework/Headers
COMMON="-target arm64e-apple-macos27.0 -isysroot $SDK -mkernel -nostdinc -I$KH -DKERNEL -DAPPLE -DNeXT -O2 -Wall -Werror -fno-common"
xcrun clang++ $COMMON "-DSNAPHELLO_BUILD=\"$BUILD\"" -std=gnu++17 -fapple-kext -fno-exceptions -fno-rtti -c hello.cpp -o hello.o
xcrun clang $COMMON -c kmod_info.c -o kmod_info.o
xcrun clang++ -target arm64e-apple-macos27.0 -isysroot "$SDK" -mkernel -nostdlib -Xlinker -kext -Xlinker -export_dynamic \
  -o SnapHello.kext/Contents/MacOS/SnapHello hello.o kmod_info.o -L"$SDK/usr/lib" -lkmodc++ -lkmod -lcc_kext
codesign -f -s - SnapHello.kext
