/*
=========================================================
       ROVER ESP32-CAM - COMPLETE CAMERA SYSTEM
=========================================================

Board       : AI-Thinker ESP32-CAM
Arduino Core: ESP32 3.x
Camera      : RGB565 capture + software JPEG conversion
Resolution  : QVGA (320 x 240)

WiFi SSID   : ROVER_CONTROL
Password    : rover12345

Camera IP   : 192.168.4.50
Gateway     : 192.168.4.1

Camera page : http://192.168.4.50/
MJPEG stream: http://192.168.4.50/stream

=========================================================
*/

#include "esp_camera.h"
#include "img_converters.h"
#include <WiFi.h>
#include <esp_http_server.h>

// =========================================================
// WIFI CONFIGURATION
// =========================================================

const char* WIFI_SSID = "ROVER_CONTROL";
const char* WIFI_PASSWORD = "rover12345";

IPAddress localIP(192, 168, 4, 50);
IPAddress gateway(192, 168, 4, 1);
IPAddress subnet(255, 255, 255, 0);

// =========================================================
// AI-THINKER ESP32-CAM PIN CONFIGURATION
// =========================================================

#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5

#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// =========================================================
// GLOBAL VARIABLES
// =========================================================

httpd_handle_t cameraServer = NULL;

bool cameraReady = false;
bool wifiReady = false;
bool serverReady = false;

unsigned long lastWiFiCheck = 0;

// =========================================================
// CAMERA INITIALIZATION
// =========================================================

bool initializeCamera() {

  Serial.println();
  Serial.println("[CAMERA] Initializing...");

  camera_config_t config = {};

  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;

  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;

  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;

  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;

  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;

  config.xclk_freq_hz = 20000000;

  // Capture uncompressed RGB565.
  // Convert frames into JPEG in software.

  config.pixel_format = PIXFORMAT_RGB565;

  // Stable starting resolution

  config.frame_size = FRAMESIZE_QVGA;
  config.jpeg_quality = 12;

  // One framebuffer to reduce memory pressure

  config.fb_count = 1;

  config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;

  bool hasPSRAM = psramFound();

  config.fb_location = hasPSRAM
                       ? CAMERA_FB_IN_PSRAM
                       : CAMERA_FB_IN_DRAM;

  Serial.print("[CAMERA] PSRAM: ");
  Serial.println(hasPSRAM ? "AVAILABLE" : "NOT AVAILABLE");

  if (!hasPSRAM) {
    Serial.println(
      "[CAMERA] Warning: RGB565 QVGA may need more memory."
    );
  }

  esp_err_t err = esp_camera_init(&config);

  if (err != ESP_OK) {

    Serial.printf(
      "[CAMERA] Initialization failed: 0x%x\n",
      err
    );

    return false;
  }

  sensor_t *sensor = esp_camera_sensor_get();

  if (sensor != NULL) {

    Serial.printf(
      "[CAMERA] Sensor PID: 0x%04X\n",
      sensor->id.PID
    );

    Serial.println("[CAMERA] Sensor detected.");

  } else {

    Serial.println("[CAMERA] Sensor information unavailable.");

  }

  // Verify that a frame can actually be captured

  camera_fb_t *fb = esp_camera_fb_get();

  if (fb == NULL) {

    Serial.println("[CAMERA] Initial frame capture failed.");

    esp_camera_deinit();

    return false;
  }

  Serial.printf(
    "[CAMERA] Initial frame captured: %u bytes\n",
    (unsigned int)fb->len
  );

  esp_camera_fb_return(fb);

  Serial.println("[CAMERA] Initialization successful.");

  return true;
}

// =========================================================
// ROOT PAGE
// =========================================================

