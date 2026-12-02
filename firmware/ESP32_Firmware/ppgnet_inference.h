#pragma once

#include <cstddef>
#include "ppg_preprocess.h"
#include "ppgnet_model.local.h"

namespace PpgNet {

class Inference {
 public:
  void predict(const float* input, float (&logits)[2]) {
    using namespace PpgNetWeights;
    poolConvolution<1, 16, 7, INPUT_SAMPLES>(input, CONV1_WEIGHTS, CONV1_BIAS, first_);
    poolConvolution<16, 32, 5, INPUT_SAMPLES / 2>(first_, CONV2_WEIGHTS, CONV2_BIAS, second_);

    constexpr int samples = INPUT_SAMPLES / 4;
    logits[0] = HEAD_BIAS[0];
    logits[1] = HEAD_BIAS[1];
    for (int channel = 0; channel < 64; ++channel) {
      float total = 0;
      const float* kernel = CONV3_WEIGHTS + channel * 32 * 3;
      for (int position = 0; position < samples; ++position) {
        total += convolveRelu<32, 3, samples>(second_, position, kernel, CONV3_BIAS[channel]);
      }
      const float average = total / samples;
      logits[0] += HEAD_WEIGHTS[channel] * average;
      logits[1] += HEAD_WEIGHTS[64 + channel] * average;
    }
  }

 private:
  template<int Channels, int Kernel, int Samples>
  static float convolveRelu(const float* input, int position, const float* weights, float bias) {
    const int start = position - Kernel / 2;
    const int firstTap = start < 0 ? -start : 0;
    const int endTap = start + Kernel > Samples ? Samples - start : Kernel;
    float value = bias;
    for (int channel = 0; channel < Channels; ++channel) {
      const float* samples = input + channel * Samples;
      const float* taps = weights + channel * Kernel;
      for (int tap = firstTap; tap < endTap; ++tap) value += taps[tap] * samples[start + tap];
    }
    return value > 0 ? value : 0;
  }

  template<int Channels, int Outputs, int Kernel, int Samples>
  static void poolConvolution(const float* input, const float (&weights)[Outputs * Channels * Kernel],
                              const float (&bias)[Outputs], float* output) {
    for (int channel = 0; channel < Outputs; ++channel) {
      const float* kernel = weights + channel * Channels * Kernel;
      for (int position = 0; position < Samples; position += 2) {
        const float a = convolveRelu<Channels, Kernel, Samples>(input, position, kernel, bias[channel]);
        const float b = convolveRelu<Channels, Kernel, Samples>(input, position + 1, kernel, bias[channel]);
        *output++ = a > b ? a : b;
      }
    }
  }

  float first_[16 * (INPUT_SAMPLES / 2)];
  float second_[32 * (INPUT_SAMPLES / 4)];
};

}  // namespace PpgNet
