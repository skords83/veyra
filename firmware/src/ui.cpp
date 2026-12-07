#include "connection.hpp"
#include "ota.hpp"
#include "ui.hpp"
#include "panel_geometry.h"
#include "geometry/circle_mask.h"

#include <lvgl.h>
#include <cstdio>
#include <cstring>

extern "C" {
extern const lv_font_t veyra_panel_18;
extern const lv_font_t veyra_panel_22;
extern const lv_font_t veyra_panel_28;
extern const lv_font_t veyra_panel_36;
extern const lv_font_t veyra_panel_48;
extern const lv_font_t veyra_panel_latin_18;
extern const lv_font_t veyra_panel_latin_22;
extern const lv_font_t veyra_panel_latin_28;
}

namespace veyra {
namespace {
constexpr uint32_t background = 0x161513;
constexpr uint32_t panel = 0x201e1b;
constexpr uint32_t fieldColor = 0x191816;
constexpr uint32_t edge = 0x3b3730;
constexpr uint32_t ink = 0xf6f0e7;
constexpr uint32_t muted = 0xbdb1a4;
constexpr uint32_t accent = 0xffad68;
constexpr uint32_t success = 0xa8cc9c;

lv_font_t font18 = veyra_panel_18;
lv_font_t font22 = veyra_panel_22;
lv_font_t font28 = veyra_panel_28;

struct Field {
    const char *name;
    char *value;
    size_t capacity;
    bool secret;
};

Settings draft;
Field fields[] = {
    {"WLAN-Name", draft.ssid, sizeof(draft.ssid), false},
    {"WLAN-Passwort", draft.password, sizeof(draft.password), true},
    {"Veyra-Server", draft.server, sizeof(draft.server), false},
    {"Geräteschlüssel", draft.key, sizeof(draft.key), true},
};

lv_obj_t *home;
lv_obj_t *settings;
lv_obj_t *editor;
lv_obj_t *diagnostics;
lv_obj_t *setupScreen;
lv_obj_t *setupText;
lv_obj_t *setupStatus;
lv_obj_t *qr;
lv_obj_t *homeStatus;
lv_obj_t *settingsStatus;
lv_obj_t *fieldLabels[4];
lv_obj_t *editorTitle;
lv_obj_t *editorInput;
lv_obj_t *editorError;
Field *editing;
bool validationShown;
bool refreshNeeded = true;

lv_obj_t *surface(lv_obj_t *parent, int x, int y, int w, int h, uint32_t color, int radius) {
    auto *obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    if (parent) {
        lv_obj_set_pos(obj, x, y);
        lv_obj_set_size(obj, w, h);
    }
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_radius(obj, radius, 0);
    return obj;
}

lv_obj_t *label(lv_obj_t *parent, const char *text, int x, int y, const lv_font_t *font,
                uint32_t color = ink) {
    auto *obj = lv_label_create(parent);
    lv_label_set_text(obj, text);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    return obj;
}

lv_obj_t *button(lv_obj_t *parent, const char *title, int x, int y, int width, int height,
                 bool primary, lv_event_cb_t action, void *data = nullptr) {
    auto *obj = lv_button_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, width, height);
    lv_obj_set_style_radius(obj, 12, 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(primary ? accent : panel), 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(primary ? 0xf39b54 : edge), LV_STATE_PRESSED);
    lv_obj_set_style_border_width(obj, 1, 0);
    lv_obj_set_style_border_color(obj, lv_color_hex(primary ? accent : edge), 0);
    lv_obj_add_event_cb(obj, action, LV_EVENT_CLICKED, data);
    auto *name = label(obj, title, 0, 0, &font18, primary ? background : ink);
    lv_obj_center(name);
    return obj;
}

void refreshFields() {
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        const auto &field = fields[i];
        const char *text = field.value;
        if (field.secret && *text) text = "********";
        if (!*text) text = "Eingeben";
        lv_label_set_text(fieldLabels[i], text);
    }
}

void showSettings(lv_event_t *) {
    draft = savedSettings();
    validationShown = false;
    refreshNeeded = true;
    refreshFields();
    lv_screen_load(settings);
}

void showHome(lv_event_t *) {
    validationShown = false;
    refreshNeeded = true;
    lv_screen_load(home);
}

