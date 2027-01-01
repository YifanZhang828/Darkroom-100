// SPDX-License-Identifier: GPL-2.0-only
// Read-only cross-check for trusted camera JPEGs using Google's decoder API.
// Build libultrahdr v1.5.1 with -DUHDR_MAX_DIMENSION=16384 for L and 8256-wide M images.
#include "ultrahdr_api.h"
#include <cstdio>
#include <stdexcept>
#include <cstring>
#include <vector>
#include <fstream>
#include <cmath>
#include <memory>
#include <algorithm>
static void validate(bool test, const char *message) {
    if (!test) throw std::runtime_error(message);
}
static void success(uhdr_error_info_t status) {
    if(status.error_code!=UHDR_CODEC_OK) throw std::runtime_error(status.has_detail ? status.detail : "decode error");
}
// Positive half values compare as unsigned integers. Reject non-finite values at each pixel.
static float unpack(unsigned code) {
    int e=(code>>10)&31;
    return std::ldexp(float((code&1023)+(e?1024:0)),e?e-25:-24);
}
static void one(const char* path, bool full, bool sdr) {
    std::ifstream file(path,std::ios::binary|std::ios::ate);
    validate(file.good(),"missing input");
    long n=(long)file.tellg();
    validate(n>=16 && n<=125829120,"file outside limits");
    file.seekg(0);std::vector<unsigned char> v(n);
    validate(bool(file.read((char*)v.data(),n)),"short file");
    std::printf("%s ",std::strrchr(path,'/')?std::strrchr(path,'/')+1:path);
    int capable=is_uhdr_image(v.data(),int(n));
    if(sdr){
        validate(!capable,"unexpected HDR");
        puts("SDR");
        return;
    }
    std::unique_ptr<uhdr_codec_private_t,decltype(&uhdr_release_decoder)> ptr(uhdr_create_decoder(),uhdr_release_decoder);
    auto d=ptr.get();validate(d!=nullptr,"cannot initialise");
    uhdr_compressed_image_t src{v.data(),v.size(),v.size(),UHDR_CG_UNSPECIFIED,UHDR_CT_UNSPECIFIED,UHDR_CR_UNSPECIFIED};
    success(uhdr_dec_set_image(d,&src));
    success(uhdr_dec_set_out_img_format(d,UHDR_IMG_FMT_64bppRGBAHalfFloat));
    success(uhdr_dec_set_out_color_transfer(d,UHDR_CT_LINEAR));
    success(uhdr_dec_set_out_max_display_boost(d,8.0f));
    success(uhdr_dec_probe(d));validate(capable,"not recognized");
    int w=uhdr_dec_get_image_width(d),h=uhdr_dec_get_image_height(d);
    int gw=uhdr_dec_get_gainmap_width(d),gh=uhdr_dec_get_gainmap_height(d);
    auto m=uhdr_dec_get_gainmap_metadata(d);
    validate(m&&w>0&&h>0&&gw>0&&gh>0,"missing metadata or dimensions");
    std::printf("%dx%d %dx%d min=%.2f max=%.2f gamma=%.2f cap=%.2f ",w,h,gw,gh,m->min_content_boost[0],m->max_content_boost[0],m->gamma[0],m->hdr_capacity_max);
    for(int i=0;i<3;i++){
        validate(std::fabs(m->max_content_boost[i]-8)<.005&&std::fabs(m->min_content_boost[i]-1)<.005&&std::fabs(m->gamma[i]-1)<.005,"unexpected transfer");
    }
    validate(std::fabs(m->hdr_capacity_max-8)<.005,"unexpected headroom metadata");
    if(full){
        success(uhdr_decode(d));
        auto image=uhdr_get_decoded_image(d);
        auto gain=uhdr_get_decoded_gainmap_image(d);
        validate(image&&gain&&image->w==(unsigned)w&&image->h==(unsigned)h&&gain->w==(unsigned)gw&&gain->h==(unsigned)gh,"decoded dimensions");
        validate(image->planes[0]&&gain->planes[0]&&image->fmt==UHDR_IMG_FMT_64bppRGBAHalfFloat&&image->ct==UHDR_CT_LINEAR,"no linear RGBA");
        unsigned peak=0;long bright=0;
        for(int y=0;y<h;y++){
            const unsigned short* p=(const unsigned short*)image->planes[0]+4ULL*y*image->stride[0];
            for(int x=0;x<w;x++,p+=4) {
                unsigned local=0;
                for(int j=0;j<3;j++){
                    validate((p[j]&0x7c00)!=0x7c00,"nonfinite");
                    if(!(p[j]&0x8000))local=std::max(local,(unsigned)p[j]);
                }
                peak=std::max(peak,local);
                bright+=local>0x3c00;
            }
        }
        std::printf("linearPeak=%.5f bright=%ld ",unpack(peak),bright);
        validate(peak>0,"empty HDR");
    }
    puts("PASS");
}
int main(int argc, char** argv) {
    setbuf(stdout,nullptr);
    bool full=false,sdr=false;int failures=0,total=0;
    for(int i=1;i<argc;i++){
        if(!std::strcmp(argv[i],"--hdr")){full=true;sdr=false;continue;}
        if(!std::strcmp(argv[i],"--probe")){full=false;sdr=false;continue;}
        if(!std::strcmp(argv[i],"--sdr")){full=false;sdr=true;continue;}
        total++;
        try { one(argv[i],full,sdr); }
        catch(const std::exception& e){std::printf("FAIL %s\n",e.what());failures++;}
    }
    std::printf("checked=%d failed=%d\n",total,failures);
    return !total||failures;
}
