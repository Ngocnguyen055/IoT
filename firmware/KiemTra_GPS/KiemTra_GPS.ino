#include <Arduino.h>
#include <TinyGPS++.h>

// Diagnostic sketch for the existing wiring. No commands are sent to the GPS.
// This temporarily replaces SOS, health monitoring, and uploads on the ESP32.
const int GPS_RX = 18;  // Connects to the GPS module's TX.
const int GPS_TX = 19;  // Existing connection to the GPS module's RX.
const uint32_t GPS_BAUD = 9600;
const uint32_t REPORT_MS = 5000;

HardwareSerial gpsPort(2);
TinyGPSPlus gps;
char nmeaLine[128];
size_t lineLength = 0;
bool lineOverflow = false;
uint8_t sampleBytes[32];
size_t sampleLength = 0;
uint32_t lastReport = 0;
uint32_t previousChars = 0;

void showRawByte(uint8_t value) {
  if (sampleLength < sizeof(sampleBytes)) sampleBytes[sampleLength++] = value;

  if (value == '$') {
    lineLength = 0;
    lineOverflow = false;
  }
  if (value == '\r' || value == '\n') {
    if (lineLength > 0) {
      nmeaLine[lineLength] = '\0';
      Serial.print("[NMEA] ");
      Serial.print(nmeaLine);
      Serial.println(lineOverflow ? " [TRUNCATED]" : "");
    }
    lineLength = 0;
    lineOverflow = false;
    return;
  }
  // Capture NMEA lines from '$'; binary/partial data remains visible in HEX.
  if (lineLength == 0 && value != '$') return;
  if (lineLength < sizeof(nmeaLine) - 1) {
    nmeaLine[lineLength++] = value >= 32 && value <= 126 ? char(value) : '.';
  } else {
    lineOverflow = true;
  }
}

void reportGps() {
  uint32_t now = millis();
  if (now - lastReport < REPORT_MS) return;
  lastReport = now;
  uint32_t chars = gps.charsProcessed();
  bool freshFix = gps.location.isValid() && gps.location.age() < 10000;
  Serial.printf("\n[GPS-TEST] uptime_s=%lu chars=%lu delta=%lu nmea_ok=%lu nmea_bad=%lu fix=%s sats_valid=%u sats=%lu\n",
    (unsigned long)(now / 1000), (unsigned long)chars,
    (unsigned long)(chars - previousChars),
    (unsigned long)gps.passedChecksum(), (unsigned long)gps.failedChecksum(),
    freshFix ? "YES" : "NO", unsigned(gps.satellites.isValid()),
    (unsigned long)(gps.satellites.isValid() ? gps.satellites.value() : 0));
  previousChars = chars;

  Serial.print("[HEX] ");
  if (sampleLength == 0) Serial.print("NO_NEW_BYTES");
  for (size_t i = 0; i < sampleLength; ++i) Serial.printf("%02X ", unsigned(sampleBytes[i]));
  Serial.println();
  sampleLength = 0;

  if (freshFix) {
    Serial.printf("[POSITION] lat=%.6f lon=%.6f age_ms=%lu\n",
      gps.location.lat(), gps.location.lng(), (unsigned long)gps.location.age());
  } else {
    Serial.println("[POSITION] NO_FRESH_FIX");
  }
}

void setup() {
  Serial.begin(115200);
  delay(300);
  gpsPort.begin(GPS_BAUD, SERIAL_8N1, GPS_RX, GPS_TX);
  Serial.println("\n[FIRMWARE] GPS-only diagnostic 2026-12-01");
  Serial.printf("[GPS-CONFIG] RX=%d TX=%d baud=%lu USB=115200\n",
    GPS_RX, GPS_TX, (unsigned long)GPS_BAUD);
  Serial.println("[INFO] Read-only GPS test. SOS, health sensors, and web uploads are not running.");
  Serial.println("[INFO] Raw NMEA lines and a GPS-TEST/HEX summary every 5 seconds follow.");
}

void loop() {
  while (gpsPort.available()) {
    uint8_t value = uint8_t(gpsPort.read());
    gps.encode(char(value));
    showRawByte(value);
  }
  reportGps();
  delay(1);
}
