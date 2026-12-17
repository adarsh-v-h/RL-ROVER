#pragma once

#include <cstdint>
#include <optional>

enum class DrivenBy : uint8_t { Laptop, Dashboard, Timeout };

struct LaptopCommand {
  uint32_t seq;
  int left;
  int right;
};

struct MotorReport {
  std::optional<uint32_t> seq;
  int left;
  int right;
  DrivenBy by;
};

struct ShadowDecision {
  uint32_t image;
  const char* decision;
  const char* label;
  float leftScore;
  float centreScore;
  float rightScore;
  float confidence;
  int steering;
  int leftPower;
  int rightPower;
};

inline const char* nameOf(DrivenBy by) {
  switch (by) {
    case DrivenBy::Laptop: return "laptop";
    case DrivenBy::Dashboard: return "dashboard";
    default: return "timeout";
  }
}
