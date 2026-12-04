"""Run host regressions and compile the sketch with the installed ESP32 toolchain."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".runtime" / "firmware-checks"
SOURCE = ROOT / "firmware" / "ESP32_Firmware" / "ESP32_Firmware.ino"


def run(command):
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=60)
    if result.stdout:
        print(result.stdout, end="", flush=True)
    if result.stderr:
        print(result.stderr, end="", flush=True)
    result.check_returncode()


def create_fixtures(source):
    battery = source[source.index("float estimateLiPoPercent("):source.index("\nvoid readBattery() {")]
    queue_globals = source[source.index("const uint8_t QUEUE_MAX="):source.index("bool modemReady=")]
    queue_functions = source[source.index("bool queueEvent("):source.index("void gpsPump()")]
    at_reader = source[source.index("String readAT("):source.index("\nbool hasOK(")]
    max_constants = source[source.index("constexpr uint8_t MAX_ADDRESS"):source.index("HardwareSerial modem")]
    max_recovery = source[source.index("const char* maxConfigError()"):source.index("void evaluateHealthAlert(")]
    max_collection = source[source.index("void collectMAX() {"):source.index("// Approximate resting voltage")]
    fixture = r'''
#include <cassert>
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>
#include "../../firmware/ESP32_Firmware/modem_protocol.h"
#include "../../firmware/ESP32_Firmware/health_alerts.h"
using std::isfinite;
''' + battery + r'''
namespace QueueFixture {
using String = std::string;
struct QuietSerial {
  template<class... T> void printf(const char*, T...) {}
  void println(const char*) {}
} Serial;
std::string payload;
int snapshots = 0;
uint32_t clockMs = 1000;
constexpr uint32_t RETRY_MS = 15000;
uint32_t millis() { return clockMs; }
String makeJson(const String&) { ++snapshots; return payload; }
''' + queue_globals + queue_functions + r'''
}
void testQueuedSnapshots() {
  using namespace QueueFixture;
  using HealthAlerts::Level;
  payload = "{\"bpm\":123,\"spo2\":98}";
  assert(queueEvent("high_bpm", Level::Warning));
  assert(alerts[0].detectedAt == clockMs);
  payload = "{\"bpm\":null,\"spo2\":null}";
  assert(alerts[0].body == "{\"bpm\":123,\"spo2\":98}");
  queueEvent("high_bpm", Level::Warning);
  assert(alertCount == 1 && snapshots == 1);
  assert(queueEvent("high_bpm", Level::Urgent));
  queueEvent("button");
  payload = "{\"bpm\":80}";
  queueEvent("button");
  assert(alertCount == 4);
  assert(alerts[1].body == "{\"bpm\":null,\"spo2\":null}");
  assert(alerts[3].body == "{\"bpm\":80}");
  assert(nextEvent(clockMs) == 2);
  removeEvent(2);
  assert(alertCount == 3 && alerts[0].level == Level::Warning);
  alerts[2].attempted = true;
  alerts[2].lastAttempt = clockMs;
  assert(nextEvent(clockMs) == 1);
  assert(nextEvent(clockMs + RETRY_MS) == 2);
  while (alertCount < QUEUE_MAX) queueEvent("button");
  const String first = alerts[0].body;
  queueEvent("button");
  assert(alertCount == QUEUE_MAX && alerts[0].body == first);
  alertCount = 0;
  for (const auto* reason : {"low_bpm", "high_bpm", "low_spo2", "remote", "test-a", "test-b"}) {
    assert(queueEvent(reason, Level::Warning));
  }
  assert(!queueEvent("test-c", Level::Warning));
  assert(queueEvent("low_spo2", Level::Urgent));
  assert(queueEvent("button"));
}
namespace AtFixture {
class String : public std::string {
 public:
  using std::string::string;
  using std::string::operator=;
  bool isEmpty() const { return empty(); }
  int indexOf(const std::string& token) const {
    auto found = find(token);
    return found == npos ? -1 : static_cast<int>(found);
  }
  void remove(size_t start, size_t count) { erase(start, count); }
  bool startsWith(const std::string& prefix) const { return compare(0, prefix.size(), prefix) == 0; }
  void trim() {
    auto begin = find_first_not_of(" \r\n\t");
    if (begin == npos) { clear(); return; }
    erase(find_last_not_of(" \r\n\t") + 1);
    erase(0, begin);
  }
};
uint32_t clockMs = 0;
unsigned services = 0;
struct Chunk { uint32_t at; std::string data; };
std::vector<Chunk> chunks;
size_t chunk = 0, position = 0;
struct Modem {
  bool available() {
    while (chunk < chunks.size() && position >= chunks[chunk].data.size()) { ++chunk; position = 0; }
    return chunk < chunks.size() && chunks[chunk].at <= clockMs;
  }
  char read() { return chunks[chunk].data[position++]; }
} modem;
struct SerialMock { void write(char) {} } Serial;
uint32_t millis() { return clockMs; }
void delay(uint32_t duration) { clockMs += duration; }
void serviceDevice() { ++services; }
void noteModem(char) {}
void feed(std::vector<Chunk> response) {
  chunks = response; chunk = position = 0; clockMs = 0; services = 0;
}
''' + at_reader + r'''
}
void testAtReader() {
  using namespace AtFixture;
  feed({{0, "\r\n+HTTPACTION:"}, {40, " 1,200,12"}, {80, "\r\n"}});
  auto response = readAT(200, "+HTTPACTION:", false);
  assert(clockMs >= 80 && IotProtocol::parseHttpAction(response.c_str(), 1) == 200);
  assert(services >= 30);
  feed({{10, "DOWNLOAD"}});
  response = readAT(100, "DOWNLOAD", false);
  assert(clockMs < 100 && response.indexOf("DOWNLOAD") >= 0);
  feed({{0, "\r\n+CPIN: READY\r\n"}, {30, "OK\r\n"}});
  response = readAT(100, "+CPIN: READY", true);
  assert(clockMs >= 30 && response.indexOf("OK") >= 0);
  feed({{0, "\r\n+CME ERROR: SIM not inserted\r\n"}});
  response = readAT(100, "+CPIN: READY", true);
  assert(clockMs < 100 && response.indexOf("+CME ERROR:") >= 0);
  feed({});
  response = readAT(50, "+HTTPACTION:", false);
  assert(clockMs >= 50 && services >= 25);
  feed({{0, "+HTTPACTION: 1,200,12"}});
  response = readAT(50, "+HTTPACTION:", false);
  assert(clockMs >= 50 && IotProtocol::parseHttpAction(response.c_str(), 1) == -1);
  feed({{0, "\r\nOK\r\n"}, {20, "+CNTP: 6"}, {40, "\r\n"}});
  response = readAT(50000, "+CNTP:", true);
  assert(clockMs == 40 && IotProtocol::parseNtpResult(response.c_str()) == 6);
}
namespace MaxFixture {
''' + max_constants + r'''
constexpr int MAX_SDA=23, MAX_SCL=22, I2C_SPEED_STANDARD=100000, STORAGE_SIZE=4;
uint32_t nowMs=0, lastMaxPoll=0, lastMaxSample=0, lastMaxConfigCheck=0, nextMaxRetry=0;
uint32_t lastRed=0, lastIR=0, redBuf[100], irBuf[100];
int sampleCount=0, newSamples=0, resetCount=0;
int32_t bpm=0, spo2=0;
int8_t validBpm=0, validSpO2=0;
bool maxOK=false, maxBusStarted=false;
HealthAlerts::Episode lowBpmAlert, highBpmAlert, lowSpO2Alert;
uint32_t millis() { return nowMs; }
QueueFixture::QuietSerial Serial;
struct FakeBus {
  bool responds=true;
  unsigned starts=0, stops=0, byte=0;
  int mode=0x03;
  bool begin(int, int, int) { ++starts; return true; }
  void end() { ++stops; }
  void setTimeOut(int) {}
  void beginTransmission(int) {}
  void write(int) {}
  int endTransmission(bool) { return responds ? 0 : 2; }
  size_t requestFrom(int, size_t count, bool) { byte=0; return count; }
  int read() { return byte++ == 0 ? mode : MAX_LED_AMPLITUDE; }
} maxBus;
struct FakeSensor {
  bool producing=false, buffered=false;
  bool begin(FakeBus& bus, int, int) { return bus.responds; }
  void setup(int, int, int, int, int, int) { maxBus.mode=0x03; }
  void clearFIFO() {}
  bool available() { return buffered; }
  void nextSample() { buffered=false; }
  uint16_t check() { buffered=producing; return buffered; }
  uint32_t getFIFORed() { return 300; }
  uint32_t getFIFOIR() { return 400; }
} maxSensor;
struct FakeWaveform { void feed(uint32_t, uint32_t) {} } waveformCapture;
struct FakeEdge {
  void feed(uint32_t, uint32_t) {}
  const char* label(uint32_t) { return nullptr; }
} ppgEdge;
void resetMaxWindow() { ++resetCount; sampleCount=newSamples=validBpm=validSpO2=0; }
void evaluateHealthAlert(HealthAlerts::Episode&, HealthAlerts::Level, const char*, uint32_t, bool) {}
void maxim_heart_rate_and_oxygen_saturation(uint32_t*, int, uint32_t*, int32_t*, int8_t*, int32_t*, int8_t*) {}
''' + max_recovery + max_collection + r'''
}

void testMaxRecovery() {
  using namespace MaxFixture;
  serviceMaxRecovery();
  assert(maxOK && maxBus.starts == 1);
  maxSensor.producing=true;
  for (nowMs=40; nowMs<=2000; nowMs+=40) collectMAX();
  assert(maxOK && lastMaxSample == 2000 && lastIR == 400 && sampleCount == 0);

  maxSensor.producing=false;
  for (; nowMs<3500; nowMs+=10) collectMAX();
  assert(maxOK);
  validBpm=validSpO2=1;
  collectMAX();
  assert(!maxOK && lastIR == 0 && !validBpm && !validSpO2);
  serviceMaxRecovery();
  assert(maxOK && maxBus.stops == 1 && lastMaxSample == nowMs);

  maxBus.mode=0x83;
  nowMs+=MAX_CONFIG_CHECK_MS;
  collectMAX();
  assert(!maxOK);
  serviceMaxRecovery();
  assert(maxOK && maxBus.mode == 0x03 && maxBus.stops == 2);

  maxBus.responds=false;
  nowMs+=MAX_CONFIG_CHECK_MS;
  collectMAX();
  serviceMaxRecovery();
  assert(!maxOK && maxBus.starts == 4);
  maxBus.responds=true;
  nowMs+=MAX_RETRY_MS-1;
  serviceMaxRecovery();
  assert(!maxOK && maxBus.starts == 4);
  ++nowMs;
  serviceMaxRecovery();
  assert(maxOK && maxBus.starts == 5);
}
'''
    path = OUT / "fixtures.cpp"
    path.write_text(fixture, encoding="utf-8")
    return path


def compile_esp32():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    choices = sorted((local / "arduino/sketches").glob("*/compile_commands.json"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    entry = None
    for path in choices:
        for candidate in json.loads(path.read_text(encoding="utf-8-sig")):
            if candidate["file"].replace("\\", "/").endswith("/ESP32_Firmware.ino.cpp"):
                entry = candidate
                break
        if entry:
            break
    if not entry or not isinstance(entry.get("arguments"), list):
        raise RuntimeError("Cannot find structured ESP32 compiler arguments from Arduino IDE")
    arguments = entry["arguments"]
    flags = []
    index = 1
    replaced = False
    while index < len(arguments):
        arg = arguments[index]
        if arg in ("-o", "-MF", "-MT", "-MQ"):
            index += 2
            continue
        if arg in ("-c", "-MMD", "-MD", "-MP"):
            index += 1
            continue
        if arg.replace("\\", "/").endswith("/ESP32_Firmware.ino.cpp"):
            flags.extend(["-x", "c++", str(SOURCE)])
            replaced = True
        else:
            flags.append(arg)
        index += 1
    if not replaced:
        raise RuntimeError("Cannot identify the old sketch source argument")
    compilers = sorted((local / "Arduino15/packages/esp32/tools/esp-x32").glob(
        "*/bin/xtensa-esp32-elf-g++.exe"))
    if not compilers:
        raise RuntimeError("Installed ESP32 compiler not found")
    print("Compiling updated sketch for ESP32 Dev Module...", flush=True)
    run([str(compilers[-1]), *flags, "-c", "-o", str(OUT / "ESP32_Firmware.o")])
    print("PASS: ESP32 sketch compilation (object build; no device flash)", flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source = SOURCE.read_text(encoding="utf-8-sig")
    fixture = create_fixtures(source)
    compiler = shutil.which("g++")
    if not compiler:
        raise RuntimeError("Host g++ compiler not found")
    executable = OUT / "firmware_tests.exe"
    print("Building host regressions...", flush=True)
    run([compiler, "-std=c++11", "-Wall", "-Wextra",
         str(ROOT / "tests/firmware_protocol_test.cpp"), str(fixture), "-o", str(executable)])
    run([str(executable)])
    compile_esp32()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("CHECK FAILED:", error, file=sys.stderr)
        raise SystemExit(1)
