#pragma once
// Monotonically increasing release number. Increment for each signed build.
#define VEYRA_FIRMWARE_VERSION 1
#define VEYRA_OTA_HARDWARE "waveshare-esp32s3-touch-lcd-7-16m-v1"
// Provision the SAME RSA-3072 public key for USB baseline, future builds and server.
// No test or shared private key is shipped. Missing key disables OTA polling.
#if __has_include("veyra_ota_public_key.hpp")
#include "veyra_ota_public_key.hpp"
#else
#define VEYRA_OTA_PUBLIC_KEY ""
#endif
