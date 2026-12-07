#include "setup_protocol.hpp"
#include <cassert>
#include <string>
using namespace veyra;
int main() {
    char out[33]{};
    assert(portalField("ssid=Home+WiFi&password=a%26b%3Dc%2B%25", "ssid", out, sizeof(out)) && std::string(out) == "Home WiFi");
    assert(portalField("ssid=Home+WiFi&password=a%26b%3Dc%2B%25", "password", out, sizeof(out)) && std::string(out) == "a&b=c+%");
    assert(portalField("password=", "password", out, sizeof(out)) && !out[0]);
    for (auto body : {"ssid=a&ssid=b", "ssid=%00", "ssid=%1", "ssid=%ZZ", "ssid=%0A", "other=foo"})
        assert(!portalField(body, "ssid", out, sizeof(out)));
    assert(portalField(("ssid=" + std::string(32, 'x')).c_str(), "ssid", out, sizeof(out)));
    assert(!portalField(("ssid=" + std::string(33, 'x')).c_str(), "ssid", out, sizeof(out)));
    for (auto header : {"POST / HTTP/1.1\r\nContent-Length: 1025\r\n\r\n", "POST / HTTP/1.1\r\nContent-Length: -1\r\n\r\n",
                        "POST / HTTP/1.1\r\nContent-Length: 999999999999999999999\r\n\r\n",
                        "POST / HTTP/1.1\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n",
                        "POST / HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"})
        assert(portalContentLength(header, strlen(header)) == -1);
    const char *header = "POST / HTTP/1.1\r\ncontent-length: 1024\r\n\r\n";
    assert(portalContentLength(header, strlen(header)) == 1024);
    assert(portalContentLength("GET / HTTP/1.1\r\n\r\n", 18) == 0);
}
