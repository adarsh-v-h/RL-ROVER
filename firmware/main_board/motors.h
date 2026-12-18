#pragma once

#include "messages.h"

// Every function may be called from any task.

using MotorReportFn = void (*)(const MotorReport&);

bool motorsBegin(MotorReportFn report);

bool motorsFromLaptop(std::optional<uint32_t> seq, int left, int right);

bool motorsFromDashboard(int left, int right);

void motorsDashboardRelease();

void motorsDashboardStop();

MotorReport motorsNow();
