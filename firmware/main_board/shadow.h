#pragma once

#include "messages.h"

// Runs the math model on the camera's newest image, as fast as it can up to 10 times a second.
// Its decisions are only reported. They never reach the motors.

using ShadowDecisionFn = void (*)(const ShadowDecision&);

struct ShadowStatus {
  ShadowDecision last;
  uint32_t images;
  uint32_t imagesPerSecond;
  const char* error;
};

bool shadowBegin(ShadowDecisionFn report);
void shadowSetMaxSpeed(int speed);
ShadowStatus shadowNow();
