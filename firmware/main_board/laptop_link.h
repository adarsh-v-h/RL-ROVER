#pragma once

#include "messages.h"


using LaptopCommandFn = void (*)(const LaptopCommand&);

bool linkBegin(LaptopCommandFn onCommand);

// These only put the message in a queue, so they never wait and may be called from any task.
void linkSendMotors(const MotorReport& report);
void linkSendShadow(const ShadowDecision& decision);
