#include "pictures.h"

#include <Arduino.h>

#include <mutex>

#include "config.h"

namespace {

std::mutex mutex;
SemaphoreHandle_t published;
PicturePtr newest;
PicturePtr streamed;
uint32_t streamedAt = 0;

PicturePtr takeNewest() {
  std::lock_guard<std::mutex> lock(mutex);
  return newest;
}

}  // namespace

bool picturesBegin() {
  published = xSemaphoreCreateBinary();
  return published != nullptr;
}

void picturesPublish(PicturePtr picture) {
  {
    std::lock_guard<std::mutex> lock(mutex);
    newest = std::move(picture);
  }
  xSemaphoreGive(published);
}

PicturePtr picturesWaitForNext(uint32_t lastNumber, uint32_t waitMs) {
  const uint32_t startedAt = millis();
  for (;;) {
    PicturePtr picture = takeNewest();
    if (picture && picture->number != lastNumber) return picture;

    const uint32_t waited = millis() - startedAt;
    if (waited >= waitMs) return nullptr;
    xSemaphoreTake(published, pdMS_TO_TICKS(waitMs - waited));
  }
}

void picturesMarkStreamed(PicturePtr picture) {
  std::lock_guard<std::mutex> lock(mutex);
  streamed = std::move(picture);
  streamedAt = millis();
}

PicturePtr picturesLatest() {
  std::lock_guard<std::mutex> lock(mutex);
  const uint32_t now = millis();
  if (now - streamedAt >= STREAM_UNREAD_MS) streamed = nullptr;

  if (!newest || now - newest->capturedMs >= PICTURE_TOO_OLD_MS) return nullptr;
  return streamed ? streamed : newest;
}
