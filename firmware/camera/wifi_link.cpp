#include "wifi_link.h"

#include <Arduino.h>
#include <WiFi.h>

#include "config.h"

void wifiConnect() {
  Serial.printf("[WIFI] Connecting to %s\n", WIFI_NAME);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.config(CAMERA_ADDRESS, ROVER_ADDRESS, NETWORK_MASK);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);

  const uint32_t startedAt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startedAt < WIFI_CONNECT_MS) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Not connected. Is the main board on?");
    return;
  }
  Serial.printf("[WIFI] Connected as %s, signal %d dBm\n", WiFi.localIP().toString().c_str(), (int)WiFi.RSSI());
}

void wifiKeep() {
  static uint32_t triedAt = 0;
  if (WiFi.status() == WL_CONNECTED || millis() - triedAt < WIFI_RETRY_MS) return;
  wifiConnect();
  triedAt = millis();
}
