#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace SosWaveform {
constexpr size_t SAMPLE_RATE = 25;
constexpr size_t SAMPLES = 5 * SAMPLE_RATE + 1;
constexpr size_t RAW_BYTES = SAMPLES * 3;  // 18-bit ADC values in three bytes each.
constexpr uint32_t MAX_GAP_MS = 120;

struct Packet {
  const char* codec;
  const char* quality;
  uint32_t ageMs;
  size_t length;
  uint8_t bytes[RAW_BYTES];
};

class Capture {
 public:
  void reset() { cursor_ = count_ = 0; }

  void feed(uint32_t sample, uint32_t now) {
    if (count_ && now - lastSample_ > MAX_GAP_MS) reset();
    lastSample_ = now;
    samples_[cursor_] = sample;
    cursor_ = (cursor_ + 1) % SAMPLES;
    if (count_ < SAMPLES) ++count_;
  }

  bool encode(uint32_t now, const char* quality, Packet& packet) const {
    if (count_ != SAMPLES || now - lastSample_ > MAX_GAP_MS) return false;
    const bool secondOrder = quality && strcmp(quality, "clean") == 0;
    packet.codec = secondOrder ? "ir-delta2-v1" : "ir-delta-v1";
    packet.quality = quality;
    packet.ageMs = now - lastSample_;
    packet.length = 0;
    int32_t previous = sampleAt(0), previousDelta = 0;
    writeSample(packet, previous);
    for (size_t i = 1; i < SAMPLES; ++i) {
      const int32_t current = sampleAt(i);
      const int32_t delta = current - previous;
      const int32_t residual = secondOrder ? delta - previousDelta : delta;
      if (!writeDelta(packet, residual)) {
        packet.codec = "ir-raw-v1";
        packet.length = 0;
        for (size_t j = 0; j < SAMPLES; ++j) writeSample(packet, sampleAt(j));
        break;
      }
      previous = current;
      previousDelta = delta;
    }
    return true;
  }

 private:
  uint32_t sampleAt(size_t offset) const { return samples_[(cursor_ + offset) % SAMPLES]; }

  static void writeSample(Packet& packet, uint32_t sample) {
    for (unsigned shift = 0; shift < 24; shift += 8) packet.bytes[packet.length++] = sample >> shift;
  }

  static bool writeDelta(Packet& packet, int32_t delta) {
    uint32_t value = delta < 0 ? uint32_t(-delta) * 2 - 1 : uint32_t(delta) * 2;
    do {
      if (packet.length >= RAW_BYTES - 1) return false;
      const uint8_t byte = value & 0x7f;
      value >>= 7;
      packet.bytes[packet.length++] = value ? byte | 0x80 : byte;
    } while (value);
    return true;
  }

  uint32_t samples_[SAMPLES];
  uint32_t lastSample_ = 0;
  size_t cursor_ = 0, count_ = 0;
};
}
