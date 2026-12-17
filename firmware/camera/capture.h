#pragma once

#include <memory>

#include "pictures.h"

// The OV3660 sensor. It gives JPEG directly, or RGB565 that is turned into JPEG here when that does not start.

bool captureBegin();

// Null when the sensor gave no valid picture. The number is still 0.
std::shared_ptr<Picture> captureTake();
