#pragma once

#include <cstdint>
#include <cstdlib>
#include <memory>

// A picture never changes after it is published. Its memory is freed when nobody holds it any more,
// so a server can send one while the next is taken.
struct Picture {
  uint8_t* jpeg = nullptr;
  size_t length = 0;
  uint32_t number = 0;
  uint32_t capturedMs = 0;

  Picture() = default;
  Picture(const Picture&) = delete;
  Picture& operator=(const Picture&) = delete;
  ~Picture() { free(jpeg); }
};

using PicturePtr = std::shared_ptr<const Picture>;

// Holds the newest picture and the last one that went out on the stream.
bool picturesBegin();
void picturesPublish(PicturePtr picture);

// Waits for a picture with another number than `lastNumber`. Null when none comes in time. Only the stream calls this.
PicturePtr picturesWaitForNext(uint32_t lastNumber, uint32_t waitMs);
void picturesMarkStreamed(PicturePtr picture);

// The picture for /latest, or null when there is none.
PicturePtr picturesLatest();
