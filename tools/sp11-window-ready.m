/* SPDX-License-Identifier: MIT */
#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#include <mach/mach_time.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static double ticks_to_seconds(uint64_t ticks)
{
    static mach_timebase_info_data_t info;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ mach_timebase_info(&info); });
    return (double)ticks * info.numer / info.denom / 1000000000.0;
}

static BOOL owner_window(NSString *owner, CGWindowListOption options, CGRect *bounds, uint32_t *windowID)
{
    CFArrayRef raw = CGWindowListCopyWindowInfo(options | kCGWindowListExcludeDesktopElements, kCGNullWindowID);
    if(!raw)return NO;
    BOOL found=NO;
    for(NSDictionary *entry in (__bridge NSArray *)raw) {
        NSString *name=[entry objectForKey:(id)kCGWindowOwnerName];
        if(![name isEqualToString:owner])continue;
        NSNumber *number=[entry objectForKey:(id)kCGWindowNumber];
        NSDictionary *rect=[entry objectForKey:(id)kCGWindowBounds];
        CGRect box=CGRectZero;
        if(!number || !rect || !CGRectMakeWithDictionaryRepresentation((CFDictionaryRef)rect,&box))continue;
        if(found && box.size.width*box.size.height<10000)continue;
        *bounds=box;
        *windowID=(uint32_t)[number unsignedLongValue];
        found=YES;
    }
    CFRelease(raw);
    return found;
}

int main(int argc,char **argv)
{
    @autoreleasepool {
        if(argc<2 || argc>3) {
            fprintf(stderr,"usage: %s <owner-name> [timeout-seconds]\n",argv[0]);
            return 64;
        }
        NSString *owner=[NSString stringWithUTF8String:argv[1]];
        double timeout=argc==3 ? strtod(argv[2],0) : 60.0;
        if(![owner length] || timeout<=0)return 64;
        uint64_t start=mach_absolute_time();
        double all_seconds=-1.0;
        CGRect all=CGRectZero,onScreen=CGRectZero;
        uint32_t allID=0,onScreenID=0;
        for(;;) {
            CGRect candidate=CGRectZero;
            uint32_t windowID=0;
            if(all_seconds<0 &&
               owner_window(owner,kCGWindowListOptionAll,&candidate,&windowID)) {
                all_seconds=ticks_to_seconds(mach_absolute_time()-start);
                all=candidate;allID=windowID;
            }
            candidate=CGRectZero;windowID=0;
            if(owner_window(owner,kCGWindowListOptionOnScreenOnly,&candidate,&windowID) &&
               candidate.size.width>=100 && candidate.size.height>=100) {
                onScreen=candidate;onScreenID=windowID;
                double on_seconds=ticks_to_seconds(mach_absolute_time()-start);
                printf("owner=%s first_window=%.3f first_onscreen=%.3f "
                       "window_id=%u first_id=%u bounds=%.0fx%.0f first_bounds=%.0fx%.0f\n",
                       [owner UTF8String],all_seconds,on_seconds,onScreenID,allID,
                       onScreen.size.width,onScreen.size.height,all.size.width,all.size.height);
                return 0;
            }
            double elapsed=ticks_to_seconds(mach_absolute_time()-start);
            if(elapsed>=timeout) {
                fprintf(stderr,"timeout owner=%s first_window=%.3f elapsed=%.3f\n",
                        [owner UTF8String],all_seconds,elapsed);
                return 1;
            }
            usleep(5000);
        }
    }
}
