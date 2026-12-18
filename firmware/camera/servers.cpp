#include "servers.h"

#include <Arduino.h>
#include <esp_camera.h>
#include <esp_http_server.h>
#include <lwip/sockets.h>

#include "config.h"
#include "pictures.h"

namespace {

const char TEST_PAGE[] =
    "<!DOCTYPE html><html><head>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>Rover Camera</title></head>"
    "<body style='background:#101820;color:white;font-family:Arial;text-align:center'>"
    "<h2>ROVER ESP32-CAM</h2>"
    "<p>Close this page before the laptop program starts. The stream has room for one reader.</p>"
    "<img src='/stream' style='width:320px;height:240px;max-width:100%;object-fit:contain'>"
    "</body></html>";

int sendUntilGone(httpd_handle_t, int socket, const char* data, size_t length, int flags) {
  const uint32_t startedAt = millis();
  while (millis() - startedAt < READER_GONE_MS) {
    const int sent = send(socket, data, length, flags | MSG_DONTWAIT);
    if (sent >= 0) return sent;
    if (errno != EAGAIN) return HTTPD_SOCK_ERR_FAIL;
    vTaskDelay(pdMS_TO_TICKS(2));
  }
  return HTTPD_SOCK_ERR_TIMEOUT;
}

esp_err_t onConnect(httpd_handle_t server, int socket) {
  const int noDelay = 1;
  setsockopt(socket, IPPROTO_TCP, TCP_NODELAY, &noDelay, sizeof(noDelay));
  return httpd_sess_set_send_override(server, socket, sendUntilGone);
}

void allowEveryPage(httpd_req_t* request) {
  httpd_resp_set_hdr(request, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(request, "Cache-Control", "no-store");
}

esp_err_t handleTestPage(httpd_req_t* request) {
  httpd_resp_set_type(request, "text/html");
  return httpd_resp_send(request, TEST_PAGE, HTTPD_RESP_USE_STRLEN);
}

esp_err_t sendPart(httpd_req_t* request, const Picture& picture) {
  char header[160];
  const int length = snprintf(header, sizeof(header),
                              "--frame\r\n"
                              "Content-Type: image/jpeg\r\n"
                              "Content-Length: %u\r\n"
                              "X-Image-Number: %lu\r\n"
                              "X-Captured-Ms: %lu\r\n\r\n",
                              (unsigned)picture.length, (unsigned long)picture.number, (unsigned long)picture.capturedMs);
  esp_err_t result = httpd_resp_send_chunk(request, header, length);
  if (result == ESP_OK) result = httpd_resp_send_chunk(request, (const char*)picture.jpeg, picture.length);
  if (result == ESP_OK) result = httpd_resp_send_chunk(request, "\r\n", 2);
  return result;
}

esp_err_t handleStream(httpd_req_t* request) {
  httpd_resp_set_type(request, "multipart/x-mixed-replace;boundary=frame");
  allowEveryPage(request);
  Serial.println("[STREAM] Reader connected.");

  uint32_t lastNumber = 0;
  for (;;) {
    const PicturePtr picture = picturesWaitForNext(lastNumber, PICTURE_TOO_OLD_MS);
    if (!picture) {
      Serial.println("[STREAM] Closed: the camera gives no pictures.");
      return ESP_FAIL;
    }
    if (sendPart(request, *picture) != ESP_OK) {
      Serial.println("[STREAM] Reader gone.");
      return ESP_FAIL;
    }
    picturesMarkStreamed(picture);
    lastNumber = picture->number;
  }
}

esp_err_t handleLatest(httpd_req_t* request) {
  allowEveryPage(request);
  const PicturePtr picture = picturesLatest();
  if (!picture) {
    httpd_resp_set_status(request, "503 Service Unavailable");
    httpd_resp_set_type(request, "text/plain");
    return httpd_resp_send(request, "No picture", HTTPD_RESP_USE_STRLEN);
  }

  char number[12];
  char capturedMs[12];
  snprintf(number, sizeof(number), "%lu", (unsigned long)picture->number);
  snprintf(capturedMs, sizeof(capturedMs), "%lu", (unsigned long)picture->capturedMs);
  httpd_resp_set_type(request, "image/jpeg");
  httpd_resp_set_hdr(request, "X-Image-Number", number);
  httpd_resp_set_hdr(request, "X-Captured-Ms", capturedMs);
  return httpd_resp_send(request, (const char*)picture->jpeg, picture->length);
}

httpd_handle_t startServer(uint16_t port, uint16_t controlPort) {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = port;
  config.ctrl_port = controlPort;
  config.stack_size = 8192;
  config.max_open_sockets = 4;
  config.lru_purge_enable = true;
  config.recv_wait_timeout = 2;
  config.open_fn = onConnect;

  httpd_handle_t server = nullptr;
  const esp_err_t error = httpd_start(&server, &config);
  if (error != ESP_OK) Serial.printf("[HTTP] Port %u failed: 0x%x\n", port, error);
  return server;
}

bool addPage(httpd_handle_t server, const char* path, esp_err_t (*handler)(httpd_req_t*)) {
  httpd_uri_t page = {};
  page.uri = path;
  page.method = HTTP_GET;
  page.handler = handler;
  return httpd_register_uri_handler(server, &page) == ESP_OK;
}

}  // namespace

bool serversBegin() {
  const httpd_handle_t stream = startServer(STREAM_PORT, STREAM_CONTROL_PORT);
  const httpd_handle_t latest = startServer(LATEST_PORT, LATEST_CONTROL_PORT);
  return stream && latest && addPage(stream, "/", handleTestPage) && addPage(stream, "/stream", handleStream) &&
         addPage(latest, "/latest", handleLatest);
}
