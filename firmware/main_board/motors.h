#pragma once

#include "messages.h"

// The only part that moves the motors. Positive power is forward, -255 to 255.
// Every function may be called from any task.

using MotorReportFn = void (*)(const MotorReport&);

// Starts the motor timeout. Each reply and each change is given to `report`.
bool motorsBegin(MotorReportFn report);

// False when a dashboard stop still holds and the command was ignored.
bool motorsFromLaptop(std::optional<uint32_t> seq, int left, int right);

// False when the laptop has the motors or a dashboard stop still holds.
bool motorsFromDashboard(int left, int right);

void motorsDashboardStop();

MotorReport motorsNow();