void editField(lv_event_t *event) {
    editing = static_cast<Field *>(lv_event_get_user_data(event));
    lv_label_set_text(editorTitle, editing->name);
    lv_label_set_text(editorError, "");
    lv_textarea_set_password_mode(editorInput, editing->secret);
    lv_textarea_set_max_length(editorInput, editing->capacity - 1);
    lv_textarea_set_text(editorInput, editing->value);
    lv_screen_load(editor);
}

void closeEditor(bool accept) {
    if (accept) {
        const char *text = lv_textarea_get_text(editorInput);
        if (strlen(text) >= editing->capacity) {
            lv_label_set_text(editorError, "Eingabe ist zu lang.");
            return;
        }
        snprintf(editing->value, editing->capacity, "%s", text);
        validationShown = false;
        refreshNeeded = true;
        refreshFields();
    }
    lv_textarea_set_text(editorInput, "");
    lv_screen_load(settings);
}

void testConnection(lv_event_t *) {
#ifdef VEYRA_DEMO
    saveAndTest(draft);
#else
    if (const char *error = validate(draft)) {
        validationShown = true;
        lv_obj_set_style_text_color(settingsStatus, lv_color_hex(accent), 0);
        lv_label_set_text(settingsStatus, error);
        return;
    }
    validationShown = false;
    refreshNeeded = true;
    saveAndTest(draft);
#endif
}

void refreshStatus(lv_timer_t *) {
    const auto info = setupInfo();
    static SetupInfo previousInfo{};
    if (memcmp(&info, &previousInfo, sizeof(info)) != 0) {
        const bool newCode = info.code[0] && strcmp(info.code, previousInfo.code) != 0;
        previousInfo = info;
        if (newCode) lv_screen_load(setupScreen);
        char text[320];
        if (info.ssid[0]) {
            snprintf(text, sizeof(text), "WLAN: %s\nPasswort: %s\n\nIm Browser öffnen:\nhttp://192.168.4.1\n\nWLAN und Veyra-Adresse eingeben.", info.ssid, info.password);
            lv_screen_load(setupScreen);
        } else {
            snprintf(text, sizeof(text), "Lokale IP: %s\n\nKopplungscode: %s\n\nQR-Code scannen und den Code\nin Veyra vergleichen.\nGerätenamen vergeben und bestätigen.", info.ip[0] ? info.ip : "—", info.code[0] ? info.code : "—");
        }
        lv_label_set_text(setupText, text);
        if (info.url[0]) {
            lv_obj_remove_flag(qr, LV_OBJ_FLAG_HIDDEN);
            if (lv_qrcode_update(qr, info.url, strlen(info.url)) != LV_RESULT_OK) {
                lv_obj_add_flag(qr, LV_OBJ_FLAG_HIDDEN);
            } else {
                // Compress the I1 bitmap in place: no RGB transform layer (~100 KiB).
                auto *buffer = lv_canvas_get_draw_buf(qr);
                constexpr int width = 220;
                constexpr int corrected = int(width * geometry::xFactor);
                constexpr int margin = (width - corrected) / 2;
                unsigned char row[32];
                for (int y = 0; y < width; ++y) {
                    auto *pixels = buffer->data + 8 + y * buffer->header.stride;
                    memcpy(row, pixels, (width + 7) / 8);
                    memset(pixels, 0, (width + 7) / 8);
                    for (int x = 0; x < corrected; ++x) {
                        int source = x * width / corrected;
                        if (row[source / 8] & (0x80 >> (source % 8)))
                            pixels[(x + margin) / 8] |= 0x80 >> ((x + margin) % 8);
                    }
                }
                lv_obj_invalidate(qr);
            }
        } else lv_obj_add_flag(qr, LV_OBJ_FLAG_HIDDEN);
    }
    lv_label_set_text(setupStatus, statusText(connectionState()));
    static auto previousState = ConnectionState::Unconfigured;
    const auto state = connectionState();
    const auto ota = otaDisplay();
    static char previousOta[96]{};
    bool otaChanged = strcmp(previousOta, ota.text) != 0;
    strcpy(previousOta, ota.text);
    if (state == previousState && !refreshNeeded && !otaChanged) return;
    previousState = state;
    refreshNeeded = false;
    const auto color = lv_color_hex(state == ConnectionState::Online ? success : accent);
    lv_label_set_text(homeStatus, ota.text[0] ? ota.text : statusText(state));
    lv_obj_set_style_text_color(homeStatus, color, 0);
    if (!validationShown) {
        lv_label_set_text(settingsStatus, statusText(state));
        lv_obj_set_style_text_color(settingsStatus, color, 0);
    }
}

