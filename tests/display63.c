/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only ImageIO inspection. Compare explicit SDR/HDR requests through
 * the same extended-linear destination. A valid map can produce no visible
 * change if the scene is dark. The rendered comparison is at 1/8 scale. */
#include <CoreGraphics/CoreGraphics.h>
#include <ImageIO/ImageIO.h>
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static float *render(CFURLRef url,int hdr,size_t *w,size_t *h,double *head) {
    CGImageSourceRef src=CGImageSourceCreateWithURL(url,NULL);
    assert(src);
    const void *keys[]={kCGImageSourceDecodeRequest,kCGImageSourceShouldCacheImmediately};
    const void *vals[]={hdr?kCGImageSourceDecodeToHDR:kCGImageSourceDecodeToSDR,kCFBooleanTrue};
    CFDictionaryRef opt=CFDictionaryCreate(NULL,keys,vals,2,&kCFTypeDictionaryKeyCallBacks,&kCFTypeDictionaryValueCallBacks);
    CGImageRef img=CGImageSourceCreateImageAtIndex(src,0,opt);
    assert(img);
    *head=CGImageGetContentHeadroom(img);
    const size_t x=CGImageGetWidth(img), y=CGImageGetHeight(img);
    assert(x>=8&&y>=8&&x<=11648&&y<=8736);
    if (!*w) {*w=x/8; *h=y/8;}
    assert(*w==x/8&&*h==y/8);
    float *pixels=calloc((*w)*(*h),16);assert(pixels);
    CGColorSpaceRef space=CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearSRGB);
    CGContextRef ctx=CGBitmapContextCreate(pixels,*w,*h,32,*w*16,space,kCGImageAlphaPremultipliedLast|kCGBitmapFloatComponents|kCGBitmapByteOrder32Little);
    assert(ctx&&CGContextSetEDRTargetHeadroom(ctx,8));
    CGContextSetInterpolationQuality(ctx,kCGInterpolationHigh);
    CGContextDrawImage(ctx,CGRectMake(0,0,*w,*h),img);
    CGContextRelease(ctx);CGColorSpaceRelease(space);CGImageRelease(img);
    CFRelease(src);CFRelease(opt);
    return pixels;
}
int main(int argc,char **args){
    setbuf(stdout,NULL);
    for(int j=1;j<argc;j++){
        const char *file=args[j];
        CFURLRef url=CFURLCreateFromFileSystemRepresentation(NULL,(const UInt8*)file,strlen(file),0);
        CGImageSourceRef src=CGImageSourceCreateWithURL(url,NULL);
        assert(src);
        CFDictionaryRef aux=CGImageSourceCopyAuxiliaryDataInfoAtIndex(src,0,kCGImageAuxiliaryDataTypeISOGainMap);
        int has=aux!=NULL;
        if(aux)CFRelease(aux);
        CFRelease(src);
        size_t w=0,h=0;
        double a,b;
        float *p=render(url,0,&w,&h,&a);
        float *q=render(url,1,&w,&h,&b);
        double top=0,low=0,delta=0,maxdiff=0;size_t glow=0,bump=0;
        for(size_t i=0;i<w*h;i++){
            double sp=0,hp=0;
            for(size_t c=0;c<3;c++){
                assert(isfinite(p[i*4+c])&&isfinite(q[i*4+c]));
                sp=fmax(sp,p[4*i+c]); hp=fmax(hp,q[4*i+c]);
            }
            low=fmax(sp,low);top=fmax(hp,top);
            delta+=fabs(hp-sp);maxdiff=fmax(maxdiff,hp-sp);
            glow+=hp>1.01;
            bump+=hp>sp+0.002;
        }
        free(p);free(q);CFRelease(url);
        printf("IMAGE %s AUX %d HEAD %.5f %.5f PEAK %.6f %.6f DIFF %.7f %.7f GLOW %zu LIFT %zu N %zu\n",
            strrchr(file,'/')?strrchr(file,'/')+1:file,has,a,b,low,top,delta/(w*h),maxdiff,glow,bump,w*h);
    }
    return 0;
}
