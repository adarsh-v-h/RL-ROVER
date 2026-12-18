#pragma once

#include <cstddef>

#include "messages.h"

// It remembers the last choice and how often everything was crowded, so call it from one task only.
bool analyseJpegFrame(uint8_t *data, size_t length, int maxSpeed, ShadowDecision &result);
