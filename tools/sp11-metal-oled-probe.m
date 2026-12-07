/* SPDX-License-Identifier: MIT */
// SP11 Metal OLED probe: real Metal GPU render-pass clear -> IOSurface readback ->
// 2880x1920 BGRA presentation IOSurface -> IOMobileFramebuffer swap to AdrenoDisplay.
//
// Works with shaderless A7XX AdrenoMetal.bundle (MTLLoadActionClear requires no
// libAdrenoCompiler.dylib) on either BaseSystem+ISC (with shell/trustcache) or an
// installed macOS APFS volume. Supports --host-reference for offline Mac host testing.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <IOSurface/IOSurface.h>
#import <IOKit/IOKitLib.h>
#import <CoreGraphics/CoreGraphics.h>
#import <CommonCrypto/CommonDigest.h>
#import <objc/runtime.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum {
    TileWidth = 37,
    TileHeight = 23,
    TileRowBytes = 1024,
    TileAllocBytes = 0x8000,
    DefaultPanelWidth = 2880,
    DefaultPanelHeight = 1920,
    TileCount = 4,
};

typedef struct {
    const char *name;
    double r, g, b, a;
    uint32_t expectedBGRA;
} ClearSpec;

static const ClearSpec kSpecs[TileCount] = {
    { "top-left-red",     0.85, 0.15, 0.15, 1.0, 0xFFD92626u },
    { "top-right-green",  0.15, 0.75, 0.25, 1.0, 0xFF26BF40u },
    { "bottom-left-blue", 0.15, 0.45, 0.90, 1.0, 0xFF2673E6u },
    { "bottom-right-gold",0.95, 0.75, 0.15, 1.0, 0xFFF2BF26u },
};

typedef struct __IOMobileFramebuffer *SP11Framebuffer;
typedef kern_return_t (*FBGetMainFn)(SP11Framebuffer *);
typedef io_service_t (*FBGetServiceFn)(SP11Framebuffer);
typedef kern_return_t (*FBGetSizeFn)(SP11Framebuffer, CGSize *);
typedef kern_return_t (*FBSwapBeginFn)(SP11Framebuffer, int *);
typedef kern_return_t (*FBSwapSetLayerFn)(SP11Framebuffer, int, IOSurfaceRef, CGRect, CGRect, int);
typedef kern_return_t (*FBSwapEndFn)(SP11Framebuffer);
typedef kern_return_t (*FBSwapWaitFn)(SP11Framebuffer, int, int, double);

static id<MTLCommandQueue> heldQueue;
static NSMutableArray *heldObjects;
static IOSurfaceRef heldPresentSurface;
static SP11Framebuffer heldFB;
static void *heldFBFramework;
static BOOL consoleEnabled = YES;

static double nowSeconds(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) abort();
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void logMarker(NSString *msg) {
    fprintf(stdout, "SP11MetalOLEDProbe: %s\n", msg.UTF8String);
    fflush(stdout);
    if (!consoleEnabled) return;
    int fd = open("/dev/console", O_WRONLY | O_NOCTTY);
    if (fd >= 0) {
        dprintf(fd, "SP11MetalOLEDProbe: %s\n", msg.UTF8String);
        close(fd);
    }
}

static NSString *sha256Hex(const void *bytes, NSUInteger len) {
    if (len > UINT32_MAX) return @"";
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes, (CC_LONG)len, digest);
    NSMutableString *s = [NSMutableString stringWithCapacity:64];
    for (unsigned i = 0; i < sizeof(digest); i++) [s appendFormat:@"%02x", digest[i]];
    return s;
}

static BOOL saveReport(NSMutableDictionary *report, NSString *path, NSString *stage) {
    report[@"stage"] = stage;
    NSError *err = nil;
    NSData *data = [NSJSONSerialization dataWithJSONObject:report
                                                   options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys
                                                     error:&err];
    if (!data || ![data writeToFile:path options:NSDataWritingAtomic error:&err]) {
        logMarker([NSString stringWithFormat:@"report write failed: %@", err]);
        return NO;
    }
    logMarker([NSString stringWithFormat:@"stage=%@ result=%@", stage, report[@"result"]]);
    return YES;
}

static int failWith(NSMutableDictionary *report, NSString *path, NSString *reason, int code) {
    report[@"result"] = reason;
    saveReport(report, path, @"failed");
    return code;
}

