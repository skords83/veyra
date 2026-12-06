#include "connection.hpp"
#include "display.hpp"
#include "ui.hpp"

#include <Arduino.h>
#include <lvgl.h>

namespace {
bool displayReady;
}

void setup() {
    Serial.begin(115200);
    displayReady = veyra::startDisplay();
    if (!displayReady) {
        Serial.println("Veyra: Initialisierung von Display, Touch oder PSRAM fehlgeschlagen");
        return;
    }
    veyra::startConnection();
    veyra::showInterface();
}

void loop() {
    if (displayReady) lv_timer_handler();
    delay(5);
}
