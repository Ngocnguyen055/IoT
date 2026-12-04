#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>
#include "../firmware/ESP32_Firmware/modem_protocol.h"
#include "../firmware/ESP32_Firmware/health_alerts.h"
#include "../firmware/ESP32_Firmware/ppg_preprocess.h"
#include "../firmware/ESP32_Firmware/sos_waveform.h"

float estimateLiPoPercent(float voltage);
void testQueuedSnapshots();
void testAtReader();
void testMaxRecovery();

void testHealthAlerts() {
  using namespace HealthAlerts;
  assert(lowBpm(39) == Level::Urgent && lowBpm(40) == Level::Warning);
  assert(lowBpm(59) == Level::Warning && lowBpm(60) == Level::None && lowBpm(0) == Level::None);
  assert(highBpm(100) == Level::None && highBpm(101) == Level::Warning);
  assert(highBpm(120) == Level::Warning && highBpm(121) == Level::Urgent && highBpm(260) == Level::None);
  assert(oxygen(0) == Level::None && oxygen(92) == Level::Urgent);
  assert(oxygen(93) == Level::Warning && oxygen(94) == Level::Warning && oxygen(95) == Level::None);

  Episode episode;
  for (uint32_t n = 0; n < 12000; n += 1000) {
    assert(episode.observe(Level::Warning, n, true) == Level::None);
  }
  assert(episode.observe(Level::Warning, 12000, true) == Level::Warning);
  episode.queued(Level::Warning, 12000);
  assert(episode.observe(Level::Warning, 13000, true) == Level::None);
  assert(episode.observe(Level::Urgent, 14000, false) == Level::None);
  assert(episode.observe(Level::Urgent, 15000, false) == Level::Urgent);
  episode.queued(Level::Urgent, 15000);
  assert(episode.observe(Level::Urgent, 16000, false) == Level::None);
  assert(episode.observe(Level::None, 17000, true) == Level::None);
  assert(episode.observe(Level::Urgent, 18000, true) == Level::None);
  assert(episode.observe(Level::Urgent, 19000, true) == Level::Urgent);

  Episode motion;
  for (uint32_t n = 0; n <= 14000; n += 1000) {
    assert(motion.observe(Level::Warning, n, n != 5000) == Level::None);
  }
  assert(motion.observe(Level::Warning, 20000, true) == Level::None);
  assert(motion.observe(Level::Urgent, 21000, true) == Level::None);
  assert(motion.observe(Level::Urgent, 24000, true) == Level::None);
  assert(motion.observe(Level::Urgent, 25000, true) == Level::Urgent);
}

void testPpgPreprocessing() {
  uint32_t raw[PpgNet::RAW_SAMPLES];
  double padded[PpgNet::PADDED_SAMPLES];
  float normalized[PpgNet::INPUT_SAMPLES];
  for (auto& sample : raw) sample = 80000;
  assert(!PpgNet::prepare(raw, padded, normalized));

  constexpr double twoPi = 6.283185307179586;
  for (size_t i = 0; i < PpgNet::RAW_SAMPLES; ++i) {
    raw[i] = static_cast<uint32_t>(80000 + 5000 * std::sin(twoPi * i / PpgNet::RAW_RATE));
  }
  assert(PpgNet::prepare(raw, padded, normalized));
  double mean = 0, energy = 0, alignment = 0;
  for (size_t i = 0; i < PpgNet::INPUT_SAMPLES; ++i) {
    assert(std::isfinite(normalized[i]));
    mean += normalized[i];
    energy += normalized[i] * normalized[i];
    alignment += normalized[i] * std::sin(twoPi * i / PpgNet::MODEL_RATE);
  }
  assert(std::fabs(mean / PpgNet::INPUT_SAMPLES) < 1e-6);
  assert(std::fabs(energy / PpgNet::INPUT_SAMPLES - 1) < 1e-6);
  assert(alignment / PpgNet::INPUT_SAMPLES > 0.65);
}