static BOOL renderClearTile(id<MTLDevice> device, const ClearSpec *spec,
                            NSData **outPixels, NSMutableDictionary *tileReport) {
    NSDictionary *props = @{
        (id)kIOSurfaceWidth: @(TileWidth),
        (id)kIOSurfaceHeight: @(TileHeight),
        (id)kIOSurfaceBytesPerElement: @4,
        (id)kIOSurfaceBytesPerRow: @(TileRowBytes),
        (id)kIOSurfaceAllocSize: @(TileAllocBytes),
        (id)kIOSurfacePixelFormat: @(0x42475241u),
    };
    IOSurfaceRef surf = IOSurfaceCreate((__bridge CFDictionaryRef)props);
    if (!surf) { tileReport[@"error"] = @"IOSURFACE_CREATE_FAILED"; return NO; }
    [heldObjects addObject:(__bridge id)surf];

    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                    width:TileWidth
                                                                                   height:TileHeight
                                                                                mipmapped:NO];
    desc.storageMode = MTLStorageModeShared;
    desc.usage = MTLTextureUsageRenderTarget;
    id<MTLTexture> tex = [device newTextureWithDescriptor:desc iosurface:surf plane:0];
    if (!tex) { tileReport[@"error"] = @"TEXTURE_CREATE_FAILED"; return NO; }
    [heldObjects addObject:tex];

    // Seed entire surface with sentinel 0x69 so GPU writes are unambiguously distinguished.
    if (IOSurfaceLock(surf, 0, NULL)) { tileReport[@"error"] = @"SEED_LOCK_FAILED"; return NO; }
    memset(IOSurfaceGetBaseAddress(surf), 0x69, TileAllocBytes);
    IOSurfaceUnlock(surf, 0, NULL);

    id<MTLCommandBuffer> cmd = [heldQueue commandBuffer];
    if (!cmd) { tileReport[@"error"] = @"NO_COMMAND_BUFFER"; return NO; }
    [heldObjects addObject:cmd];
    cmd.label = [NSString stringWithFormat:@"SP11 OLED clear %s", spec->name];

    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = tex;
    pass.colorAttachments[0].loadAction = MTLLoadActionClear;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    pass.colorAttachments[0].clearColor = MTLClearColorMake(spec->r, spec->g, spec->b, spec->a);
    id<MTLRenderCommandEncoder> enc = [cmd renderCommandEncoderWithDescriptor:pass];
    if (!enc) { tileReport[@"error"] = @"NO_RENDER_ENCODER"; return NO; }
    [enc endEncoding];

    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    [cmd addCompletedHandler:^(id<MTLCommandBuffer> b) { (void)b; dispatch_semaphore_signal(done); }];
    [cmd commit];
    if (dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 120LL * NSEC_PER_SEC))) {
        tileReport[@"error"] = @"COMPLETION_TIMEOUT";
        return NO;
    }
    if (cmd.status != MTLCommandBufferStatusCompleted || cmd.error) {
        tileReport[@"error"] = cmd.error.description ?: @"COMMAND_FAILED";
        return NO;
    }

    if (IOSurfaceLock(surf, kIOSurfaceLockReadOnly, NULL)) { tileReport[@"error"] = @"READBACK_LOCK_FAILED"; return NO; }
    const uint8_t *raw = IOSurfaceGetBaseAddress(surf);
    NSData *captured = raw ? [NSData dataWithBytes:raw length:TileAllocBytes] : nil;
    IOSurfaceUnlock(surf, kIOSurfaceLockReadOnly, NULL);
    if (!captured) { tileReport[@"error"] = @"READBACK_NULL"; return NO; }

    const uint8_t *bytes = captured.bytes;
    uint8_t exp[4] = {
        (uint8_t)(spec->expectedBGRA & 0xFF),
        (uint8_t)((spec->expectedBGRA >> 8) & 0xFF),
        (uint8_t)((spec->expectedBGRA >> 16) & 0xFF),
        (uint8_t)((spec->expectedBGRA >> 24) & 0xFF),
    };
    NSUInteger mismatches = 0, padCorruption = 0;
    NSMutableData *tight = [NSMutableData dataWithLength:TileWidth * TileHeight * 4];
    uint8_t *dst = tight.mutableBytes;
    for (NSUInteger y = 0; y < TileHeight; y++) {
        const uint8_t *row = bytes + y * TileRowBytes;
        memcpy(dst + y * TileWidth * 4, row, TileWidth * 4);
        for (NSUInteger x = 0; x < TileWidth; x++) {
            for (NSUInteger c = 0; c < 4; c++) {
                int diff = (int)row[x * 4 + c] - (int)exp[c];
                if (diff < -1 || diff > 1) mismatches++;
            }
        }
        for (NSUInteger col = TileWidth * 4; col < TileRowBytes; col++) {
            if (row[col] != 0x69) padCorruption++;
        }
    }
    tileReport[@"name"] = @(spec->name);
    tileReport[@"pixel_sha256"] = sha256Hex(tight.bytes, tight.length);
    tileReport[@"mismatches"] = @(mismatches);
    tileReport[@"pad_corruption"] = @(padCorruption);
    if (mismatches != 0 || padCorruption != 0) {
        tileReport[@"error"] = @"PIXEL_VERIFY_MISMATCH";
        return NO;
    }
    *outPixels = tight;
    return YES;
}

