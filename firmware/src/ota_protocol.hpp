#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
namespace veyra {
struct OtaManifest {
    unsigned version{}, size{}, expires{};
    char hash[65]{};
};
inline bool parseOtaManifest(const char *text, const char *hardware, unsigned current,
                             uint64_t now, unsigned capacity, OtaManifest &out) {
    char target[64]{}, hash[65]{};
    unsigned version, size, expires; int end = 0;
    if (!text || strlen(text) > 256 || sscanf(text, "veyra-ota-v1\n%63[^\n]\n%u\n%u\n%64[^\n]\n%u\n%n",
        target, &version, &size, hash, &expires, &end) != 5) return false;
    char canonical[257];
    snprintf(canonical, sizeof(canonical), "veyra-ota-v1\n%s\n%u\n%u\n%s\n%u\n", target, version, size, hash, expires);
    if (strcmp(canonical, text) || strcmp(target, hardware) || version <= current || version > 2147483647U ||
        size < 288 || size > capacity || expires <= now || strlen(hash) != 64) return false;
    for (char c : hash) if (c && !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    out.version = version; out.size = size; out.expires = expires; strcpy(out.hash, hash); return true;
}
inline bool otaTransferComplete(unsigned received, unsigned expected, bool httpComplete, bool hashMatches) {
    return received == expected && httpComplete && hashMatches;
}
inline bool otaChunkFits(unsigned received, unsigned chunk, unsigned expected) {
    return received <= expected && chunk <= expected - received;
}
}
