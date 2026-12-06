#include "display.hpp"

#include <Arduino.h>
#include <esp_display_panel.hpp>
#include <esp_heap_caps.h>
#include <lvgl.h>
#include "veyra_lv_memory.h"

namespace {
void *lvglPool;
}

void *veyra_lvgl_pool() {
    return lvglPool;
}

namespace veyra {
namespace {
constexpr int width = 800;
constexpr int height = 480;
constexpr int bufferBytes = width * 32 * sizeof(uint16_t);
static_assert(LV_COLOR_DEPTH == 16, "RGB565 requires 16-bit pixels");
static_assert(LV_DRAW_BUF_STRIDE_ALIGN == 1, "Partial RGB transfers require tightly packed rows");
esp_panel::board::Board board;

void flush(lv_display_t *display, const lv_area_t *area, uint8_t *pixels) {
    // The RGB driver copies partial regions into its scanout framebuffer synchronously.
    if (!board.getLCD()->drawBitmap(area->x1, area->y1,
                                   lv_area_get_width(area), lv_area_get_height(area), pixels)) {
        Serial.println("Veyra: RGB-Transfer fehlgeschlagen");
    }
    lv_display_flush_ready(display);
}

void readTouch(lv_indev_t *, lv_indev_data_t *data) {
    esp_panel::drivers::TouchPoint point;
    if (board.getTouch()->readPoints(&point, 1, 0) > 0) {
        data->point.x = constrain(point.x, 0, width - 1);
        data->point.y = constrain(point.y, 0, height - 1);
        data->state = LV_INDEV_STATE_PRESSED;
    } else {
        data->state = LV_INDEV_STATE_RELEASED;
    }
}
}

bool startDisplay() {
    if (!psramFound() || !board.init() || !board.getLCD() || !board.getTouch()) return false;
    auto *rgb = static_cast<esp_panel::drivers::BusRGB *>(board.getLCD()->getBus());
    if (!rgb->configRGB_BounceBufferSize(width * 10) || !board.begin()) return false;
    if (board.getLCD()->getFrameWidth() != width || board.getLCD()->getFrameHeight() != height) {
        Serial.println("Veyra: Boardprofil passt nicht zu 800 x 480");
        return false;
    }

    lvglPool = heap_caps_malloc(LV_MEM_SIZE + bufferBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!lvglPool) return false;
    auto *pixels = static_cast<uint8_t *>(lvglPool) + LV_MEM_SIZE;

    lv_init();
    lv_tick_set_cb([]() -> uint32_t { return millis(); });
    auto *display = lv_display_create(width, height);
    if (!display) {
        return false;
    }
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    lv_display_set_rotation(display, LV_DISPLAY_ROTATION_0);
    lv_display_set_buffers(display, pixels, nullptr, bufferBytes, LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, flush);
    auto *touch = lv_indev_create();
    if (!touch) return false;
    lv_indev_set_type(touch, LV_INDEV_TYPE_POINTER);
    lv_indev_set_display(touch, display);
    lv_indev_set_read_cb(touch, readTouch);
    Serial.printf("Veyra: Display %d x %d, RGB565, Rotation 0, Zeichenpuffer %d Bytes\n",
                  width, height, bufferBytes);
    return true;
}
}