void buildHome() {
    home = surface(nullptr, 0, 0, 0, 0, background, 0);
    label(home, "Veyra", 32, 24, &veyra_panel_36, accent);
    button(home, "Einstellungen", 570, 23, 198, 56, false, showSettings);

    auto *weight = surface(home, 32, 104, 455, 259, panel, 18);
    label(weight, "Gewicht", 25, 24, &font22, muted);
    label(weight, "-- g", 25, 83, &veyra_panel_48);
    label(weight, "Wägesensor noch nicht aktiv", 25, 201, &font18, muted);

    auto *nfc = surface(home, 505, 104, 263, 259, panel, 18);
    label(nfc, "NFC", 24, 24, &font22, muted);
    label(nfc, "Inaktiv", 24, 91, &font28);
    label(nfc, "Leser noch nicht aktiv", 24, 201, &font18, muted);

    auto *connection = surface(home, 32, 383, 736, 68, panel, 16);
    homeStatus = label(connection, "", 24, 20, &font22, accent);
#ifdef VEYRA_DEMO
    label(home, "Demo", 174, 42, &font18, muted);
#endif
}

// Draw in native screen pixels. Inclusive LVGL coordinates make 100 pixels
// span x..x+99; no object padding, layout or transforms affect these shapes.
void drawDiagnostics(lv_event_t *event) {
    auto *layer = lv_event_get_layer(event);
    auto rect = [layer](int x, int y, int w, int h, uint32_t color, int radius = 0) {
        lv_draw_rect_dsc_t dsc;
        lv_draw_rect_dsc_init(&dsc);
        dsc.bg_color = lv_color_hex(color);
        dsc.bg_opa = LV_OPA_COVER;
        dsc.radius = radius;
        lv_area_t area = {x, y, x + w - 1, y + h - 1};
        lv_draw_rect(layer, &dsc, &area);
    };
    for (int x = 0; x < 800; x += 20) rect(x, 0, 1, 480, edge);
    for (int y = 0; y < 480; y += 20) rect(0, y, 800, 1, edge);
    // Outer boundary exposes cropping at all four edges.
    rect(0, 0, 800, 1, muted);
    rect(0, 479, 800, 1, muted);
    rect(0, 0, 1, 480, muted);
    rect(799, 0, 1, 480, muted);
    rect(140, 160, 100, 100, ink);
    rect(300, 160, geometry::horizontal(100), 100, ink);
    rect(460, 160, 100, 100, accent, LV_RADIUS_CIRCLE);
    static const lv_image_dsc_t circle = [] {
        lv_image_dsc_t image{};
        image.header.magic = LV_IMAGE_HEADER_MAGIC;
        image.header.cf = LV_COLOR_FORMAT_A8;
        image.header.w = circleWidth;
        image.header.h = circleHeight;
        image.header.stride = circleWidth;
        image.data_size = sizeof(circleMask);
        image.data = circleMask;
        return image;
    }();
    lv_draw_image_dsc_t image;
    lv_draw_image_dsc_init(&image);
    image.src = &circle;
    image.recolor = lv_color_hex(accent);
    lv_area_t circleArea = {620, 160, 620 + circleWidth - 1, 259};
    lv_draw_image(layer, &image, &circleArea);
    rect(80, 100, 601, 1, ink);
    rect(80, 100, 1, 301, ink);
    for (int offset = 0; offset <= 600; offset += 10)
        rect(80 + offset, 100, 1, offset % 100 == 0 ? 14 : 6, ink);
    for (int offset = 0; offset <= 300; offset += 10)
        rect(80, 100 + offset, offset % 100 == 0 ? 14 : 6, 1, ink);
}

