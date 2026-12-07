#include "ota_protocol.hpp"
#include <cassert>
#include <string>
int main() {
    veyra::OtaManifest value;
    std::string hash(64, 'a');
    auto manifest = "veyra-ota-v1\nboard\n2\n4096\n" + hash + "\n2000000000\n";
    auto parse = [&](const std::string &text, unsigned current=1, unsigned capacity=8192, uint64_t now=1900000000) {
        return veyra::parseOtaManifest(text.c_str(), "board", current, now, capacity, value);
    };
    assert(parse(manifest)); assert(value.version==2 && value.size==4096);
    assert(!parse(manifest,2)); assert(!parse(manifest,3));
    assert(!parse(manifest,1,4095)); assert(!parse(manifest,1,8192,2000000000));
    assert(!parse(manifest+"extra")); assert(!parse(manifest.substr(0,manifest.size()-1)));
    auto wrong=manifest; wrong.replace(wrong.find("board"),5,"other"); assert(!parse(wrong));
    wrong=manifest; wrong.replace(wrong.find("\n2\n"),3,"\n02\n"); assert(!parse(wrong));
    wrong=manifest; wrong.replace(wrong.find(hash),1,"g"); assert(!parse(wrong));
    assert(!veyra::otaTransferComplete(2048,4096,true,true)); // Early EOF.
    assert(!veyra::otaTransferComplete(4096,4096,false,true)); // Incomplete HTTP framing.
    assert(!veyra::otaTransferComplete(4096,4096,true,false)); // Corrupt download.
    assert(veyra::otaTransferComplete(4096,4096,true,true));
    assert(veyra::otaChunkFits(4090,6,4096)); assert(!veyra::otaChunkFits(4090,7,4096));
    assert(!veyra::otaChunkFits(4097,1,4096)); assert(!veyra::otaChunkFits(1,0xffffffff,4096));
}
