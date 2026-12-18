#include "capture.h"

#include <Arduino.h>
#include <esp_camera.h>
#include <img_converters.h>

#include "config.h"

namespace {

constexpr int START_TRIES = 3;

bool isJpeg(const Picture& picture) {
  return picture.jpeg && picture.length > 4 && picture.jpeg[0] == 0xFF && picture.jpeg[1] == 0xD8;
}

camera_config_t pinConfig() {
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = PIN_D0;
  config.pin_d1 = PIN_D1;
  config.pin_d2 = PIN_D2;
  config.pin_d3 = PIN_D3;
  config.pin_d4 = PIN_D4;
  config.pin_d5 = PIN_D5;
  config.pin_d6 = PIN_D6;
  config.pin_d7 = PIN_D7;
  config.pin_xclk = PIN_XCLK;
  config.pin_pclk = PIN_PCLK;
  config.pin_vsync = PIN_VSYNC;
  config.pin_href = PIN_HREF;
  config.pin_sccb_sda = PIN_SIOD;
  config.pin_sccb_scl = PIN_SIOC;
  config.pin_pwdn = PIN_PWDN;
  config.pin_reset = PIN_RESET;
  config.xclk_freq_hz = CAMERA_XCLK_HZ;
  config.frame_size = CAMERA_FRAME_SIZE;
  config.jpeg_quality = SENSOR_JPEG_QUALITY;
  return config;
}

camera_config_t sensorJpegConfig() {
  camera_config_t config = pinConfig();
  config.pixel_format = PIXFORMAT_JPEG;
  config.fb_count = 2;
  config.grab_mode = CAMERA_GRAB_LATEST;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  return config;
}

camera_config_t softwareJpegConfig() {
  camera_config_t config = pinConfig();
  config.pixel_format = PIXFORMAT_RGB565;
  config.fb_count = 1;
  config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  return config;
}

bool start(const camera_config_t& config) {
  const esp_err_t error = esp_camera_init(&config);
  if (error != ESP_OK) {
    Serial.printf("[CAMERA] Start failed: 0x%x\n", error);
    return false;
  }

  sensor_t* sensor = esp_camera_sensor_get();
  Serial.printf("[CAMERA] Sensor 0x%04X (an OV3660 is 0x3660)\n", sensor->id.PID);
  sensor->set_vflip(sensor, FLIP_VERTICAL);
  sensor->set_hmirror(sensor, MIRROR);

  for (int i = 0; i < START_TRIES; i++) {
    if (captureTake()) return true;
  }
  Serial.println("[CAMERA] No valid picture.");
  esp_camera_deinit();
  return false;
}

}  // namespace

bool captureBegin() {
  Serial.printf("[CAMERA] PSRAM: %s\n", psramFound() ? "found" : "not found");
  if (start(sensorJpegConfig())) {
    Serial.println("[CAMERA] Way used: JPEG from the sensor");
    return true;
  }
  if (start(softwareJpegConfig())) {
    Serial.println("[CAMERA] Way used: RGB565, made into JPEG by the program (slower)");
    return true;
  }
  return false;
}

std::shared_ptr<Picture> captureTake() {
  camera_fb_t* frame = esp_camera_fb_get();
  if (!frame) return nullptr;

  auto picture = std::make_shared<Picture>();
  picture->capturedMs = (uint32_t)(frame->timestamp.tv_sec * 1000ULL + frame->timestamp.tv_usec / 1000);
  if (frame->format == PIXFORMAT_JPEG) {
    picture->jpeg = (uint8_t*)malloc(frame->len);
    if (picture->jpeg) {
      memcpy(picture->jpeg, frame->buf, frame->len);
      picture->length = frame->len;
    }
  } else {
    frame2jpg(frame, SOFTWARE_JPEG_QUALITY, &picture->jpeg, &picture->length);
  }
  esp_camera_fb_return(frame);

  if (!isJpeg(*picture)) return nullptr;
  return picture;
}
