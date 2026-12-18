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
  Serial.printf("Test page: http://%s:%u/\n", CAMERA_ADDRESS_TEXT, STREAM_PORT);
  Serial.printf("Stream:    http://%s:%u/stream\n", CAMERA_ADDRESS_TEXT, STREAM_PORT);
  Serial.printf("Latest:    http://%s:%u/latest\n", CAMERA_ADDRESS_TEXT, LATEST_PORT);
}

void loop() {
  wifiKeep();
  delay(100);
}
