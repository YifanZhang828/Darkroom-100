/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only ImageIO HDR decoder test. Use only trusted test photographs. */
/* The included command-line program returns implicitly from main. It is
 * renamed and never called here. Keep its decoder and dimensions shared. */
#if defined(__clang__)
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wreturn-type"
#endif
#define main verify_image_pair
#include "../main/tests/check_export_imageio.c"
#undef main
#if defined(__clang__)
#pragma clang diagnostic pop
#endif
int main(int argc, char **argv) {
    assert(argc>1);
    setbuf(stdout,NULL);
    for (int i=1;i<argc;i++) {
        printf("Test %s\n",strrchr(argv[i],'/')?strrchr(argv[i],'/')+1:argv[i]);
        CFURLRef u=CFURLCreateFromFileSystemRepresentation(NULL,(const UInt8 *)argv[i],strlen(argv[i]),0);
        CGImageSourceRef src=CGImageSourceCreateWithURL(u,NULL);
        assert(src);
        CFDictionaryRef aux=CGImageSourceCopyAuxiliaryDataInfoAtIndex(src,0,kCGImageAuxiliaryDataTypeISOGainMap);
        assert(aux);
        CFRelease(aux);
        CGImageRef pic=CGImageSourceCreateImageAtIndex(src,0,NULL);
        assert(pic);
        width=CGImageGetWidth(pic);
        height=CGImageGetHeight(pic);
        assert(width && height>=ROWS*STRIPS && width<=11648 && height<=8736);
        CGImageRelease(pic);
        CFRelease(src);
        CFRelease(u);
        float *data=decode(argv[i],2);
        for(size_t k=0;k<width*ROWS*STRIPS*4;k++)assert(isfinite(data[k]));
        free(data);
    }
    printf("PASS %d macOS HDR decodes\n",argc-1);
    return 0;
}
