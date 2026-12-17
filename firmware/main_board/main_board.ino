// Main board of the rover: ESP32 Dev Module with a TB6612FNG motor driver.
// It hosts the Wi-Fi, moves the motors for the laptop or the dashboard, and runs the math model in shadow.
// Libraries, board settings and tests: firmware/README.md. Values to change on the day: config.h.

#include <WiFi.h>

#include "config.h"
#include "dashboard.h"
#include "laptop_link.h"
#include "motors.h"
#include "shadow.h"

const IPAddress ROVER_ADDRESS(192, 168, 4, 1);
const IPAddress NETWORK_MASK(255, 255, 255, 0);

void startWifi() {
  WiFi.mode(WIFI_AP);
  WiFi.setSleep(false);
  WiFi.setTxPower(WIFI_POWER_19_5dBm);
  WiFi.softAPConfig(ROVER_ADDRESS, ROVER_ADDRESS, NETWORK_MASK);
  WiFi.softAP(WIFI_NAME, WIFI_PASSWORD, WIFI_CHANNEL, false, WIFI_MAX_DEVICES);
}

void requireStarted(bool started, const char* part) {
  while (!started) {
    Serial.printf("ERROR: %s did not start. The rover stays still. Press reset.\n", part);
    delay(2000);
  }
}

void driveFromLaptop(const LaptopCommand& command) {
  motorsFromLaptop(command.seq, command.left, command.right);
}

void setup() {
  Serial.begin(115200);

  requireStarted(motorsBegin(linkSendMotors), "motors");
  startWifi();
  requireStarted(linkBegin(driveFromLaptop), "laptop link");
  requireStarted(shadowBegin(linkSendShadow), "math model");
  dashboardBegin();

  Serial.println();
  Serial.println("MAIN BOARD READY");
  Serial.printf("Wi-Fi:     %s\n", WIFI_NAME);
  Serial.println("Dashboard: http://192.168.4.1/");
  Serial.printf("Laptop:    ws://192.168.4.1:%u/\n", LAPTOP_PORT);
  Serial.printf("Motors:    reversed %s, stop after %lu ms without the laptop\n", MOTORS_REVERSED ? "yes" : "no",
                (unsigned long)LAPTOP_TIMEOUT_MS);
}

void loop() {
  dashboardLoop();
}
