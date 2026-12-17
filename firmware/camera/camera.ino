// Camera board of the rover: AI-Thinker ESP32-CAM with an OV3660 sensor.
// One task takes and numbers every picture. Two web servers send copies of them.
// Board settings and tests: firmware/README.md. Values to change on the day: config.h.

#include "capture.h"
#include "config.h"
#include "pictures.h"
#include "servers.h"
#include "wifi_link.h"

void captureTask(void*) {
  uint32_t lastNumber = 0;
  for (;;) {
    const uint32_t startedAt = millis();
    if (auto picture = captureTake()) {
      picture->number = ++lastNumber;
      picturesPublish(picture);
    } else {
      Serial.println("[CAMERA] No valid picture.");
    }
    const uint32_t elapsed = millis() - startedAt;
    vTaskDelay(pdMS_TO_TICKS(elapsed < PICTURE_INTERVAL_MS ? PICTURE_INTERVAL_MS - elapsed : 1));
  }
}

void requireStarted(bool started, const char* part) {
  while (!started) {
    Serial.printf("[ERROR] The %s did not start. Press reset.\n", part);
    delay(2000);
  }
}

void setup() {
  Serial.begin(115200);
  Serial.println();
  Serial.println("ROVER CAMERA");

  requireStarted(captureBegin(), "camera");
  requireStarted(picturesBegin(), "picture store");
  requireStarted(xTaskCreatePinnedToCore(captureTask, "capture", 8192, nullptr, 1, nullptr, 1) == pdPASS, "capture task");

  wifiConnect();
  requireStarted(serversBegin(), "web servers");

  Serial.println("CAMERA READY");
  Serial.println("Test page: http://192.168.4.50/");
  Serial.println("Stream:    http://192.168.4.50/stream");
  Serial.println("Latest:    http://192.168.4.50:81/latest");
}

void loop() {
  wifiKeep();
  delay(100);
}
