/* SPDX-License-Identifier: GPL-2.0-only */
/* Files of R6.4 through the decoder of macOS: macos64 FILE EV [FILE EV]...
 * EV is the headroom of the film, 0 for a file that must have no gain map. Read-only. macOS 15 or later. */
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The whole picture at an eighth of its size, linear, 1.0 = white of the ordinary picture. */
static float *draw(CGImageSourceRef src, CFStringRef how, float most, size_t *w, size_t *h, float *headroom) {
    const void *keys[] = { kCGImageSourceDecodeRequest, kCGImageSourceShouldCacheImmediately }, *values[] = { how, kCFBooleanTrue };
    CFDictionaryRef options = CFDictionaryCreate(NULL, keys, values, 2, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CGImageRef img = CGImageSourceCreateImageAtIndex(src, 0, options);
    assert(img);
    *headroom = CGImageGetContentHeadroom(img);
    *w = CGImageGetWidth(img) / 8; *h = CGImageGetHeight(img) / 8;
    float *p = calloc(*w * *h, 4 * sizeof(float));
    CGColorSpaceRef linear = CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearSRGB);
    CGContextRef c = CGBitmapContextCreate(p, *w, *h, 32, *w * 16, linear,
        (CGBitmapInfo)kCGImageAlphaPremultipliedLast | kCGBitmapFloatComponents | kCGBitmapByteOrder32Little);
    assert(p && c && CGContextSetEDRTargetHeadroom(c, most));
    CGContextSetInterpolationQuality(c, kCGInterpolationHigh);
    CGContextDrawImage(c, CGRectMake(0, 0, (CGFloat)*w, (CGFloat)*h), img);
    CGContextRelease(c); CGColorSpaceRelease(linear); CGImageRelease(img); CFRelease(options);
    return p;
}

int main(int argc, char **argv) {
    assert(argc > 2 && argc % 2);
    setbuf(stdout, NULL);
    for (int i = 1; i < argc; i += 2) {
        const char *name = strrchr(argv[i], '/') ? strrchr(argv[i], '/') + 1 : argv[i];
        const float ev = strtof(argv[i + 1], NULL), most = exp2f(ev);
        CFURLRef url = CFURLCreateFromFileSystemRepresentation(NULL, (const UInt8 *)argv[i], (CFIndex)strlen(argv[i]), false);
        CGImageSourceRef src = CGImageSourceCreateWithURL(url, NULL);
        assert(src);
        CFDictionaryRef map = CGImageSourceCopyAuxiliaryDataInfoAtIndex(src, 0, kCGImageAuxiliaryDataTypeISOGainMap);
        assert(!map == !(ev > 0));
        size_t w, h, w2, h2;
        float head, plain;
        float *sdr = draw(src, kCGImageSourceDecodeToSDR, 1, &w, &h, &plain);
        if (!map) printf("%s: %zu x %zu, no gain map\n", name, w * 8, h * 8);
        else {
            float *hdr = draw(src, kCGImageSourceDecodeToHDR, most, &w2, &h2, &head), peak = 0, dark = 0;
            assert(w2 == w && h2 == h && fabsf(head - most) < 0.005f * most);
            size_t brighter = 0, darker = 0;
            for (size_t k = 0; k < w * h; k++) {
                float a = 0, b = 0;
                for (int c = 0; c < 3; c++) {
                    assert(isfinite(hdr[4 * k + c]));
                    a = fmaxf(a, sdr[4 * k + c]); b = fmaxf(b, hdr[4 * k + c]);
                }
                peak = fmaxf(peak, b);
                brighter += b > 1.05f * a + 0.004f;
                darker += b < 0.95f * a - 0.004f;
                dark = fmaxf(dark, a - b);
            }
            /* The map only adds light. It may not reach more than the film's own limit. */
            printf("%s: %zu x %zu, headroom %.3f = +%.2f EV, brightest %.2f, brighter in %.2f%%, darker in %.3f%% (by %.3f at most)\n",
                   name, w * 8, h * 8, head, log2f(head), peak, 100.0 * brighter / (w * h), 100.0 * darker / (w * h), dark);
            assert(peak > 1.2f && peak < 1.03f * most && brighter && darker * 1000 < w * h);
            free(hdr); CFRelease(map);
        }
        free(sdr); CFRelease(src); CFRelease(url);
    }
    printf("PASS %d files in ImageIO\n", (argc - 1) / 2);
    return 0;
}
