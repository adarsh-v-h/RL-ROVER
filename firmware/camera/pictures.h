#pragma once

#include <cstdint>
#include <cstdlib>
#include <memory>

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

bool picturesBegin();
void picturesPublish(PicturePtr picture);

PicturePtr picturesWaitForNext(uint32_t lastNumber, uint32_t waitMs);
void picturesMarkStreamed(PicturePtr picture);

PicturePtr picturesLatest();
