#pragma once

#include <cstdint>

namespace veyra {

struct Settings {
    char ssid[33]{};
    char password[65]{};
    char server[192]{};
    char key[129]{};
};

enum class ConnectionState {
    Unconfigured, Joining, WifiUnavailable, WaitingForClock, Checking,
    Online, Unauthorized, ServerUnavailable, UnexpectedResponse, Demo,
    StorageError, StartError
};

bool startConnection();
Settings savedSettings();
bool saveAndTest(const Settings &settings);
const char *validate(const Settings &settings);
ConnectionState connectionState();
const char *statusText(ConnectionState state);

}
