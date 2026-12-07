#pragma once
#include <cstddef>
#include <cstring>
#include <cctype>
namespace veyra {
inline int portalContentLength(const char *request, size_t headerSize) {
    int length = 0;
    bool found = false;
    const char *line = strstr(request, "\r\n");
    while (line && size_t(line - request + 2) < headerSize) {
        line += 2;
        if (strncasecmp(line, "Transfer-Encoding:", 18) == 0) return -1;
        if (strncasecmp(line, "Content-Length:", 15) == 0) {
            if (found) return -1;
            found = true; const char *p = line + 15;
            while (*p == ' ') ++p;
            if (!isdigit(static_cast<unsigned char>(*p))) return -1;
            while (isdigit(static_cast<unsigned char>(*p))) {
                length = length * 10 + (*p++ - '0');
                if (length > 1024) return -1;
            }
            if (*p != '\r') return -1;
        }
        line = strstr(line, "\r\n");
    }
    return length;
}
inline bool portalField(const char *body, const char *name, char *out, size_t capacity) {
    bool found = false;
    for (const char *p = body; *p;) {
        const char *end = strchr(p, '&'); if (!end) end = p + strlen(p);
        const size_t n = strlen(name);
        if (size_t(end-p) > n && strncmp(p, name, n) == 0 && p[n] == '=') {
            if (found) return false;
            found = true; size_t written = 0;
            for (p += n+1; p < end; ++p) {
                unsigned char c = *p;
                if (c == '+') c = ' ';
                else if (c == '%') {
                    auto hex = [](char v) -> int {
                        if (v >= '0' && v <= '9') return v-'0';
                        if (v >= 'a' && v <= 'f') return v-'a'+10;
                        if (v >= 'A' && v <= 'F') return v-'A'+10;
                        return -1;
                    };
                    if (end-p < 3 || hex(p[1]) < 0 || hex(p[2]) < 0) return false;
                    c = (hex(p[1]) << 4) | hex(p[2]); p += 2;
                }
                if (!c || c < 32 || written + 1 >= capacity) return false;
                out[written++] = char(c);
            }
            out[written] = 0;
        }
        p = *end ? end+1 : end;
    }
    return found;
}
}
