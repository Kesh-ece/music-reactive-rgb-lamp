// -------- RGB LED PINS (PWM) --------
#define RED_PIN     9
#define GREEN_PIN   10
#define BLUE_PIN    11

// Set to false if your strip is common cathode
#define COMMON_ANODE true

// Timing
const unsigned long FADE_STEP_MS  = 10;   // rainbow speed
const unsigned long BEAT_FLASH_MS = 120;  // white flash duration

// State
unsigned long lastFadeTime = 0;
unsigned long beatUntil = 0;
int hue = 0;

// ---------- Helpers ----------
void setColor(int r, int g, int b) {
  if (COMMON_ANODE) {
    r = 255 - r;
    g = 255 - g;
    b = 255 - b;
  }
  analogWrite(RED_PIN, r);
  analogWrite(GREEN_PIN, g);
  analogWrite(BLUE_PIN, b);
}

// HSV → RGB (smooth rainbow)
void hsvToRgb(int h, int s, int v, int &r, int &g, int &b) {
  int region = h / 60;
  int remainder = (h % 60) * 255 / 60;

  int p = (v * (255 - s)) / 255;
  int q = (v * (255 - (s * remainder) / 255)) / 255;
  int t = (v * (255 - (s * (255 - remainder)) / 255)) / 255;

  switch (region) {
    case 0: r = v; g = t; b = p; break;
    case 1: r = q; g = v; b = p; break;
    case 2: r = p; g = v; b = t; break;
    case 3: r = p; g = q; b = v; break;
    case 4: r = t; g = p; b = v; break;
    default: r = v; g = p; b = q; break;
  }
}

// ---------- Setup ----------
void setup() {
  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  Serial.begin(115200);   // MUST match Python baud rate
}

// ---------- Loop ----------
void loop() {
  unsigned long now = millis();

  // ----- Read Serial from Python -----
  while (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    cmd.toUpperCase();

    if (cmd == "BEAT") {
      beatUntil = now + BEAT_FLASH_MS;
    }
  }

  // ----- BEAT = WHITE FLASH -----
  if (now < beatUntil) {
    setColor(255, 255, 255);   // BRIGHT WHITE
    return;
  }

  // ----- Normal rainbow fade -----
  if (now - lastFadeTime >= FADE_STEP_MS) {
    lastFadeTime = now;

    int r, g, b;
    hsvToRgb(hue, 255, 255, r, g, b);
    setColor(r, g, b);

    hue++;
    if (hue >= 360) hue = 0;
  }
}
