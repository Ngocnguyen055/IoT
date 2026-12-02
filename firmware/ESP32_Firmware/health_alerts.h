#pragma once

#include <stdint.h>

namespace HealthAlerts {

enum class Level : uint8_t { None, Warning, Urgent };
constexpr uint32_t WARNING_HOLD_MS = 12000;
constexpr uint32_t MAX_READING_GAP_MS = 2500;
constexpr uint32_t WARNING_COOLDOWN_MS = 120000;

inline Level lowBpm(int32_t value) {
  if (value <= 0 || value >= 60) return Level::None;
  return value < 40 ? Level::Urgent : Level::Warning;
}

inline Level highBpm(int32_t value) {
  if (value <= 100 || value >= 260) return Level::None;
  return value > 120 ? Level::Urgent : Level::Warning;
}

inline Level oxygen(int32_t value) {
  if (value <= 0 || value >= 95) return Level::None;
  return value <= 92 ? Level::Urgent : Level::Warning;
}

class Episode {
 public:
  void reset() {
    active_ = false;
    warningEvidence_ = false;
    urgentEvidence_ = false;
    sent_ = Level::None;
  }

  Level observe(Level level, uint32_t now, bool allowWarning) {
    if (level == Level::None || (active_ && now - lastReading_ > MAX_READING_GAP_MS)) reset();
    if (level == Level::None) return Level::None;
    active_ = true;
    lastReading_ = now;

    if (level == Level::Urgent) {
      warningEvidence_ = false;
      const bool confirmed = urgentEvidence_;
      urgentEvidence_ = true;
      return confirmed && sent_ != Level::Urgent ? Level::Urgent : Level::None;
    }

    urgentEvidence_ = false;
    if (!allowWarning) {
      warningEvidence_ = false;
      return Level::None;
    }
    if (!warningEvidence_) {
      warningEvidence_ = true;
      warningSince_ = now;
    }
    return sent_ == Level::None && now - warningSince_ >= WARNING_HOLD_MS &&
           (!hasWarned_ || now - lastWarning_ >= WARNING_COOLDOWN_MS) ? Level::Warning : Level::None;
  }

  void queued(Level level, uint32_t now) {
    sent_ = level;
    if (level == Level::Warning) {
      lastWarning_ = now;
      hasWarned_ = true;
    }
  }

 private:
  uint32_t lastReading_ = 0, warningSince_ = 0, lastWarning_ = 0;
  bool active_ = false, warningEvidence_ = false, urgentEvidence_ = false, hasWarned_ = false;
  Level sent_ = Level::None;
};

}  // namespace HealthAlerts
