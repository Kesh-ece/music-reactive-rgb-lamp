#include <WiFi.h>
#include <WiFiUdp.h>
#include <IRremote.hpp>

// ================= WIFI =================
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";

const uint16_t UDP_PORT = 4210;
WiFiUDP udp;

// ================= IR =================
#define IR_LED_PIN 2
static const uint16_t LAMP_ADDR = 0xEF00;

enum LampCmd : uint8_t {
  CMD_RED    = 0x04,
  CMD_GREEN  = 0x05,
  CMD_BLUE   = 0x06,
  CMD_WHITE  = 0x07,
  CMD_FLASH  = 0x14,
  CMD_STROBE = 0x15,
  CMD_FADE   = 0x16,
  CMD_SMOOTH = 0x17,
};

// MODE 2 color cycle (includes 1–4 buttons)
const uint8_t COLOR_CYCLE[] = {
  0x04, 0x05, 0x06, 0x07,
  0x08, 0x09, 0x0A, 0x0B,
  0x0C, 0x0D, 0x0E, 0x0F,
  0x10, 0x11, 0x12, 0x13
};
const uint8_t COLOR_COUNT = sizeof(COLOR_CYCLE);

// ================= STATE =================
enum Mode { MODE1, MODE2, MODE3 };
Mode currentMode = MODE1;

uint8_t colorIndex = 0;

// ---- MODE 1 flash control ----
bool flashActive = false;
uint32_t flashEndTime = 0;
const uint16_t FLASH_TIME_MS = 90;

// ---- Beat debounce (ALL MODES) ----
uint32_t lastBeatTime = 0;
const uint16_t BEAT_LOCKOUT_MS = 120;

// ================= HELPERS =================
void sendIR(uint8_t cmd) {
  IrSender.sendNEC(LAMP_ADDR, cmd, 0);
}

void onBeat() {
  uint32_t now = millis();

  // Ignore rapid retriggers (vocals / noise)
  if (now - lastBeatTime < BEAT_LOCKOUT_MS) return;
  lastBeatTime = now;

  if (currentMode == MODE1) {
    if (!flashActive) {
      sendIR(CMD_WHITE);
      flashActive = true;
      flashEndTime = now + FLASH_TIME_MS;
    }
  }

  else if (currentMode == MODE2) {
    sendIR(COLOR_CYCLE[colorIndex]);
    colorIndex = (colorIndex + 1) % COLOR_COUNT;
  }
}

// ================= SETUP =================
void setup() {
  Serial.begin(115200);

  IrSender.begin(IR_LED_PIN);

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) delay(200);

  udp.begin(UDP_PORT);

  // Default lamp state
  sendIR(CMD_SMOOTH);
}

// ================= LOOP =================
void loop() {
  // -------- UDP RECEIVE --------
  char packet[32];
  int size = udp.parsePacket();

  if (size) {
    int len = udp.read(packet, sizeof(packet) - 1);
    packet[len] = 0;

    String msg = String(packet);
    msg.trim();

    Serial.println("RX: " + msg);

    if (msg == "MODE1") {
      currentMode = MODE1;
      flashActive = false;
      sendIR(CMD_SMOOTH);
    }
    else if (msg == "MODE2") {
      currentMode = MODE2;
      flashActive = false;
      sendIR(CMD_SMOOTH);
    }
    else if (msg == "MODE3") {
      currentMode = MODE3;
      flashActive = false;
      sendIR(CMD_WHITE);
    }
    else if (msg == "BASS" || msg == "SNARE") {
      onBeat();
    }
  }

  // -------- MODE 1 FLASH RETURN --------
  if (currentMode == MODE1 && flashActive && millis() > flashEndTime) {
    sendIR(CMD_SMOOTH);
    flashActive = false;
  }
}