void testSosWaveform() {
  using namespace SosWaveform;
  Capture capture;
  Packet packet{};
  for (size_t i = 0; i < SAMPLES - 1; ++i) capture.feed(80000 + 50 * i, 40 * i);
  assert(!capture.encode(4990, "clean", packet));
  capture.feed(86250, 5000);
  assert(capture.encode(5018, "clean", packet));
  assert(std::strcmp(packet.codec, "ir-delta2-v1") == 0 && packet.ageMs == 18);
  assert(packet.length == 128 && packet.bytes[0] == 128 && packet.bytes[1] == 56 && packet.bytes[2] == 1);
  assert(packet.bytes[3] == 100);
  for (size_t i = 4; i < packet.length; ++i) assert(packet.bytes[i] == 0);
  assert(capture.encode(5018, "noisy", packet));
  assert(std::strcmp(packet.codec, "ir-delta-v1") == 0 && packet.bytes[4] == 100);
  assert(!capture.encode(5121, "clean", packet));
  capture.feed(81000, 5200);
  assert(!capture.encode(5200, "clean", packet));
  for (size_t i = 0; i < SAMPLES + 1; ++i) capture.feed(i % 2 ? 50000 : 260000, 6000 + 40 * i);
  const uint32_t latest = 6000 + 40 * SAMPLES;
  assert(capture.encode(latest, nullptr, packet));
  assert(std::strcmp(packet.codec, "ir-raw-v1") == 0 && packet.length == RAW_BYTES);
  assert(packet.bytes[0] == 80 && packet.bytes[1] == 195 && packet.bytes[2] == 0);
  capture.reset();
  assert(!capture.encode(latest, "clean", packet));

  char id[20]{};
  assert(IotProtocol::parseSosId("\r\nOK\r\n+HTTPREAD: DATA,10\r\nSOS-ID=42\n", id));
  assert(std::strcmp(id, "42") == 0);
  assert(!IotProtocol::parseSosId("SOS-ID=42", id));
  assert(!IotProtocol::parseSosId("SOS-ID=9223372036854775808\n", id));
}

int main() {
  char url[384];
  assert(IotProtocol::joinUrl("https://example.trycloudflare.com ",
                             "/api/device/telemetry", url, sizeof(url)));
  assert(std::strcmp(url, "https://example.trycloudflare.com/api/device/telemetry") == 0);
  assert(IotProtocol::joinUrl(" \thttps://example.trycloudflare.com///\r\n",
                             " /api/device/command?device_id=ngoc-01 \n", url, sizeof(url)));
  assert(std::strcmp(url, "https://example.trycloudflare.com/api/device/command?device_id=ngoc-01") == 0);
  assert(IotProtocol::joinUrl("https://example.trycloudflare.com", "/", url, sizeof(url)));
  assert(std::strcmp(url, "https://example.trycloudflare.com/") == 0);
  assert(!IotProtocol::joinUrl("https://bad host", "/api", url, sizeof(url)));
  assert(!IotProtocol::joinUrl("http://example.com", "/api", url, sizeof(url)));
  assert(!IotProtocol::joinUrl("https://", "/api", url, sizeof(url)));
  assert(!IotProtocol::joinUrl("https://example.com", "/bad path", url, sizeof(url)));
  char shortBuffer[4] = "old";
  assert(!IotProtocol::joinUrl("https://example.com", "/api", shortBuffer, sizeof(shortBuffer)));
  assert(shortBuffer[0] == '\0');
  assert(!IotProtocol::joinUrl(nullptr, "/", url, sizeof(url)));

  assert(!IotProtocol::containsCompleteLine("\r\n+HTTPACTION: 1,200,12", "+HTTPACTION:"));
  assert(IotProtocol::containsCompleteLine("\r\n+HTTPACTION: 1,200,12\r\n", "+HTTPACTION:"));
  assert(IotProtocol::parseHttpAction("\r\n+HTTPACTION: 1,200,12", 1) == -1);
  assert(IotProtocol::parseHttpAction("\r\nOK\r\n+HTTPACTION: 1,200,12\r\n", 1) == 200);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 0,200,4\n", 1) == -1);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 0,200,4\n+HTTPACTION: 1,201,0\r\n", 1) == 201);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 1,603,0\r\n", 1) == 603);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 1,200,\r\n", 1) == -1);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 1,200,-1\r\n", 1) == -1);
  assert(IotProtocol::parseHttpAction("+HTTPACTION: 1,200,12junk\r\n", 1) == -1);
  assert(IotProtocol::parseNtpResult("\r\nOK\r\n+CNTP: 0\r\n") == 0);
  assert(IotProtocol::parseNtpResult("+CNTP: 0") == -1);
  assert(IotProtocol::parseNtpResult("+CNTP: 0junk\r\n") == -1);
  assert(IotProtocol::parseNtpResult("echo +CNTP: 0\r\n") == -1);

  assert(estimateLiPoPercent(2.988f) == 0.0f);
  assert(estimateLiPoPercent(3.0f) == 0.0f);
  assert(std::fabs(estimateLiPoPercent(3.8f) - 45.0f) < 0.01f);
  assert(estimateLiPoPercent(4.2f) == 100.0f);
  assert(std::isnan(estimateLiPoPercent(NAN)));
  testQueuedSnapshots();
  testAtReader();
  testPpgPreprocessing();
  testHealthAlerts();
  testSosWaveform();
  testMaxRecovery();
  std::cout << "PASS: modem protocol, event queue, battery, PPG, alert thresholds, SOS waveform and MAX30102 recovery\n";
}
