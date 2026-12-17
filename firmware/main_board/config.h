#pragma once

#include <Arduino.h>

// Change these on the day if a test in firmware/README.md goes wrong.
constexpr bool MOTORS_REVERSED = true;
constexpr bool SWAP_IMAGE_SIDES = true;

// Wi-Fi that this board hosts.
constexpr char WIFI_NAME[] = "ROVER_CONTROL";
constexpr char WIFI_PASSWORD[] = "rover12345";
constexpr int WIFI_CHANNEL = 6;
constexpr int WIFI_MAX_DEVICES = 4;

// A macro, because the dashboard page joins it into its text.
#define CAMERA_LATEST_URL "http://192.168.4.50:81/latest"

// Motor limits, in ms.
constexpr uint32_t LAPTOP_TIMEOUT_MS = 300;
constexpr uint32_t DASHBOARD_TIMEOUT_MS = 600;
constexpr uint32_t DASHBOARD_STOP_HOLD_MS = 500;
constexpr uint32_t LAPTOP_ACTIVE_MS = 1000;
constexpr uint32_t MOTOR_CHECK_MS = 10;

// Motor power, 0 to 255, used when a request names none.
constexpr int START_SPEED = 170;

// Laptop WebSocket. A laptop that answers neither of two pings is gone, after about 2 seconds.
// PONG_WAIT_MS must stay below PING_EVERY_MS, or the library never drops anyone.
constexpr uint16_t LAPTOP_PORT = 81;
constexpr uint32_t PING_EVERY_MS = 1000;
constexpr uint32_t PONG_WAIT_MS = 800;
static_assert(PONG_WAIT_MS < PING_EVERY_MS);
constexpr uint8_t MISSED_PONGS = 2;

// Math model in shadow.
constexpr uint32_t ANALYSIS_INTERVAL_MS = 100;
constexpr uint32_t SAME_IMAGE_WAIT_MS = 20;
constexpr uint32_t CAMERA_RETRY_MS = 500;
constexpr uint32_t CAMERA_CONNECT_MS = 1500;
constexpr uint32_t CAMERA_ANSWER_MS = 2500;
constexpr size_t JPEG_BUFFER_SIZE = 24576;

// A browser that connects but asks nothing is dropped, so STOP never waits for it.
constexpr uint32_t SILENT_BROWSER_MS = 200;

// Task priorities. The Arduino loop(), which serves the dashboard, has 1.
constexpr int MOTOR_TASK_PRIORITY = 4;
constexpr int LAPTOP_TASK_PRIORITY = 3;
constexpr int SHADOW_TASK_PRIORITY = 1;
constexpr int SHADOW_TASK_CORE = 0;
constexpr int CONTROL_TASK_CORE = 1;

// Pins to the TB6612FNG motor driver.
constexpr uint8_t PIN_LEFT_PWM = 25;
constexpr uint8_t PIN_LEFT_IN1 = 26;
constexpr uint8_t PIN_LEFT_IN2 = 27;
constexpr uint8_t PIN_RIGHT_PWM = 33;
constexpr uint8_t PIN_RIGHT_IN1 = 14;
constexpr uint8_t PIN_RIGHT_IN2 = 32;
constexpr uint8_t PIN_DRIVER_ENABLE = 23;
