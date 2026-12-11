#!/bin/sh
# SPDX-License-Identifier: MIT
# Build SnapBTUART.kext (arm64e, MH_KEXT_BUNDLE) against SDK Kernel.framework.
set -eu
D=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$D/../.." && pwd)
O=${OUT:-$ROOT/build/snap-bt-uart}
OBJ=$O/obj
SDK=$(xcrun --show-sdk-path)
KH=$SDK/System/Library/Frameworks/Kernel.framework/Headers
mkdir -p "$OBJ"

COMMON="-target arm64e-apple-macos27.0 -isysroot $SDK -mkernel -nostdinc -I$KH -I$D/src -I$D/include -DKERNEL -DAPPLE -DNeXT -O2 -g -Wall -Wextra -Werror -fno-common"
CXXF="$COMMON -std=gnu++17 -fapple-kext -fno-exceptions -fno-rtti -Wno-inconsistent-missing-override"

xcrun clang++ $CXXF -c "$D/src/SnapBTUART.cpp" -o "$OBJ/SnapBTUART.o"
xcrun clang $COMMON -c "$D/src/kmod_info.c" -o "$OBJ/kmod_info.o"

K=$O/SnapBTUART.kext
rm -rf "$K"; mkdir -p "$K/Contents/MacOS"
cp "$D/Info.plist" "$K/Contents/Info.plist"
xcrun clang++ -target arm64e-apple-macos27.0 -isysroot "$SDK" -mkernel -nostdlib -Xlinker -kext \
  -Xlinker -export_dynamic -o "$K/Contents/MacOS/SnapBTUART" \
  "$OBJ/SnapBTUART.o" "$OBJ/kmod_info.o" \
  -L"$SDK/usr/lib" -lkmodc++ -lkmod -lcc_kext
codesign -f -s - "$K"
echo "kext: $K"