static esp_err_t rootHandler(httpd_req_t *req) {

  const char page[] =
    "<!DOCTYPE html>"
    "<html>"
    "<head>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<title>Rover Camera</title>"
    "</head>"
    "<body style='background:#101820;color:white;"
    "font-family:Arial;text-align:center'>"
    "<h2>ROVER ESP32-CAM</h2>"
    "<p>Live Camera Stream</p>"
    "<img src='/stream' style='width:320px;height:240px;max-width:100%;object-fit:contain'>"
    "</body>"
    "</html>";

  httpd_resp_set_type(req, "text/html");

  return httpd_resp_send(
    req,
    page,
    HTTPD_RESP_USE_STRLEN
  );
}

// =========================================================
// MJPEG STREAM HANDLER
// =========================================================

static esp_err_t streamHandler(httpd_req_t *req) {

  camera_fb_t *fb = NULL;

  uint8_t *jpgBuffer = NULL;
  size_t jpgLength = 0;

  esp_err_t result = ESP_OK;

  char header[128];

  httpd_resp_set_type(
    req,
    "multipart/x-mixed-replace;boundary=frame"
  );

  httpd_resp_set_hdr(
    req,
    "Access-Control-Allow-Origin",
    "*"
  );

  httpd_resp_set_hdr(
    req,
    "Cache-Control",
    "no-cache, no-store, must-revalidate"
  );

  httpd_resp_set_hdr(
    req,
    "Pragma",
    "no-cache"
  );

  Serial.println("[STREAM] Client connected.");

  while (true) {

    // Capture camera frame

    fb = esp_camera_fb_get();

    if (fb == NULL) {

      Serial.println("[STREAM] Frame capture failed.");

      result = ESP_FAIL;

      break;
    }

    // Convert RGB565 frame to JPEG

    bool converted = frame2jpg(
      fb,
      75,
      &jpgBuffer,
      &jpgLength
    );

    // Return camera framebuffer immediately

    esp_camera_fb_return(fb);
    fb = NULL;

    if (!converted || jpgBuffer == NULL) {

      Serial.println("[STREAM] JPEG conversion failed.");

      if (jpgBuffer != NULL) {
        free(jpgBuffer);
        jpgBuffer = NULL;
      }

      result = ESP_FAIL;

      break;
    }

    // Prepare MJPEG frame header

    int headerLength = snprintf(
      header,
      sizeof(header),
      "--frame\r\n"
      "Content-Type: image/jpeg\r\n"
      "Content-Length: %u\r\n\r\n",
      (unsigned int)jpgLength
    );

    // Send header

    result = httpd_resp_send_chunk(
      req,
      header,
      headerLength
    );

    // Send JPEG image

    if (result == ESP_OK) {

      result = httpd_resp_send_chunk(
        req,
        (const char *)jpgBuffer,
        jpgLength
      );
    }

    // End current frame

    if (result == ESP_OK) {

      result = httpd_resp_send_chunk(
        req,
        "\r\n",
        2
      );
    }

    // Release converted JPEG memory

    free(jpgBuffer);
    jpgBuffer = NULL;

    if (result != ESP_OK) {

      Serial.println("[STREAM] Client disconnected.");

      break;
    }

    vTaskDelay(1);
  }

  if (fb != NULL) {
    esp_camera_fb_return(fb);
  }

  if (jpgBuffer != NULL) {
    free(jpgBuffer);
  }

  return result;
}

// =========================================================
// HTTP SERVER
// =========================================================

