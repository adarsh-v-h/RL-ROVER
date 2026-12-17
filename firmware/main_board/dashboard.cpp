#include "dashboard.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WebServer.h>
#include <WiFi.h>

#include "config.h"
#include "dashboard_page.h"
#include "motors.h"
#include "shadow.h"

namespace {

WebServer server(80);
int maxSpeed = START_SPEED;

void sendJson(const JsonDocument& reply) {
  String text;
  serializeJson(reply, text);
  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "application/json", text);
}

void sendOk(bool ok) {
  JsonDocument reply;
  reply["ok"] = ok;
  sendJson(reply);
}

void handlePage() {
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "text/html", DASHBOARD_HTML);
}

void handleStop() {
  motorsDashboardStop();
  sendOk(true);
}

void handleRelease() {
  motorsDashboardRelease();
  sendOk(true);
}

void handleMove() {
  const String direction = server.arg("d");
  const int v = server.hasArg("v") ? constrain(server.arg("v").toInt(), 0, 255) : maxSpeed;
  const int slow = (int)(v * 0.55f);

  if (direction == "F") sendOk(motorsFromDashboard(v, v));
  else if (direction == "B") sendOk(motorsFromDashboard(-v, -v));
  else if (direction == "L") sendOk(motorsFromDashboard(-v, slow));
  else if (direction == "R") sendOk(motorsFromDashboard(slow, -v));
  else if (direction == "release") handleRelease();
  else handleStop();
}

void handleDrive() {
  const bool ok = motorsFromLaptop(std::nullopt, server.arg("l").toInt(), server.arg("r").toInt());
  const MotorReport motors = motorsNow();
  JsonDocument reply;
  reply["ok"] = ok;
  reply["left"] = motors.left;
  reply["right"] = motors.right;
  sendJson(reply);
}

void handleSpeed() {
  if (server.hasArg("v")) {
    maxSpeed = constrain(server.arg("v").toInt(), 0, 255);
    shadowSetMaxSpeed(maxSpeed);
  }
  JsonDocument reply;
  reply["ok"] = true;
  reply["speed"] = maxSpeed;
  sendJson(reply);
}

void handleStatus() {
  const MotorReport motors = motorsNow();
  JsonDocument reply;
  reply["left"] = motors.left;
  reply["right"] = motors.right;
  reply["by"] = nameOf(motors.by);
  reply["speed"] = maxSpeed;
  reply["clients"] = WiFi.softAPgetStationNum();
  reply["uptime_ms"] = millis();
  sendJson(reply);
}

void handleShadowStatus() {
  const ShadowStatus shadow = shadowNow();
  JsonDocument reply;
  reply["image"] = shadow.last.image;
  reply["frames"] = shadow.images;
  reply["fps"] = shadow.imagesPerSecond;
  reply["decision"] = shadow.last.label;
  reply["confidence"] = shadow.last.confidence;
  reply["left_score"] = shadow.last.leftScore;
  reply["center_score"] = shadow.last.centreScore;
  reply["right_score"] = shadow.last.rightScore;
  reply["steering"] = shadow.last.steering;
  reply["left_pwm"] = shadow.last.leftPower;
  reply["right_pwm"] = shadow.last.rightPower;
  reply["error"] = shadow.error;
  sendJson(reply);
}

}  // namespace

void dashboardBegin() {
  server.on("/", HTTP_GET, handlePage);
  server.on("/move", HTTP_GET, handleMove);
  server.on("/api/drive", HTTP_GET, handleDrive);
  server.on("/speed", HTTP_GET, handleSpeed);
  server.on("/api/status", HTTP_GET, handleStatus);
  server.on("/auto/stop", HTTP_POST, handleStop);
  server.on("/auto/status", HTTP_GET, handleShadowStatus);
  server.onNotFound([]() { server.send(404, "text/plain", "Not found"); });
  server.begin();
}

void dashboardLoop() {
  static uint32_t askedAt = 0;

  server.handleClient();

  WiFiClient& browser = server.client();
  if (!browser.connected() || browser.available()) {
    askedAt = millis();
  } else if (millis() - askedAt >= SILENT_BROWSER_MS) {
    browser.stop();
  }
}
