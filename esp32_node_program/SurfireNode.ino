
#include "esp_system.h"
#include <WiFi.h>
#include <HTTPClient.h>

// ==========================================
// SURFIRE CONFIGURATION
// ==========================================

const char* ssid = "Perpustakaan";
const char* password = "SMAPJHEBAT";

const char* serverUrl =
  "http://192.168.0.93:8000";

const char* nodeId = "node-01";

// ==========================================
// MQ-2 CONFIGURATION
// ==========================================

const int MQ2_PIN = 34;

// ==========================================
// RELAY CONFIGURATION
// ==========================================

// ESP32 D4 = GPIO4
const int RELAY_PIN = 4;

// Active LOW relay:
// LOW  = ON
// HIGH = OFF

bool pumpActive = false;

// ==========================================
// TIMING
// ==========================================

unsigned long lastTelemetry = 0;
unsigned long lastCommandPoll = 0;

const unsigned long telemetryInterval = 3000;
const unsigned long commandPollInterval = 1000;

// ==========================================
// READ MQ-2
// ==========================================

int readMQ2() {
  const int samples = 10;
  long total = 0;

  for (int i = 0; i < samples; i++) {
    total += analogRead(MQ2_PIN);
    delay(10);
  }

  return total / samples;
}

// ==========================================
// PUMP CONTROL
// ==========================================

void pumpOn() {
  digitalWrite(RELAY_PIN, LOW);
  pumpActive = true;

  Serial.println("[PUMP] ON - Relay activated");
}

void pumpOff() {
  digitalWrite(RELAY_PIN, HIGH);
  pumpActive = false;

  Serial.println("[PUMP] OFF - Relay deactivated");
}

// ==========================================
// SETUP
// ==========================================

void setup() {
  Serial.begin(115200);
  Serial.printf(
    "[BOOT] Reset reason: %d\n",
    (int)esp_reset_reason()
  );
  delay(1000);

  Serial.println("\n==============================");
  Serial.println(" SURFIRE ESP32 - NODE 01");
  Serial.println("==============================");

  // Set relay's inactive output level before enabling output
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, HIGH);

  pumpActive = false;

  Serial.println("[RELAY] Initialized - Pump OFF");

  analogReadResolution(12);
  analogSetPinAttenuation(MQ2_PIN, ADC_11db);

  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);

  Serial.print("Connecting to WiFi");

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nWiFi connected!");

  Serial.print("ESP32 IP: ");
  Serial.println(WiFi.localIP());
}

// ==========================================
// SEND TELEMETRY
// ==========================================

void sendTelemetry() {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Disconnected");
    return;
  }

  int gasValue = readMQ2();

  Serial.print("[MQ-2] Analog reading: ");
  Serial.println(gasValue);

  HTTPClient http;

  String endpoint =
    String(serverUrl) +
    "/api/nodes/" + nodeId +
    "/telemetry";

  http.begin(endpoint);
  http.setTimeout(3000);
  http.addHeader("Content-Type", "application/json");

  String payload =
    "{\"gas_raw\":" + String(gasValue) + "}";

  Serial.print("[HTTP] Sending: ");
  Serial.println(payload);

  int httpCode = http.POST(payload);

  Serial.print("[HTTP] Response code: ");
  Serial.println(httpCode);

  if (httpCode > 0) {
    Serial.println(http.getString());
  } else {
    Serial.println(http.errorToString(httpCode));
  }

  http.end();
}

// ==========================================
// COMMAND POLLING
// ==========================================

void pollCommands() {

  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  HTTPClient http;

  String endpoint =
    String(serverUrl) +
    "/api/nodes/" + nodeId +
    "/commands/next";

  http.begin(endpoint);
  http.setTimeout(3000);

  int httpCode = http.GET();

  if (httpCode == HTTP_CODE_OK) {

    String response = http.getString();

    Serial.print("[COMMAND] Received: ");
    Serial.println(response);

    if (response.indexOf("\"pump_on\"") >= 0) {
      pumpOn();
    }
    else if (response.indexOf("\"pump_off\"") >= 0) {
      pumpOff();
    }

  } else if (httpCode < 0) {

    Serial.print("[COMMAND] Request failed: ");
    Serial.println(http.errorToString(httpCode));

  }

  http.end();
}

// ==========================================
// MAIN LOOP
// ==========================================

void loop() {

  // WiFi reconnection
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Reconnecting...");
    WiFi.reconnect();

    delay(1000);
    return;
  }

  // Telemetry
  if (millis() - lastTelemetry >= telemetryInterval) {
    lastTelemetry = millis();
    sendTelemetry();
  }

  // Command polling
  if (millis() - lastCommandPoll >= commandPollInterval) {
    lastCommandPoll = millis();
    pollCommands();
  }
}
