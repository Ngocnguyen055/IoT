#pragma once

#include <cmath>
#include <cstddef>
#include <cstdint>

namespace PpgNet {

constexpr size_t RAW_RATE = 25;
constexpr size_t MODEL_RATE = 64;
constexpr size_t WINDOW_SECONDS = 8;
constexpr size_t INPUT_SAMPLES = MODEL_RATE * WINDOW_SECONDS;
// The extra endpoint brackets the final interpolated sample at 511/64 seconds.
constexpr size_t RAW_SAMPLES = RAW_RATE * WINDOW_SECONDS + 1;
constexpr size_t FILTER_PADDING = 27;
constexpr size_t PADDED_SAMPLES = INPUT_SAMPLES + 2 * FILTER_PADDING;

struct BandpassSection {
  double gain;
  double a1;
  double a2;
};

// 4th-order Butterworth prototype, bandpass 0.5–8 Hz at 64 Hz.
// Each section has numerator gain * (1 - z^-2), with poles ordered by radius.
constexpr BandpassSection BANDPASS[] = {
  {0.0082363959312698725, -0.95255893845426054, 0.25850136809900853},
  {1.0, -1.1510504302723892, 0.61170299171966525},
  {1.0, -1.9032724519862578, 0.90611900548774194},
  {1.0, -1.963876362855294, 0.96631352845751273},
};

inline void applyBandpass(double* samples, bool reverse) {
  for (const auto& section : BANDPASS) {
    // Direct-form II transposed state for a constant initial sample.
    const double seed = samples[reverse ? PADDED_SAMPLES - 1 : 0];
    double z1 = -section.gain * seed;
    double z2 = z1;
    for (size_t i = 0; i < PADDED_SAMPLES; ++i) {
      const size_t index = reverse ? PADDED_SAMPLES - 1 - i : i;
      const double scaled = section.gain * samples[index];
      const double filtered = scaled + z1;
      z1 = z2 - section.a1 * filtered;
      z2 = -scaled - section.a2 * filtered;
      samples[index] = filtered;
    }
  }
}

inline bool prepare(const uint32_t* raw, double* padded, float* normalized) {
  double* samples = padded + FILTER_PADDING;
  for (size_t i = 0; i < INPUT_SAMPLES; ++i) {
    const size_t numerator = i * RAW_RATE;
    const size_t lower = numerator / MODEL_RATE;
    const double alpha = double(numerator % MODEL_RATE) / MODEL_RATE;
    samples[i] = raw[lower] * (1.0 - alpha) + raw[lower + 1] * alpha;
  }
  // Mirror the reference demo's odd padding and forward/backward filtering.
  for (size_t i = 1; i <= FILTER_PADDING; ++i) {
    samples[-static_cast<int>(i)] = 2 * samples[0] - samples[i];
    samples[INPUT_SAMPLES - 1 + i] = 2 * samples[INPUT_SAMPLES - 1] - samples[INPUT_SAMPLES - 1 - i];
  }
  applyBandpass(padded, false);
  applyBandpass(padded, true);

  double mean = 0;
  for (size_t i = 0; i < INPUT_SAMPLES; ++i) mean += samples[i];
  mean /= INPUT_SAMPLES;
  double variance = 0;
  for (size_t i = 0; i < INPUT_SAMPLES; ++i) {
    const double centered = samples[i] - mean;
    variance += centered * centered;
  }
  const double deviation = std::sqrt(variance / INPUT_SAMPLES);
  if (!std::isfinite(deviation) || deviation <= 1e-8) return false;
  for (size_t i = 0; i < INPUT_SAMPLES; ++i) normalized[i] = float((samples[i] - mean) / (deviation + 1e-8));
  return true;
}

}  // namespace PpgNet
