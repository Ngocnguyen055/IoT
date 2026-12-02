#pragma once

#include <Arduino.h>

#if __has_include("ppgnet_model.local.h")
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include "ppgnet_inference.h"

class PpgEdge {
 public:
  void begin() {
    input_ = xQueueCreate(1, sizeof(Window));
    output_ = xQueueCreate(1, sizeof(Result));
    if (!input_ || !output_ || xTaskCreatePinnedToCore(work, "ppg-ai", 8192, this, 1, nullptr, 0) != pdPASS) {
      if (input_) vQueueDelete(input_);
      if (output_) vQueueDelete(output_);
      input_ = nullptr;
      output_ = nullptr;
      Serial.println("[PPG-AI] Cannot start inference task");
      return;
    }
    Serial.printf("[PPG-AI] PPGNet ready, checkpoint=%.12s\n", PpgNetWeights::SHA256);
  }

  void reset() {
    if (count_ == 0) return;
    count_ = 0;
    cursor_ = 0;
    sinceSubmission_ = 0;
    ++generation_;
    latest_ = {};
  }

  void feed(uint32_t sample, uint32_t now) {
    if (!input_) return;
    samples_[cursor_] = sample;
    cursor_ = (cursor_ + 1) % PpgNet::RAW_SAMPLES;
    if (count_ < PpgNet::RAW_SAMPLES) ++count_;
    ++sinceSubmission_;
    if (count_ != PpgNet::RAW_SAMPLES || sinceSubmission_ < 4 * PpgNet::RAW_RATE) return;
    sinceSubmission_ = 0;
    submission_.generation = generation_;
    submission_.capturedAt = now;
    for (size_t i = 0; i < PpgNet::RAW_SAMPLES; ++i) {
      submission_.samples[i] = samples_[(cursor_ + i) % PpgNet::RAW_SAMPLES];
    }
    xQueueOverwrite(input_, &submission_);
  }

  void poll(uint32_t now) {
    Result result;
    if (!output_ || xQueueReceive(output_, &result, 0) != pdTRUE) return;
    if (result.generation != generation_ || now - result.capturedAt > FRESH_MS) return;
    latest_ = result;
    const char* state = label(now);
    Serial.printf("[PPG-AI] state=%s inference_ms=%lu\n", state ? state : "unavailable",
                  static_cast<unsigned long>(result.elapsed));
  }

  const char* label(uint32_t now) const {
    if (now - latest_.capturedAt > FRESH_MS) return nullptr;
    if (latest_.state == Clean) return "clean";
    return latest_.state == Noisy ? "noisy" : nullptr;
  }

 private:
  static constexpr uint32_t FRESH_MS = 6000;
  enum State : uint8_t { Unavailable, Noisy, Clean };
  struct Window {
    uint32_t generation;
    uint32_t capturedAt;
    uint32_t samples[PpgNet::RAW_SAMPLES];
  };
  struct Result {
    uint32_t generation;
    uint32_t capturedAt;
    uint32_t elapsed;
    State state;
  };

  static void work(void* context) {
    auto& edge = *static_cast<PpgEdge*>(context);
    Window window;
    for (;;) {
      if (xQueueReceive(edge.input_, &window, portMAX_DELAY) != pdTRUE) continue;
      const uint32_t started = millis();
      const State state = edge.infer(window);
      const Result result{window.generation, window.capturedAt, millis() - started, state};
      xQueueOverwrite(edge.output_, &result);
    }
  }

  State infer(const Window& window) {
    if (!PpgNet::prepare(window.samples, padded_, normalized_)) return Unavailable;
    float logits[2];
    model_.predict(normalized_, logits);
    if (!std::isfinite(logits[0]) || !std::isfinite(logits[1])) return Unavailable;
    return logits[1] > logits[0] ? Clean : Noisy;
  }

  QueueHandle_t input_ = nullptr, output_ = nullptr;
  PpgNet::Inference model_;
  uint32_t samples_[PpgNet::RAW_SAMPLES];
  size_t cursor_ = 0, count_ = 0, sinceSubmission_ = 0;
  uint32_t generation_ = 0;
  Window submission_{};
  Result latest_{};
  double padded_[PpgNet::PADDED_SAMPLES];
  float normalized_[PpgNet::INPUT_SAMPLES];
};
#else
class PpgEdge {
 public:
  void begin() { Serial.println("[PPG-AI] Checkpoint not embedded"); }
  void reset() {}
  void feed(uint32_t, uint32_t) {}
  void poll(uint32_t) {}
  const char* label(uint32_t) const { return nullptr; }
};
#endif
