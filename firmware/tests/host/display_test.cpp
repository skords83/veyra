#include "connection.hpp"
#include "ui.hpp"
#include "panel_geometry.h"
#include <cmath>
#include <lvgl.h>
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace {
alignas(16) std::array<unsigned char, LV_MEM_SIZE> pool;
std::array<uint16_t, 800 * 32> strip;
std::array<uint16_t, 800 * 480> frame;
lv_indev_data_t pointer{};
veyra::ConnectionState state = veyra::ConnectionState::Demo;
#define check(condition) do { if (!(condition)) { fprintf(stderr, "Check failed at line %d: %s\n", __LINE__, #condition); std::abort(); } } while (0)
void pump() { lv_tick_inc(40); lv_timer_handler(); lv_refr_now(nullptr); }
void tap(int x, int y) {
    pointer.point = {x, y};
    pointer.state = LV_INDEV_STATE_PRESSED;
    pump();
    pointer.state = LV_INDEV_STATE_RELEASED;
    pump();
}
void bounds(uint16_t color, int expectedMinX, int expectedMinY,
            int expectedMaxX, int expectedMaxY, int left, int right) {
    int minX = 800, minY = 480, maxX = -1, maxY = -1;
    for (int y = 160; y < 260; ++y) for (int x = left; x < right; ++x) {
        if (frame[y * 800 + x] != color) continue;
        minX = std::min(minX, x); maxX = std::max(maxX, x);
        minY = std::min(minY, y); maxY = std::max(maxY, y);
    }
    check(minX == expectedMinX && minY == expectedMinY &&
          maxX == expectedMaxX && maxY == expectedMaxY);
}
}
extern "C" void *veyra_lvgl_pool() { return pool.data(); }
namespace veyra {
SetupInfo testInfo{};
SetupInfo setupInfo() { return testInfo; }
void startWifiSetup() {
    strcpy(testInfo.ssid, "Veyra-Demo"); strcpy(testInfo.password, "Demo-password");
    state = ConnectionState::SetupAP;
}
bool beginPairing(const Settings &) {
    testInfo = {}; strcpy(testInfo.code, "DEMO2345");
    strcpy(testInfo.url, "https://example.org/#einstellungen/geraete/koppeln/DEMO2345");
    state = ConnectionState::Pairing; return true;
}
Settings savedSettings() { return {}; }
bool saveAndTest(const Settings &) { state = ConnectionState::Online; return true; }
ConnectionState connectionState() { return state; }
const char *statusText(ConnectionState) { return "Demo"; }
}
extern "C" {
extern const lv_font_t veyra_panel_18, veyra_panel_22, veyra_panel_28, veyra_panel_36, veyra_panel_48;
extern const lv_font_t veyra_panel_latin_18, veyra_panel_latin_22, veyra_panel_latin_28;
extern const lv_font_t veyra_latin_18, veyra_latin_22, veyra_latin_28;
}
void checkFonts() {
    const lv_font_t *original[] = {&lv_font_montserrat_18, &lv_font_montserrat_22,
        &lv_font_montserrat_28, &lv_font_montserrat_36, &lv_font_montserrat_48,
        &veyra_latin_18, &veyra_latin_22, &veyra_latin_28};
    const lv_font_t *corrected[] = {&veyra_panel_18, &veyra_panel_22, &veyra_panel_28,
        &veyra_panel_36, &veyra_panel_48, &veyra_panel_latin_18,
        &veyra_panel_latin_22, &veyra_panel_latin_28};
    for (int i = 0; i < 8; ++i) {
        check(original[i]->line_height == corrected[i]->line_height);
        check(original[i]->base_line == corrected[i]->base_line);
        auto *source = static_cast<const lv_font_fmt_txt_dsc_t *>(original[i]->dsc);
        auto *target = static_cast<const lv_font_fmt_txt_dsc_t *>(corrected[i]->dsc);
        auto *sourceKern = static_cast<const lv_font_fmt_txt_kern_classes_t *>(source->kern_dsc);
        auto *targetKern = static_cast<const lv_font_fmt_txt_kern_classes_t *>(target->kern_dsc);
        for (int pair = 0; pair < sourceKern->left_class_cnt * sourceKern->right_class_cnt; ++pair)
            check(targetKern->class_pair_values[pair] == std::round(
                sourceKern->class_pair_values[pair] * veyra::geometry::xFactor));
        for (auto code : {uint32_t('A'), uint32_t('V'), uint32_t('j'), uint32_t(0xe4), uint32_t(0xc4), uint32_t(0xdf), uint32_t(0xf060)}) {
            for (auto next : {uint32_t(0), uint32_t('V'), uint32_t(0xd6)}) {
                lv_font_glyph_dsc_t a{}, b{};
                if (!original[i]->get_glyph_dsc(original[i], &a, code, next)) continue;
                check(corrected[i]->get_glyph_dsc(corrected[i], &b, code, next));
                check(b.box_h == a.box_h && b.ofs_y == a.ofs_y);
                const auto &sourceGlyph = source->glyph_dsc[a.gid.index];
                const auto &targetGlyph = target->glyph_dsc[b.gid.index];
                check(targetGlyph.adv_w == std::round(sourceGlyph.adv_w * veyra::geometry::xFactor));
                if (code == 'A' || code == 0xe4) {
                    size_t bytes = std::min((a.box_w * a.box_h + 1) / 2, (b.box_w * b.box_h + 1) / 2);
                    check(bytes > 0);
                    check(memcmp(source->glyph_bitmap + sourceGlyph.bitmap_index,
                                 target->glyph_bitmap + targetGlyph.bitmap_index, bytes) != 0);
                }
                check(b.ofs_x == std::floor(a.ofs_x * veyra::geometry::xFactor));
                check(std::abs(b.adv_w - a.adv_w * veyra::geometry::xFactor) <= 1);
                if (a.box_w) check(b.box_w == std::ceil((a.ofs_x + a.box_w) * veyra::geometry::xFactor) - b.ofs_x);
            }
        }
    }
}
int main() {
    lv_init();
    checkFonts();
    auto *display = lv_display_create(800, 480);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(display, strip.data(), nullptr, sizeof(strip), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(display, [](lv_display_t *d, const lv_area_t *a, uint8_t *p) {
        for (int y = a->y1; y <= a->y2; ++y) {
            const int w = lv_area_get_width(a);
            memcpy(frame.data() + y * 800 + a->x1, p + (y - a->y1) * w * 2, w * 2);
        }
        lv_display_flush_ready(d);
    });
    auto *input = lv_indev_create();
    lv_indev_set_type(input, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(input, [](lv_indev_t *, lv_indev_data_t *data) { *data = pointer; });
    veyra::showInterface();
    pump();
    auto *home = lv_screen_active();
    auto *weightPanel = lv_obj_get_child(home, 2);
    auto *weightHint = lv_obj_get_child(weightPanel, 2);
    check(strcmp(lv_label_get_text(weightHint), "Wägesensor noch nicht aktiv") == 0);
    lv_font_glyph_dsc_t fallback{};
    check(lv_font_get_glyph_dsc(lv_obj_get_style_text_font(weightHint, 0), &fallback, 0xe4, 0));
    check(fallback.resolved_font == &veyra_panel_latin_18);
    check(lv_obj_get_width(weightPanel) == 455); // Flexible panel keeps native layout width.
    tap(660, 50);
    auto *settings = lv_screen_active();
    check(settings != home);
    tap(140, 430);
    auto *diagnostics = lv_screen_active();
    check(diagnostics != settings);
    const uint16_t white = lv_color_to_u16(lv_color_hex(0xf6f0e7));
    const uint16_t orange = lv_color_to_u16(lv_color_hex(0xffad68));
    bounds(white, 140, 160, 239, 259, 120, 260);
    bounds(white, 300, 160, 392, 259, 280, 420);
    bounds(orange, 460, 160, 559, 259, 440, 580);
    bounds(orange, 620, 160, 712, 259, 600, 740);
    // Check an ellipse, not LVGL's rounded-rectangle capsule, against its equation.
    for (int y = 0; y < 100; ++y) for (int x = 0; x < 93; ++x) {
        double nx = (x + .5 - 46.5) / 46.5, ny = (y + .5 - 50) / 50;
        double radius = nx * nx + ny * ny;
        auto pixel = frame[(160 + y) * 800 + 620 + x];
        if (radius < .94) check(pixel == orange);
        if (radius > 1.06) check(pixel != orange);
    }
    // Circle centre is filled; corners are outside. Grid spacing is equal in X/Y.
    check(frame[210 * 800 + 510] == orange && frame[160 * 800 + 460] != orange);
    const uint16_t grid = lv_color_to_u16(lv_color_hex(0x3b3730));
    for (int x = 420; x <= 760; x += 20) check(frame[305 * 800 + x] == grid);
    for (int y = 120; y <= 400; y += 20) check(frame[y * 800 + 785] == grid);
    FILE *image = fopen("diagnostics.ppm", "wb");
    check(image != nullptr);
    fprintf(image, "P6\n800 480\n255\n");
    for (auto pixel : frame) {
        const unsigned char rgb[] = {static_cast<unsigned char>(((pixel >> 11) & 31) * 255 / 31),
            static_cast<unsigned char>(((pixel >> 5) & 63) * 255 / 63),
            static_cast<unsigned char>((pixel & 31) * 255 / 31)};
        fwrite(rgb, 1, 3, image);
    }
    fclose(image);
    tap(690, 45); tap(140, 430); // Warm both screens and their draw caches.
    lv_mem_monitor_t before;
    lv_mem_monitor(&before);
    for (int i = 0; i < 10; ++i) {
        tap(690, 45); check(lv_screen_active() == settings);
        tap(140, 430); check(lv_screen_active() == diagnostics);
    }
    lv_mem_monitor_t after;
    lv_mem_monitor(&after);
    check(after.free_size == before.free_size);
    tap(690, 45);
    tap(200, 120); check(lv_screen_active() != settings); // Editor
    tap(500, 40); check(lv_screen_active() == settings); // Cancel
    tap(620, 430); check(state == veyra::ConnectionState::Online);
    tap(365, 430); // Pairing screen
    auto *setup = lv_screen_active(); check(setup != settings);
    tap(620, 430); check(state == veyra::ConnectionState::Pairing);
    for (int i = 0; i < 10; ++i) pump();
    lv_mem_monitor_t pairingBefore; lv_mem_monitor(&pairingBefore);
    for (int i = 0; i < 10; ++i) {
        tap(140, 430); check(state == veyra::ConnectionState::SetupAP);
        tap(620, 430); check(state == veyra::ConnectionState::Pairing);
        for (int j = 0; j < 8; ++j) pump();
    }
    lv_mem_monitor_t pairingAfter; lv_mem_monitor(&pairingAfter);
    check(pairingBefore.free_size == pairingAfter.free_size);
    printf("Pairing screen pool free: %zu bytes\n", pairingAfter.free_size);
    FILE *qrImage = fopen("pairing.ppm", "wb"); check(qrImage);
    fprintf(qrImage, "P6\n800 480\n255\n");
    for (auto pixel : frame) {
        const unsigned char rgb[] = {static_cast<unsigned char>(((pixel >> 11) & 31) * 255 / 31),
            static_cast<unsigned char>(((pixel >> 5) & 63) * 255 / 63),
            static_cast<unsigned char>((pixel & 31) * 255 / 31)};
        fwrite(rgb, 1, 3, qrImage);
    }
    fclose(qrImage);
    tap(690, 45); check(lv_screen_active() == settings);
    tap(690, 45); check(lv_screen_active() == home);
    lv_mem_monitor_t memory;
    lv_mem_monitor(&memory);
    check(memory.free_size > 40 * 1024);
    printf("Geometry, touch navigation, editor and demo passed; pool free: %zu bytes\n", memory.free_size);
}
