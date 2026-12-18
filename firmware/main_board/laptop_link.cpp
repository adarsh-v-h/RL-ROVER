#include "laptop_link.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <WebSocketsServer.h>

#include "config.h"

namespace {

WebSocketsServer webSocket(LAPTOP_PORT);
LaptopCommandFn giveCommand;
std::optional<uint8_t> laptop;
QueueHandle_t motorReports;
QueueHandle_t shadowDecisions;

void sendToLaptop(const char* text) {
  if (laptop) webSocket.sendTXT(*laptop, text);
}

void sendHello() {
  char text[48];
  snprintf(text, sizeof(text), "{\"type\":\"hello\",\"timeout_ms\":%lu}", (unsigned long)LAPTOP_TIMEOUT_MS);
  sendToLaptop(text);
}

void sendMotors(const MotorReport& report) {
  char seq[12] = "null";
  if (report.seq) snprintf(seq, sizeof(seq), "%lu", (unsigned long)*report.seq);
  char text[96];
  snprintf(text, sizeof(text), "{\"type\":\"motors\",\"seq\":%s,\"left\":%d,\"right\":%d,\"by\":\"%s\"}", seq, report.left,
           report.right, nameOf(report.by));
  sendToLaptop(text);
}

void sendShadow(const ShadowDecision& d) {
  char text[160];
  snprintf(text, sizeof(text),
           "{\"type\":\"shadow\",\"image\":%lu,\"decision\":\"%s\",\"scores\":[%.3f,%.3f,%.3f],\"confidence\":%.3f}",
           (unsigned long)d.image, d.decision, d.leftScore, d.centreScore, d.rightScore, d.confidence);
  sendToLaptop(text);
}

bool validPower(JsonVariantConst value) {
  return value.is<int>() && value.as<int>() >= -255 && value.as<int>() <= 255;
}

std::optional<LaptopCommand> readCommand(const uint8_t* text, size_t length) {
  JsonDocument message;
  if (deserializeJson(message, text, length)) return std::nullopt;
  if (!message["seq"].is<uint32_t>() || !message["stop"].is<bool>()) return std::nullopt;
  if (!validPower(message["left"]) || !validPower(message["right"])) return std::nullopt;

  LaptopCommand command{message["seq"], 0, 0};
  if (!message["stop"].as<bool>()) {
    command.left = message["left"];
    command.right = message["right"];
  }
  return command;
}

void laptopConnected(uint8_t client) {
  const std::optional<uint8_t> previous = laptop;
  laptop = client;
  if (previous) webSocket.disconnect(*previous);
  xQueueReset(motorReports);
  xQueueReset(shadowDecisions);
  sendHello();
}

void onSocketEvent(uint8_t client, WStype_t type, uint8_t* payload, size_t length) {
  if (type == WStype_CONNECTED) {
    laptopConnected(client);
    return;
  }
  if (laptop != client) return;

  if (type == WStype_DISCONNECTED) {
    laptop.reset();
  } else if (type == WStype_TEXT) {
    const std::optional<LaptopCommand> command = readCommand(payload, length);
    if (command) giveCommand(*command);
  }
}

void linkTask(void*) {
  webSocket.begin();
  webSocket.onEvent(onSocketEvent);
  webSocket.enableHeartbeat(PING_EVERY_MS, PONG_WAIT_MS, MISSED_PONGS);

  MotorReport report;
  ShadowDecision decision;
  for (;;) {
    webSocket.loop();
    while (xQueueReceive(motorReports, &report, 0) == pdTRUE) sendMotors(report);
    if (xQueueReceive(shadowDecisions, &decision, 0) == pdTRUE) sendShadow(decision);
    vTaskDelay(pdMS_TO_TICKS(2));
  }
}

}  // namespace

bool linkBegin(LaptopCommandFn onCommand) {
  giveCommand = onCommand;
  motorReports = xQueueCreate(MOTOR_REPORT_QUEUE_LENGTH, sizeof(MotorReport));
  shadowDecisions = xQueueCreate(SHADOW_QUEUE_LENGTH, sizeof(ShadowDecision));
  if (!motorReports || !shadowDecisions) return false;
  return xTaskCreatePinnedToCore(linkTask, "laptop", 8192, nullptr, LAPTOP_TASK_PRIORITY, nullptr, CONTROL_TASK_CORE) == pdPASS;
}

void linkSendMotors(const MotorReport& report) {
  if (xQueueSend(motorReports, &report, 0) == pdTRUE) return;
  MotorReport oldest;
  xQueueReceive(motorReports, &oldest, 0);
  xQueueSend(motorReports, &report, 0);
}

void linkSendShadow(const ShadowDecision& decision) {
  xQueueSend(shadowDecisions, &decision, 0);
}