static BOOL buildPresentationSurface(NSArray<NSData *> *tiles, uint32_t panelW, uint32_t panelH,
                                     NSMutableDictionary *report) {
    NSDictionary *props = @{
        (id)kIOSurfaceWidth: @(panelW),
        (id)kIOSurfaceHeight: @(panelH),
        (id)kIOSurfaceBytesPerElement: @4,
        (id)kIOSurfacePixelFormat: @(0x42475241u),
    };
    heldPresentSurface = IOSurfaceCreate((__bridge CFDictionaryRef)props);
    if (!heldPresentSurface) return NO;
    size_t rowBytes = IOSurfaceGetBytesPerRow(heldPresentSurface);
    size_t allocBytes = IOSurfaceGetAllocSize(heldPresentSurface);
    if (rowBytes < (size_t)panelW * 4 || allocBytes < rowBytes * panelH) return NO;
    if (IOSurfaceLock(heldPresentSurface, 0, NULL)) return NO;
    uint8_t *dst = IOSurfaceGetBaseAddress(heldPresentSurface);
    if (!dst) { IOSurfaceUnlock(heldPresentSurface, 0, NULL); return NO; }
    memset(dst, 0, allocBytes);

    // Compose the 4 GPU-rendered tiles into 4 screen quadrants (top-left, top-right, bottom-left, bottom-right).
    const uint8_t *tbytes[TileCount];
    for (int i = 0; i < TileCount; i++) tbytes[i] = tiles[i].bytes;
    uint32_t halfW = panelW / 2, halfH = panelH / 2;
    for (uint32_t y = 0; y < panelH; y++) {
        uint8_t *outRow = dst + (size_t)y * rowBytes;
        int qy = (y >= halfH) ? 1 : 0;
        uint32_t localY = qy ? (y - halfH) : y;
        uint32_t sy = (uint32_t)((uint64_t)localY * TileHeight / (qy ? (panelH - halfH) : halfH));
        if (sy >= TileHeight) sy = TileHeight - 1;
        for (uint32_t x = 0; x < panelW; x++) {
            int qx = (x >= halfW) ? 1 : 0;
            uint32_t localX = qx ? (x - halfW) : x;
            uint32_t sx = (uint32_t)((uint64_t)localX * TileWidth / (qx ? (panelW - halfW) : halfW));
            if (sx >= TileWidth) sx = TileWidth - 1;
            const uint8_t *px = tbytes[qy * 2 + qx] + ((size_t)sy * TileWidth + sx) * 4;
            memcpy(outRow + (size_t)x * 4, px, 4);
        }
    }
    NSString *surfSHA = sha256Hex(dst, allocBytes);
    IOSurfaceUnlock(heldPresentSurface, 0, NULL);
    report[@"presentation"] = @{
        @"width": @(panelW),
        @"height": @(panelH),
        @"row_bytes": @(rowBytes),
        @"alloc_bytes": @(allocBytes),
        @"surface_sha256": surfSHA,
    };
    return YES;
}

