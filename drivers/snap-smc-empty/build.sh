#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
D=$(cd "$(dirname "$0")" && pwd)
OUT=${OUT:-"$D/out"}
B="$OUT/SnapSMCEmpty.kext"
SDK=$(xcrun --show-sdk-path)
KH="$SDK/System/Library/Frameworks/Kernel.framework/Headers"
COMMON="-target arm64e-apple-macos27.0 -isysroot $SDK -mkernel -nostdinc -I$KH -DKERNEL -DAPPLE -DNeXT -O2 -Wall -Werror -fno-common"
mkdir -p "$B/Contents/MacOS"
cp "$D/Info.plist" "$B/Contents/Info.plist"
xcrun clang++ $COMMON -std=gnu++17 -fapple-kext -fno-exceptions -fno-rtti -c "$D/SMCEmpty.cpp" -o "$OUT/SMCEmpty.o"
xcrun clang $COMMON -c "$D/kmod_info.c" -o "$OUT/kmod_info.o"
xcrun clang++ -target arm64e-apple-macos27.0 -isysroot "$SDK" -mkernel -nostdlib -Xlinker -kext \
  -Xlinker -export_dynamic -o "$B/Contents/MacOS/SnapSMCEmpty" \
  "$OUT/SMCEmpty.o" "$OUT/kmod_info.o" -L"$SDK/usr/lib" -lkmodc++ -lkmod -lcc_kext
codesign -f -s - "$B"
echo "kext: $B"
