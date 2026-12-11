#!/bin/sh
# SPDX-License-Identifier: MIT
# Build SnapSAMHID.kext (arm64e, MH_KEXT_BUNDLE) against SDK Kernel.framework.
set -eu
D=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$D/../.." && pwd)
O=${OUT:-$ROOT/build/snap-sam-hid}
OBJ=$O/obj
SDK=$(xcrun --show-sdk-path)
KH=$SDK/System/Library/Frameworks/Kernel.framework/Headers
mkdir -p "$OBJ"

COMMON="-target arm64e-apple-macos27.0 -isysroot $SDK -mkernel -nostdinc -I$KH -I$D/src -I$D/include -I$ROOT/compat -DKERNEL -DAPPLE -DNeXT -O2 -g -Wall -Wextra -Werror -fno-common"
CXXF="$COMMON -std=gnu++17 -fapple-kext -fno-exceptions -fno-rtti -Wno-inconsistent-missing-override"

xcrun clang++ $CXXF -c "$D/src/SnapSAMHID.cpp" -o "$OBJ/SnapSAMHID.o"
xcrun clang $COMMON -std=gnu11 -c "$D/src/sam-hid-parse.c" -o "$OBJ/sam-hid-parse.o"
xcrun clang $COMMON -std=gnu11 -c "$D/src/sam-mt2.c" -o "$OBJ/sam-mt2.o"
xcrun clang $COMMON -std=gnu11 -c "$ROOT/compat/sam-frame.c" -o "$OBJ/sam-frame.o"
xcrun clang $COMMON -c "$D/src/kmod_info.c" -o "$OBJ/kmod_info.o"

K=$O/SnapSAMHID.kext
rm -rf "$K"; mkdir -p "$K/Contents/MacOS"
cp "$D/Info.plist" "$K/Contents/Info.plist"
xcrun clang++ -target arm64e-apple-macos27.0 -isysroot "$SDK" -mkernel -nostdlib -Xlinker -kext \
  -Xlinker -export_dynamic -o "$K/Contents/MacOS/SnapSAMHID" \
  "$OBJ/SnapSAMHID.o" "$OBJ/sam-hid-parse.o" "$OBJ/sam-mt2.o" "$OBJ/sam-frame.o" "$OBJ/kmod_info.o" \
  -L"$SDK/usr/lib" -lkmodc++ -lkmod -lcc_kext
codesign -f -s - "$K"
echo "kext: $K"