void showDiagnostics(lv_event_t *) {
    if (!diagnostics) {
        diagnostics = surface(nullptr, 0, 0, 0, 0, background, 0);
        lv_obj_add_event_cb(diagnostics, drawDiagnostics, LV_EVENT_DRAW_MAIN, nullptr);
        label(diagnostics, "Displaydiagnose", 32, 24, &font28);
        button(diagnostics, "Zurück", 630, 22, 138, 52, false,
               [](lv_event_t *) { lv_screen_load(settings); });
        for (int offset = 0; offset <= 600; offset += 100) {
            char text[8];
            snprintf(text, sizeof(text), "%d", offset);
            label(diagnostics, text, 80 + offset - 8, 76, &font18);
        }
        for (int offset = 0; offset <= 300; offset += 100) {
            char text[8];
            snprintf(text, sizeof(text), "%d", offset);
            label(diagnostics, text, 32, 100 + offset, &font18);
        }
        label(diagnostics, "Original", 140, 128, &font18);
        label(diagnostics, "Korrigiert", 300, 128, &font18);
        label(diagnostics, "Original", 460, 128, &font18);
        label(diagnostics, "Korrigiert", 620, 128, &font18);
        label(diagnostics, "100 x 100 px", 132, 274, &font18);
        char dimensions[32];
        snprintf(dimensions, sizeof(dimensions), "%d x 100 px", geometry::horizontal(100));
        label(diagnostics, dimensions, 292, 274, &font18);
        label(diagnostics, "100 x 100 px", 452, 274, &font18);
        label(diagnostics, dimensions, 612, 274, &font18);
        label(diagnostics, "18 px ÄÖÜ äöü ß", 132, 320, &font18);
        label(diagnostics, "22 px AV Wä", 360, 320, &font22);
        label(diagnostics, "28 px Äöß", 570, 320, &font28);
        char factor[80];
        snprintf(factor, sizeof(factor), "800 x 480 | X-Faktor %.5f | Raster 20 px", geometry::xFactor);
        label(diagnostics, factor, 132, 370, &font18);
        label(diagnostics, "Formen am Display messen. Hardwareprüfung ausstehend.", 100, 426, &font18);
    }
    lv_screen_load(diagnostics);
}

void buildSetup() {
    setupScreen = surface(nullptr, 0, 0, 0, 0, background, 0);
    label(setupScreen, "WLAN und Kopplung", 32, 24, &veyra_panel_36);
    button(setupScreen, "Zurück", 630, 22, 138, 52, false,
           [](lv_event_t *) { lv_screen_load(settings); });
    setupText = label(setupScreen, "WLAN und Server unter Einstellungen eingeben.\nOder den temporären WLAN-Zugang starten.", 32, 105, &font18);
    lv_obj_set_width(setupText, 440);
    setupStatus = label(setupScreen, "", 32, 364, &font18, accent);
    qr = lv_qrcode_create(setupScreen);
    lv_qrcode_set_size(qr, 220);
    lv_qrcode_set_dark_color(qr, lv_color_black());
    lv_qrcode_set_light_color(qr, lv_color_white());
    lv_obj_set_pos(qr, 528, 116);
    lv_obj_set_style_border_width(qr, 20, 0);
    lv_obj_set_style_border_color(qr, lv_color_white(), 0);
    lv_obj_add_flag(qr, LV_OBJ_FLAG_HIDDEN);
    button(setupScreen, "WLAN einrichten", 32, 408, 230, 54, false,
           [](lv_event_t *) { startWifiSetup(); });
    button(setupScreen, "Neu koppeln", 484, 408, 284, 54, true,
           [](lv_event_t *) {
               if (!beginPairing(draft)) {
                   lv_label_set_text(setupText, "Bitte zuerst WLAN und eine gültige\nHTTPS-Serveradresse unter Einstellungen\neingeben.");
               }
           });
}

