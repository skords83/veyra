#pragma once
#include "connection.hpp"
namespace veyra {
struct OtaDisplay { char text[96]{}; };
#ifdef VEYRA_DEMO
inline OtaDisplay otaDisplay() { return {}; }
#else
OtaDisplay otaDisplay();
#endif
void otaPoll(const Settings &settings);
void otaBootStart();
void otaBootTick(bool displayReady);
void otaNetworkAlive();
}
