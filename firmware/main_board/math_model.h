#pragma once

#include <cstddef>

#include "messages.h"

// The rover's own model as the team received it. It scores the left, centre and right of the lowest quarter
// of the image and picks one. It only fills `result`, all but the image number; nothing here moves the rover.
// It remembers the last choice and how often everything was crowded, so call it from one task only.
bool analyseJpegFrame(uint8_t *data, size_t length, int maxSpeed, ShadowDecision &result);
