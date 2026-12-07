#include "connection.hpp"
#include "ota.hpp"
#include "display.hpp"
#include "ui.hpp"

#include <Arduino.h>
#include <lvgl.h>

namespace {
bool displayReady;
}

void setup() {
    Serial.begin(115200);
    veyra::otaBootStart();
    displayReady = veyra::startDisplay();
    if (!displayReady) {
        Serial.println("Veyra: Initialisierung von Display, Touch oder PSRAM fehlgeschlagen");
        veyra::otaBootTick(false);
        return;
    }
    veyra::startConnection();
    veyra::showInterface();
}

void loop() {
    if (displayReady) lv_timer_handler();
    veyra::otaBootTick(displayReady);
    delay(5);
}
