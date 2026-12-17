#include "shadow.h"

#include <Arduino.h>
#include <HTTPClient.h>
#include <WiFi.h>

#include <atomic>

#include "config.h"
#include "math_model.h"

namespace {

enum class Fetch { NewImage, SameImage, Failed };

constexpr ShadowStatus NOTHING_YET{{0, "", "WAITING", 0, 0, 0, 0, 0, 0, 0}, 0, 0, ""};

uint8_t jpegBuffer[JPEG_BUFFER_SIZE];
size_t jpegLength = 0;
ShadowDecisionFn giveDecision;
QueueHandle_t statusBox;
std::atomic<int> maxSpeed{START_SPEED};

// Fills jpegBuffer. `image` goes in as the last analysed number and comes out as the new one.
Fetch fetchLatest(HTTPClient& http, WiFiClient& connection, uint32_t& image, const char*& error) {
  http.begin(connection, CAMERA_LATEST_URL);
  const int code = http.GET();
  const int size = http.getSize();
  const String number = http.header("X-Image-Number");

  error = "";
  if (code < 0) {
    error = "No answer from the camera. Check its power and Wi-Fi.";
  } else if (code != HTTP_CODE_OK) {
    error = "The camera has no image.";
  } else if (number.isEmpty()) {
    error = "The camera sent no image number. Check its program.";
  } else if (size <= 0 || size > (int)JPEG_BUFFER_SIZE) {
    error = "The camera image is too large.";
  } else {
    jpegLength = http.getStream().readBytes(jpegBuffer, size);
    if (jpegLength != (size_t)size) error = "The camera image did not arrive completely.";
  }
  http.end();

  if (error[0] != '\0') {
    connection.stop();
    return Fetch::Failed;
  }
  const uint32_t newest = strtoul(number.c_str(), nullptr, 10);
  if (newest == image) return Fetch::SameImage;
  image = newest;
  return Fetch::NewImage;
}

void waitUntil(uint32_t startedAt, uint32_t length) {
  const uint32_t elapsed = millis() - startedAt;
  vTaskDelay(pdMS_TO_TICKS(elapsed < length ? length - elapsed : 1));
}

void shadowTask(void*) {
  WiFiClient connection;
  HTTPClient http;
  http.setReuse(true);
  http.setConnectTimeout(CAMERA_CONNECT_MS);
  http.setTimeout(CAMERA_ANSWER_MS);
  const char* headers[] = {"X-Image-Number"};
  http.collectHeaders(headers, 1);

  ShadowStatus status = NOTHING_YET;
  uint32_t image = 0;
  uint32_t secondStartedAt = millis();
  uint32_t imagesBefore = 0;

  for (;;) {
    const uint32_t startedAt = millis();
    const Fetch fetched = fetchLatest(http, connection, image, status.error);

    if (fetched == Fetch::NewImage) {
      ShadowDecision decision{};
      if (analyseJpegFrame(jpegBuffer, jpegLength, maxSpeed, decision)) {
        decision.image = image;
        giveDecision(decision);
        status.last = decision;
        status.images++;
      } else {
        status.error = "The camera image could not be decoded.";
      }
    }

    if (millis() - secondStartedAt >= 1000) {
      status.imagesPerSecond = status.images - imagesBefore;
      imagesBefore = status.images;
      secondStartedAt = millis();
    }
    xQueueOverwrite(statusBox, &status);

    if (fetched == Fetch::NewImage) waitUntil(startedAt, ANALYSIS_INTERVAL_MS);
    if (fetched == Fetch::SameImage) vTaskDelay(pdMS_TO_TICKS(SAME_IMAGE_WAIT_MS));
    if (fetched == Fetch::Failed) vTaskDelay(pdMS_TO_TICKS(CAMERA_RETRY_MS));
  }
}

}  // namespace

bool shadowBegin(ShadowDecisionFn report) {
  giveDecision = report;
  statusBox = xQueueCreate(1, sizeof(ShadowStatus));
  if (!statusBox) return false;
  xQueueOverwrite(statusBox, &NOTHING_YET);
  return xTaskCreatePinnedToCore(shadowTask, "shadow", 10000, nullptr, SHADOW_TASK_PRIORITY, nullptr, SHADOW_TASK_CORE) == pdPASS;
}

void shadowSetMaxSpeed(int speed) {
  maxSpeed = speed;
}

ShadowStatus shadowNow() {
  ShadowStatus status;
  xQueuePeek(statusBox, &status, 0);
  return status;
}
