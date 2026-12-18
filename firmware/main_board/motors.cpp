#include "motors.h"

#include <Arduino.h>

#include <mutex>

#include "config.h"

namespace {

struct MotorPins {
  uint8_t pwm;
  uint8_t in1;
  uint8_t in2;
};

constexpr MotorPins LEFT_MOTOR{PIN_LEFT_PWM, PIN_LEFT_IN1, PIN_LEFT_IN2};
constexpr MotorPins RIGHT_MOTOR{PIN_RIGHT_PWM, PIN_RIGHT_IN1, PIN_RIGHT_IN2};

// A stretch of time after an event. The motor task closes it, so it cannot open again when millis() wraps around.
struct Period {
  uint32_t length;
  uint32_t startedAt = 0;
  bool open = false;

  void start(uint32_t now) {
    startedAt = now;
    open = true;
  }

  bool isOpen(uint32_t now) {
    if (now - startedAt >= length) open = false;
    return open;
  }
};

std::mutex mutex;
MotorReportFn sendReport;
MotorReport current{std::nullopt, 0, 0, DrivenBy::Timeout};
uint32_t lastCommandAt = 0;
Period stopHold{DASHBOARD_STOP_HOLD_MS};
Period laptopActive{LAPTOP_ACTIVE_MS};

void writeMotor(const MotorPins& pins, int power) {
  if (MOTORS_REVERSED) power = -power;
  digitalWrite(pins.in1, power > 0 ? HIGH : LOW);
  digitalWrite(pins.in2, power < 0 ? HIGH : LOW);
  ledcWrite(pins.pwm, abs(power));
}

// The functions below run with the mutex held.

void setMotors(int left, int right, DrivenBy by, uint32_t now) {
  current.left = constrain(left, -255, 255);
  current.right = constrain(right, -255, 255);
  current.by = by;
  lastCommandAt = now;
  writeMotor(LEFT_MOTOR, current.left);
  writeMotor(RIGHT_MOTOR, current.right);
}

bool moving() {
  return current.left != 0 || current.right != 0;
}

void stopWhenSilent(uint32_t now) {
  const uint32_t limit = current.by == DrivenBy::Laptop ? LAPTOP_TIMEOUT_MS : DASHBOARD_TIMEOUT_MS;
  if (!moving() || now - lastCommandAt < limit) return;
  setMotors(0, 0, DrivenBy::Timeout, now);
  sendReport(current);
}

void motorTask(void*) {
  for (;;) {
    {
      std::lock_guard<std::mutex> lock(mutex);
      const uint32_t now = millis();
      stopWhenSilent(now);
      stopHold.isOpen(now);
      laptopActive.isOpen(now);
    }
    vTaskDelay(pdMS_TO_TICKS(MOTOR_CHECK_MS));
  }
}

bool attachMotor(const MotorPins& pins) {
  pinMode(pins.in1, OUTPUT);
  pinMode(pins.in2, OUTPUT);
  const bool ok = ledcAttach(pins.pwm, MOTOR_PWM_HZ, MOTOR_PWM_BITS);
  writeMotor(pins, 0);
  return ok;
}

}  // namespace

bool motorsBegin(MotorReportFn report) {
  sendReport = report;
  pinMode(PIN_DRIVER_ENABLE, OUTPUT);
  digitalWrite(PIN_DRIVER_ENABLE, LOW);

  const bool leftOk = attachMotor(LEFT_MOTOR);
  const bool rightOk = attachMotor(RIGHT_MOTOR);
  if (!leftOk || !rightOk) return false;

  if (xTaskCreatePinnedToCore(motorTask, "motors", 4096, nullptr, MOTOR_TASK_PRIORITY, nullptr, CONTROL_TASK_CORE) != pdPASS) {
    return false;
  }
  digitalWrite(PIN_DRIVER_ENABLE, HIGH);
  return true;
}

bool motorsFromLaptop(std::optional<uint32_t> seq, int left, int right) {
  std::lock_guard<std::mutex> lock(mutex);
  const uint32_t now = millis();
  laptopActive.start(now);

  const bool drives = left != 0 || right != 0;
  const bool accepted = !drives || !stopHold.isOpen(now);
  if (accepted) setMotors(left, right, DrivenBy::Laptop, now);

  sendReport({seq, current.left, current.right, accepted ? DrivenBy::Laptop : DrivenBy::Dashboard});
  return accepted;
}

bool motorsFromDashboard(int left, int right) {
  std::lock_guard<std::mutex> lock(mutex);
  const uint32_t now = millis();
  if (laptopActive.isOpen(now) || stopHold.isOpen(now)) return false;

  const bool changed = left != current.left || right != current.right;
  setMotors(left, right, DrivenBy::Dashboard, now);
  if (changed) sendReport(current);
  return true;
}

void motorsDashboardRelease() {
  std::lock_guard<std::mutex> lock(mutex);
  if (!moving() || current.by != DrivenBy::Dashboard) return;
  setMotors(0, 0, DrivenBy::Dashboard, millis());
  sendReport(current);
}

void motorsDashboardStop() {
  std::lock_guard<std::mutex> lock(mutex);
  const uint32_t now = millis();
  stopHold.start(now);
  setMotors(0, 0, DrivenBy::Dashboard, now);
  sendReport(current);
}

MotorReport motorsNow() {
  std::lock_guard<std::mutex> lock(mutex);
  return current;
}
