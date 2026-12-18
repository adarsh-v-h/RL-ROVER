#pragma once

#include <Arduino.h>

constexpr bool MOTORS_REVERSED = true;
constexpr bool SWAP_IMAGE_SIDES = true;

constexpr char WIFI_NAME[] = "ROVER_CONTROL";
constexpr char WIFI_PASSWORD[] = "rover12345";
constexpr int WIFI_CHANNEL = 6;
constexpr int WIFI_MAX_DEVICES = 4;

#define ROVER_ADDRESS_TEXT "192.168.4.1"
#define CAMERA_ADDRESS_TEXT "192.168.4.50"
#define CAMERA_LATEST_PORT 81
#define TEXT_OF_(value) #value
#define TEXT_OF(value) TEXT_OF_(value)

// A macro, because the dashboard page joins it into its text.
#define CAMERA_LATEST_URL "http://" CAMERA_ADDRESS_TEXT ":" TEXT_OF(CAMERA_LATEST_PORT) "/latest"

inline IPAddress addressFrom(const char* text) {
  IPAddress address;
  address.fromString(text);
  return address;
}

const IPAddress ROVER_ADDRESS = addressFrom(ROVER_ADDRESS_TEXT);
const IPAddress NETWORK_MASK(255, 255, 255, 0);
constexpr uint16_t DASHBOARD_PORT = 80;
constexpr float DASHBOARD_TURN_RATIO = 0.55f;

constexpr uint32_t LAPTOP_TIMEOUT_MS = 300;
constexpr uint32_t DASHBOARD_TIMEOUT_MS = 600;
constexpr uint32_t DASHBOARD_STOP_HOLD_MS = 500;
constexpr uint32_t LAPTOP_ACTIVE_MS = 1000;
constexpr uint32_t MOTOR_CHECK_MS = 10;
constexpr uint32_t MOTOR_PWM_HZ = 1000;
constexpr uint8_t MOTOR_PWM_BITS = 8;

constexpr int START_SPEED = 170;

// PONG_WAIT_MS must stay below PING_EVERY_MS, or the library never drops anyone.
constexpr uint16_t LAPTOP_PORT = 81;
constexpr uint32_t PING_EVERY_MS = 1000;
constexpr uint32_t PONG_WAIT_MS = 800;
static_assert(PONG_WAIT_MS < PING_EVERY_MS);
constexpr uint8_t MISSED_PONGS = 2;
constexpr uint32_t MOTOR_REPORT_QUEUE_LENGTH = 24;
constexpr uint32_t SHADOW_QUEUE_LENGTH = 8;

constexpr uint32_t ANALYSIS_INTERVAL_MS = 100;
constexpr uint32_t SAME_IMAGE_WAIT_MS = 20;
constexpr uint32_t CAMERA_RETRY_MS = 500;
constexpr uint32_t CAMERA_CONNECT_MS = 1500;
constexpr uint32_t CAMERA_ANSWER_MS = 2500;
constexpr size_t JPEG_BUFFER_SIZE = 24576;

constexpr uint32_t SILENT_BROWSER_MS = 200;

constexpr int MOTOR_TASK_PRIORITY = 4;
constexpr int LAPTOP_TASK_PRIORITY = 3;
constexpr int SHADOW_TASK_PRIORITY = 1;
constexpr int SHADOW_TASK_CORE = 0;
constexpr int CONTROL_TASK_CORE = 1;

constexpr uint8_t PIN_LEFT_PWM = 25;
constexpr uint8_t PIN_LEFT_IN1 = 26;
constexpr uint8_t PIN_LEFT_IN2 = 27;
constexpr uint8_t PIN_RIGHT_PWM = 33;
constexpr uint8_t PIN_RIGHT_IN1 = 14;
constexpr uint8_t PIN_RIGHT_IN2 = 32;
constexpr uint8_t PIN_DRIVER_ENABLE = 23;
