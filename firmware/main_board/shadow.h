#pragma once

#include "messages.h"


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
