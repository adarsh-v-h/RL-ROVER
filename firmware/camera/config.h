#pragma once

#include <Arduino.h>
#include <esp_camera.h>

constexpr bool FLIP_VERTICAL = true;
constexpr bool MIRROR = false;

constexpr char WIFI_NAME[] = "ROVER_CONTROL";
constexpr char WIFI_PASSWORD[] = "rover12345";
#define CAMERA_ADDRESS_TEXT "192.168.4.50"
#define ROVER_ADDRESS_TEXT "192.168.4.1"

inline IPAddress addressFrom(const char* text) {
  IPAddress address;
  address.fromString(text);
  return address;
}

const IPAddress CAMERA_ADDRESS = addressFrom(CAMERA_ADDRESS_TEXT);
const IPAddress ROVER_ADDRESS = addressFrom(ROVER_ADDRESS_TEXT);
const IPAddress NETWORK_MASK(255, 255, 255, 0);
constexpr uint32_t WIFI_CONNECT_MS = 20000;
constexpr uint32_t WIFI_RETRY_MS = 3000;

// JPEG quality. The sensor counts 0 to 63, lower is better. The software counts 0 to 100, higher is better.
constexpr int SENSOR_JPEG_QUALITY = 12;
constexpr int SOFTWARE_JPEG_QUALITY = 75;

constexpr uint32_t PICTURE_INTERVAL_MS = 40;

constexpr uint32_t STREAM_UNREAD_MS = 2000;

constexpr uint32_t PICTURE_TOO_OLD_MS = 2000;

constexpr uint32_t READER_GONE_MS = 2000;

constexpr uint16_t STREAM_PORT = 80;
constexpr uint16_t LATEST_PORT = 81;
constexpr uint16_t STREAM_CONTROL_PORT = 32768;
constexpr uint16_t LATEST_CONTROL_PORT = 32769;
constexpr uint32_t CAMERA_XCLK_HZ = 20000000;
constexpr framesize_t CAMERA_FRAME_SIZE = FRAMESIZE_QVGA;

constexpr int PIN_PWDN = 32;
constexpr int PIN_RESET = -1;
constexpr int PIN_XCLK = 0;
constexpr int PIN_SIOD = 26;
constexpr int PIN_SIOC = 27;
constexpr int PIN_D7 = 35;
constexpr int PIN_D6 = 34;
constexpr int PIN_D5 = 39;
constexpr int PIN_D4 = 36;
constexpr int PIN_D3 = 21;
constexpr int PIN_D2 = 19;
constexpr int PIN_D1 = 18;
constexpr int PIN_D0 = 5;
constexpr int PIN_VSYNC = 25;
constexpr int PIN_HREF = 23;
constexpr int PIN_PCLK = 22;
