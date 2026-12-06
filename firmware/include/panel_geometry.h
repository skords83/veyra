#pragma once
// Waveshare ESP32-S3-Touch-LCD-7. Regenerate assets after changing this value.
#define VEYRA_PANEL_X_FACTOR 0.92939
#ifdef __cplusplus
namespace veyra::geometry {
constexpr double xFactor = VEYRA_PANEL_X_FACTOR;
constexpr int horizontal(int pixels) {
    return static_cast<int>(pixels * xFactor + (pixels < 0 ? -0.5 : 0.5));
}
static_assert(xFactor > 0 && xFactor <= 1, "Expected horizontal compression");
}
#endif
