// Independent Linux host decoder. The actual library must be built with
// -DUHDR_MAX_DIMENSION=16384. This file does not change the library limit.
#include <ultrahdr_api.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

static void check(uhdr_error_info_t status, const char *where) {
    if (status.error_code!=UHDR_CODEC_OK)
        throw std::runtime_error(std::string(where)+" "+std::to_string(status.error_code)+
                                 (status.has_detail?std::string(" ")+status.detail:""));
}
static float f16(uint16_t v) {
    unsigned exp=(v>>10)&31u, mant=v&1023u;
    if(exp==31) throw std::runtime_error("nonfinite half value");
    float value=std::ldexp(static_cast<float>(mant+(exp?1024u:0u)),exp?int(exp)-25:-24);
    return v&32768u?-value:value;
}
int main(int argc,char **argv) try {
    if(argc<2||argc>4) throw std::runtime_error("usage: decode64 input.jpg [1|2|4|8|probe] [rgba16f.bin]");
    const std::string mode=argc==2?"8":argv[2];
    bool probe=mode=="probe";
    if(!probe&&mode!="1"&&mode!="2"&&mode!="4"&&mode!="8") throw std::runtime_error("invalid boost");
    int boost=probe?8:std::stoi(mode);
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    if(!in||in.tellg()<=0||in.tellg()>256*1024*1024) throw std::runtime_error("file size");
    std::vector<uint8_t> data(static_cast<size_t>(in.tellg()));
    in.seekg(0);
    if(!in.read(reinterpret_cast<char*>(data.data()),data.size())) throw std::runtime_error("read");
    std::unique_ptr<uhdr_codec_private_t,decltype(&uhdr_release_decoder)> owner(uhdr_create_decoder(),uhdr_release_decoder);
    auto *d=owner.get();
    if(!d) throw std::runtime_error("allocation");
    uhdr_compressed_image_t im{data.data(),data.size(),data.size(),UHDR_CG_UNSPECIFIED,
        UHDR_CT_UNSPECIFIED,UHDR_CR_UNSPECIFIED};
    check(uhdr_dec_set_image(d,&im),"input");
    check(uhdr_dec_set_out_img_format(d,UHDR_IMG_FMT_64bppRGBAHalfFloat),"format");
    check(uhdr_dec_set_out_color_transfer(d,UHDR_CT_LINEAR),"transfer");
    check(uhdr_dec_set_out_max_display_boost(d,float(boost)),"headroom");
    check(uhdr_dec_probe(d),"probe");
    const auto *meta=uhdr_dec_get_gainmap_metadata(d);
    if(!meta) throw std::runtime_error("missing gain-map metadata");
    const auto w=uhdr_dec_get_image_width(d),h=uhdr_dec_get_image_height(d);
    const auto gw=uhdr_dec_get_gainmap_width(d),gh=uhdr_dec_get_gainmap_height(d);
    if(w<=0||h<=0||gw<=0||gh<=0||int64_t(w)*h>110000000||int64_t(gw)*gh>30000000)
        throw std::runtime_error("unexpected dimensions");
    const float max_gain=meta->max_content_boost[0],headroom=meta->hdr_capacity_max;
    double sum=0;float peak=0;
    uint64_t lit=0;
    if(!probe) {
        check(uhdr_decode(d),"decode");
        auto *out=uhdr_get_decoded_image(d),*map=uhdr_get_decoded_gainmap_image(d);
        if(!out||!map||!out->planes[0]||!map->planes[0]||out->fmt!=UHDR_IMG_FMT_64bppRGBAHalfFloat||
           out->ct!=UHDR_CT_LINEAR||out->w!=unsigned(w)||out->h!=unsigned(h)||out->stride[0]<out->w||
           map->w!=unsigned(gw)||map->h!=unsigned(gh)||map->stride[0]<map->w)
            throw std::runtime_error("decoded geometry/format mismatch");
        std::ofstream dump;
        if(argc==4) {
            dump.open(argv[3],std::ios::binary);
            if(!dump) throw std::runtime_error("open raw output");
        }
        // A lookup avoids calling ldexp for every pixel of a 102 MP image.
        std::vector<float> table(65536);
        for(unsigned i=0;i<65536;++i) if((i&0x7c00)!=0x7c00) table[i]=f16(uint16_t(i));
        for(unsigned y=0;y<out->h;++y) {
            auto *row=static_cast<const uint16_t*>(out->planes[0])+4ull*y*out->stride[0];
            for(unsigned x=0;x<out->w;++x) {
                const uint16_t *p=row+4*x;
                if((p[0]&0x7c00)==0x7c00||(p[1]&0x7c00)==0x7c00||(p[2]&0x7c00)==0x7c00||
                    p[3]!=0x3c00) throw std::runtime_error("nonfinite RGB or unexpected alpha");
                float high=std::max({table[p[0]],table[p[1]],table[p[2]]});
                peak=std::max(peak,high);
                lit+=high>1.0f;
                sum+=0.2126*table[p[0]]+0.7152*table[p[1]]+0.0722*table[p[2]];
            }
            if(argc==4&&!dump.write(reinterpret_cast<const char*>(row),8ull*out->w))
                throw std::runtime_error("write raw output");
        }
        if(argc==4){dump.close();if(!dump) throw std::runtime_error("close raw output");}
    }
    std::cout.precision(10);
    std::cout<<"{\"library\":\""<<UHDR_LIB_VERSION_STR<<"\",\"width\":"<<w<<",\"height\":"<<h
             <<",\"gm_w\":"<<gw<<",\"gm_h\":"<<gh<<",\"metadata_max\":"<<max_gain
             <<",\"capacity_max\":"<<headroom<<",\"mode\":\""<<(probe?"probe":"linear_fp16")<<"\"";
    if(!probe) std::cout<<",\"boost\":"<<boost<<",\"pixels\":"<<uint64_t(w)*h
                       <<",\"peak\":"<<peak<<",\"mean_y\":"<<sum/(double(w)*h)
                       <<",\"above_sdr\":"<<lit;
    std::cout<<"}\n";
    return 0;
} catch(const std::exception &e) {
    std::cerr<<e.what()<<'\n';return 1;
}
