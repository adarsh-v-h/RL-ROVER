#pragma once

#include <memory>

#include "pictures.h"


bool captureBegin();

std::shared_ptr<Picture> captureTake();