void buildSettings() {
    settings = surface(nullptr, 0, 0, 0, 0, background, 0);
    label(settings, "Einstellungen", 32, 24, &veyra_panel_36);
    button(settings, "Zurück", 630, 22, 138, 52, false, showHome);
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        auto *row = button(settings, fields[i].name, 32, 91 + i * 66,
                           736, 58, false, editField, &fields[i]);
        auto *name = lv_obj_get_child(row, 0);
        lv_obj_align(name, LV_ALIGN_LEFT_MID, 18, 0);
        fieldLabels[i] = label(row, "", 0, 0, &font18, muted);
        lv_obj_set_width(fieldLabels[i], 490);
        lv_label_set_long_mode(fieldLabels[i], LV_LABEL_LONG_DOT);
        lv_obj_set_style_text_align(fieldLabels[i], LV_TEXT_ALIGN_RIGHT, 0);
        lv_obj_align(fieldLabels[i], LV_ALIGN_RIGHT_MID, -22, 0);
    }
    settingsStatus = label(settings, "", 32, 368, &font18, accent);
#ifdef VEYRA_DEMO
    const char *action = "Verbindung simulieren";
#else
    const char *action = "Speichern und testen";
#endif
    button(settings, "Kopplung", 277, 408, 190, 54, false,
           [](lv_event_t *) { lv_screen_load(setupScreen); });
    button(settings, "Displaydiagnose", 32, 408, 230, 54, false, showDiagnostics);
    button(settings, action, 484, 408, 284, 54, true, testConnection);
}

void buildEditor() {
    editor = surface(nullptr, 0, 0, 0, 0, background, 0);
    editorTitle = label(editor, "", 32, 24, &font28);
    button(editor, "Abbrechen", 438, 17, 152, 49, false,
           [](lv_event_t *) { closeEditor(false); });
    button(editor, "Übernehmen", 606, 17, 162, 49, true,
           [](lv_event_t *) { closeEditor(true); });

    editorInput = lv_textarea_create(editor);
    lv_obj_set_pos(editorInput, 32, 84);
    lv_obj_set_size(editorInput, 736, 56);
    lv_textarea_set_one_line(editorInput, true);
    lv_textarea_set_password_show_time(editorInput, 0);
    lv_obj_set_style_text_font(editorInput, &font18, 0);
    lv_obj_set_style_bg_color(editorInput, lv_color_hex(fieldColor), 0);
    lv_obj_set_style_text_color(editorInput, lv_color_hex(ink), 0);
    lv_obj_set_style_border_color(editorInput, lv_color_hex(edge), 0);
    lv_obj_set_style_radius(editorInput, 12, 0);
    editorError = label(editor, "", 32, 153, &font18, accent);

    auto *keyboard = lv_keyboard_create(editor);
    lv_obj_set_size(keyboard, 800, 284);
    lv_obj_align(keyboard, LV_ALIGN_BOTTOM_MID, 0, 0);
    lv_obj_set_style_bg_color(keyboard, lv_color_hex(background), 0);
    lv_obj_set_style_pad_all(keyboard, 12, 0);
    lv_obj_set_style_bg_color(keyboard, lv_color_hex(panel), LV_PART_ITEMS);
    constexpr auto items = static_cast<lv_style_selector_t>(LV_PART_ITEMS);
    lv_obj_set_style_bg_color(keyboard, lv_color_hex(edge), items | LV_STATE_CHECKED);
    lv_obj_set_style_bg_color(keyboard, lv_color_hex(0x30251d), items | LV_STATE_PRESSED);
    lv_obj_set_style_text_color(keyboard, lv_color_hex(accent), items | LV_STATE_CHECKED);
    lv_obj_set_style_text_color(keyboard, lv_color_hex(ink), LV_PART_ITEMS);
    lv_obj_set_style_text_font(keyboard, &font18, LV_PART_ITEMS);
    lv_obj_set_style_border_width(keyboard, 0, LV_PART_ITEMS);
    lv_keyboard_set_textarea(keyboard, editorInput);
    lv_obj_add_event_cb(keyboard, [](lv_event_t *) { closeEditor(true); }, LV_EVENT_READY, nullptr);
    lv_obj_add_event_cb(keyboard, [](lv_event_t *) { closeEditor(false); }, LV_EVENT_CANCEL, nullptr);
}
}

void showInterface() {
    font18.fallback = &veyra_panel_latin_18;
    font22.fallback = &veyra_panel_latin_22;
    font28.fallback = &veyra_panel_latin_28;
    buildHome();
    buildSettings();
    buildSetup();
    buildEditor();
    refreshStatus(nullptr);
    lv_screen_load(home);
    lv_timer_create(refreshStatus, 250, nullptr);
}
}
