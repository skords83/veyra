#pragma once
#ifndef VEYRA_DEMO
#include <WiFi.h>
#include "connection.hpp"

namespace veyra {
// Single client, bounded request buffer and deadline. No general HTTP framework
// parsing arbitrary uploads before application limits can be applied.
class SetupPortal {
    WiFiServer server{80};
    char nonce[33]{};
    uint32_t started = 0;
    bool running = false;
public:
    bool start(SetupInfo &info);
    void stop();
    bool poll(Settings &settings);
    bool active() const { return running; }
};
}
#endif
