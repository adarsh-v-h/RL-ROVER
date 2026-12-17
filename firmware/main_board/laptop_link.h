#pragma once

#include "messages.h"

// The WebSocket to the laptop. The messages are in docs/BUILD_PLAN.md.

using LaptopCommandFn = void (*)(const LaptopCommand&);

// `onCommand` gets every valid command, with both powers at 0 for a stop.
bool linkBegin(LaptopCommandFn onCommand);

// These only put the message in a queue, so they never wait and may be called from any task.
void linkSendMotors(const MotorReport& report);
void linkSendShadow(const ShadowDecision& decision);