static int presentToDisplay(NSMutableDictionary *report, NSString *path,
                            uint32_t panelW, uint32_t panelH, double waitSeconds) {
    heldFBFramework = dlopen("/System/Library/PrivateFrameworks/IOMobileFramebuffer.framework/IOMobileFramebuffer",
                             RTLD_NOW | RTLD_LOCAL);
    if (!heldFBFramework) return failWith(report, path, @"NO_IOMFB_FRAMEWORK", 17);
    FBGetMainFn getMain = (FBGetMainFn)dlsym(heldFBFramework, "IOMobileFramebufferGetMainDisplay");
    FBGetServiceFn getSvc = (FBGetServiceFn)dlsym(heldFBFramework, "IOMobileFramebufferGetServiceObject");
    FBGetSizeFn getSize = (FBGetSizeFn)dlsym(heldFBFramework, "IOMobileFramebufferGetDisplaySize");
    FBSwapBeginFn swapBegin = (FBSwapBeginFn)dlsym(heldFBFramework, "IOMobileFramebufferSwapBegin");
    FBSwapSetLayerFn swapLayer = (FBSwapSetLayerFn)dlsym(heldFBFramework, "IOMobileFramebufferSwapSetLayer");
    FBSwapEndFn swapEnd = (FBSwapEndFn)dlsym(heldFBFramework, "IOMobileFramebufferSwapEnd");
    FBSwapWaitFn swapWait = (FBSwapWaitFn)dlsym(heldFBFramework, "IOMobileFramebufferSwapWaitWithTimeout");
    if (!getMain || !getSvc || !getSize || !swapBegin || !swapLayer || !swapEnd || !swapWait)
        return failWith(report, path, @"MISSING_IOMFB_SYMBOLS", 17);

    double start = nowSeconds();
    kern_return_t kr = KERN_FAILURE;
    while ((kr = getMain(&heldFB)) != KERN_SUCCESS || !heldFB) {
        if (nowSeconds() - start >= waitSeconds) break;
        sleep(1);
    }
    if (kr || !heldFB) return failWith(report, path, @"NO_MAIN_DISPLAY", 18);

    io_service_t svc = getSvc(heldFB);
    io_name_t cls = {0};
    if (!svc || IOObjectGetClass(svc, cls) || strcmp(cls, "AdrenoDisplay"))
        return failWith(report, path, @"WRONG_DISPLAY_CLASS", 18);

    CGSize sz = {0, 0};
    if (getSize(heldFB, &sz) || (uint32_t)sz.width != panelW || (uint32_t)sz.height != panelH) {
        report[@"actual_display_size"] = @[ @(sz.width), @(sz.height) ];
        return failWith(report, path, @"WRONG_DISPLAY_SIZE", 18);
    }

    int token = 0;
    CGRect full = CGRectMake(0, 0, panelW, panelH);
    if ((kr = swapBegin(heldFB, &token)) ||
        (kr = swapLayer(heldFB, 0, heldPresentSurface, full, full, 0)) ||
        (kr = swapEnd(heldFB))) {
        report[@"swap_kr"] = @((uint32_t)kr);
        return failWith(report, path, @"SWAP_FAILED", 19);
    }
    kr = swapWait(heldFB, token, 1, 10.0);
    report[@"swap_wait_kr"] = @((uint32_t)kr);
    if (kr) return failWith(report, path, @"SWAP_WAIT_FAILED", 19);
    report[@"screen_presented"] = @YES;
    return 0;
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        BOOL hostRef = NO, present = NO;
        double waitSeconds = 120.0, holdSeconds = 0.0;
        uint32_t panelW = DefaultPanelWidth, panelH = DefaultPanelHeight;
        NSString *reportBase = @"/var/db/Snapintosh/sp11-metal-oled-probe";
        NSString *expectedPluginSHA = nil;

        for (int i = 1; i < argc; i++) {
            if (!strcmp(argv[i], "--host-reference")) { hostRef = YES; consoleEnabled = NO; }
            else if (!strcmp(argv[i], "--present")) present = YES;
            else if (!strcmp(argv[i], "--report-base") && i + 1 < argc) reportBase = @(argv[++i]);
            else if (!strcmp(argv[i], "--plugin-sha256") && i + 1 < argc) expectedPluginSHA = @(argv[++i]);
            else if (!strcmp(argv[i], "--width") && i + 1 < argc) panelW = (uint32_t)strtoul(argv[++i], NULL, 0);
            else if (!strcmp(argv[i], "--height") && i + 1 < argc) panelH = (uint32_t)strtoul(argv[++i], NULL, 0);
            else if (!strcmp(argv[i], "--wait") && i + 1 < argc) waitSeconds = strtod(argv[++i], NULL);
            else if (!strcmp(argv[i], "--hold") && i + 1 < argc) holdSeconds = strtod(argv[++i], NULL);
            else {
                fprintf(stderr, "usage: %s [--host-reference] [--present] [--wait S] [--hold S] "
                                "[--width W] [--height H] [--plugin-sha256 HEX] [--report-base PATH]\n", argv[0]);
                return 64;
            }
        }
        if (hostRef && present) return 64;

        heldObjects = [NSMutableArray array];
        NSError *err = nil;
        [[NSFileManager defaultManager] createDirectoryAtPath:reportBase.stringByDeletingLastPathComponent
                                  withIntermediateDirectories:YES attributes:nil error:&err];
        NSString *runID = NSUUID.UUID.UUIDString;
        NSString *reportPath = [NSString stringWithFormat:@"%@-%@.json", reportBase, runID];

        NSMutableDictionary *report = [@{
            @"schema": @"sp11-metal-oled-probe/1",
            @"run_id": runID,
            @"host_reference": @(hostRef),
            @"panel_width": @(panelW),
            @"panel_height": @(panelH),
            @"screen_presented": @NO,
            @"result": @"RUNNING",
        } mutableCopy];
        saveReport(report, reportPath, @"init");

        id<MTLDevice> device = nil;
        if (hostRef) {
            device = MTLCreateSystemDefaultDevice();
            if (!device) return failWith(report, reportPath, @"NO_HOST_METAL_DEVICE", 4);
            report[@"device"] = @{ @"name": device.name ?: @"", @"class": NSStringFromClass([device class]) };
        } else {
            double start = nowSeconds();
            io_service_t svc = IO_OBJECT_NULL;
            do {
                svc = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("AdrenoAcceleratorX2"));
                if (svc || nowSeconds() - start >= waitSeconds) break;
                sleep(1);
            } while (1);
            if (!svc) return failWith(report, reportPath, @"NO_ADRENO_SERVICE", 2);
            uint64_t regID = 0;
            IORegistryEntryGetRegistryEntryID(svc, &regID);
            IOObjectRelease(svc);
            report[@"registry_id"] = @(regID);
            for (id<MTLDevice> d in MTLCopyAllDevices()) {
                if (d.registryID == regID && [NSStringFromClass([d class]) isEqualToString:@"AdrenoMTLDevice"]) {
                    device = d;
                    break;
                }
            }
            if (!device) return failWith(report, reportPath, @"NO_ADRENO_METAL_DEVICE", 4);
            const char *imgPath = class_getImageName([device class]);
            NSString *pathStr = imgPath ? @(imgPath) : @"";
            NSData *imgBytes = pathStr.length ? [NSData dataWithContentsOfFile:pathStr] : nil;
            NSString *actualSHA = imgBytes ? sha256Hex(imgBytes.bytes, imgBytes.length) : @"";
            report[@"plugin_path"] = pathStr;
            report[@"plugin_sha256"] = actualSHA;
            if (expectedPluginSHA && ![actualSHA isEqualToString:expectedPluginSHA])
                return failWith(report, reportPath, @"PLUGIN_SHA_MISMATCH", 5);
        }

        heldQueue = [device newCommandQueue];
        if (!heldQueue) return failWith(report, reportPath, @"NO_COMMAND_QUEUE", 8);

        NSMutableArray<NSData *> *tiles = [NSMutableArray arrayWithCapacity:TileCount];
        NSMutableArray *tileReports = [NSMutableArray arrayWithCapacity:TileCount];
        for (int i = 0; i < TileCount; i++) {
            NSMutableDictionary *tr = [NSMutableDictionary dictionary];
            NSData *px = nil;
            BOOL ok = renderClearTile(device, &kSpecs[i], &px, tr);
            [tileReports addObject:tr];
            if (!ok) {
                report[@"tiles"] = tileReports;
                return failWith(report, reportPath, @"TILE_RENDER_FAILED", 11);
            }
            [tiles addObject:px];
        }
        report[@"tiles"] = tileReports;
        saveReport(report, reportPath, @"gpu-tiles-verified");

        if (!buildPresentationSurface(tiles, panelW, panelH, report))
            return failWith(report, reportPath, @"PRESENT_SURFACE_BUILD_FAILED", 16);

        if (present) {
            int rc = presentToDisplay(report, reportPath, panelW, panelH, waitSeconds);
            if (rc) return rc;
            report[@"result"] = @"SP11_METAL_OLED_PRESENTED";
        } else {
            report[@"result"] = hostRef ? @"HOST_METAL_OLED_REFERENCE_PASS" : @"SP11_METAL_TILES_VERIFIED_NO_SWAP";
        }
        saveReport(report, reportPath, @"done");
        if (holdSeconds > 0) sleep((unsigned int)ceil(holdSeconds));
        return 0;
    }
}