bool startCameraServer() {

  Serial.println("[HTTP] Starting server...");

  httpd_config_t config = HTTPD_DEFAULT_CONFIG();

  config.server_port = 80;
  config.ctrl_port = 32768;
  config.max_uri_handlers = 4;
  config.stack_size = 8192;
  config.lru_purge_enable = true;

  httpd_uri_t root = {};

  root.uri = "/";
  root.method = HTTP_GET;
  root.handler = rootHandler;

  httpd_uri_t stream = {};

  stream.uri = "/stream";
  stream.method = HTTP_GET;
  stream.handler = streamHandler;

  esp_err_t err = httpd_start(
    &cameraServer,
    &config
  );

  if (err != ESP_OK) {

    Serial.printf(
      "[HTTP] Server startup failed: 0x%x\n",
      err
    );

    cameraServer = NULL;

    return false;
  }

  Serial.println("[HTTP] Server started.");

  err = httpd_register_uri_handler(
    cameraServer,
    &root
  );

  if (err != ESP_OK) {

    Serial.printf(
      "[HTTP] Root registration failed: 0x%x\n",
      err
    );

    httpd_stop(cameraServer);
    cameraServer = NULL;

    return false;
  }

  err = httpd_register_uri_handler(
    cameraServer,
    &stream
  );

  if (err != ESP_OK) {

    Serial.printf(
      "[HTTP] Stream registration failed: 0x%x\n",
      err
    );

    httpd_stop(cameraServer);
    cameraServer = NULL;

    return false;
  }

  Serial.println("[HTTP] Root endpoint ready.");
  Serial.println("[HTTP] Stream endpoint ready.");

  return true;
}

// =========================================================
// WIFI CONNECTION
// =========================================================

bool connectWiFi() {

  Serial.println();
  Serial.println("[WIFI] Connecting to ROVER_CONTROL...");

  WiFi.mode(WIFI_STA);

  WiFi.setSleep(false);

  if (!WiFi.config(
        localIP,
        gateway,
        subnet
      )) {

    Serial.println("[WIFI] Static IP configuration failed.");

    return false;
  }

  WiFi.begin(
    WIFI_SSID,
    WIFI_PASSWORD
  );

  unsigned long start = millis();

  while (
    WiFi.status() != WL_CONNECTED &&
    millis() - start < 20000
  ) {

    delay(500);

    Serial.print(".");
  }

  if (WiFi.status() != WL_CONNECTED) {

    Serial.println();
    Serial.println("[WIFI] Connection failed.");

    return false;
  }

  Serial.println();
  Serial.println("[WIFI] Connected successfully.");

  Serial.print("[WIFI] IP: ");
  Serial.println(WiFi.localIP());

  Serial.print("[WIFI] Gateway: ");
  Serial.println(WiFi.gatewayIP());

  Serial.print("[WIFI] RSSI: ");
  Serial.print(WiFi.RSSI());
  Serial.println(" dBm");

  return true;
}

// =========================================================
// SETUP
// =========================================================

void setup() {

  Serial.begin(115200);

  delay(1500);

  Serial.println();
  Serial.println("================================");
  Serial.println("    ROVER CAMERA SYSTEM BOOT");
  Serial.println("================================");

  // Step 1: Camera

  cameraReady = initializeCamera();

  if (!cameraReady) {

    Serial.println("[FATAL] Camera unavailable.");

    return;
  }

  // Step 2: WiFi

  wifiReady = connectWiFi();

  if (!wifiReady) {

    Serial.println("[ERROR] WiFi unavailable.");

    return;
  }

  // Step 3: HTTP server

  serverReady = startCameraServer();

  if (!serverReady) {

    Serial.println("[ERROR] HTTP server unavailable.");

    return;
  }

  Serial.println();
  Serial.println("================================");
  Serial.println("       CAMERA SYSTEM READY");
  Serial.println("================================");

  Serial.println(
    "CAMERA PAGE: http://192.168.4.50/"
  );

  Serial.println(
    "LIVE STREAM: http://192.168.4.50/stream"
  );

  Serial.println("================================");
}

// =========================================================
// LOOP
// =========================================================

void loop() {

  if (WiFi.status() != WL_CONNECTED) {

    if (millis() - lastWiFiCheck > 3000) {

      lastWiFiCheck = millis();

      Serial.println("[WIFI] Connection lost. Reconnecting...");

      if (serverReady && cameraServer != NULL) {

        httpd_stop(cameraServer);

        cameraServer = NULL;

        serverReady = false;
      }

      wifiReady = connectWiFi();

      if (wifiReady && cameraReady) {

        serverReady = startCameraServer();
      }
    }
  }

  delay(100);
}
