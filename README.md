# Music-Reactive RGB Lamp

Python audio analysis and embedded lighting control, developed through a serial PWM prototype and an ESP32 Wi-Fi-to-IR version.

**Project:** built, December 2025–January 2026. This repository preserves recovered source snapshots; the two control paths are documented separately.

## Serial PWM prototype

```text
PC audio → virtual audio input → Python energy detector
                                     │ USB serial: BEAT
                                     ↓
                              Arduino PWM → RGB lamp
```

- [Python sender](python/beat_sender_serial.py) captures audio, compares energy to an adaptive baseline, and sends newline-terminated `BEAT` messages.
- [Arduino firmware](firmware/project_lights/project_lights.ino) runs a rainbow fade and flashes white on each beat.
- Firmware uses PWM pins 9, 10, and 11, common-anode inversion, and serial at 115200 baud. Choose hardware with those PWM pins and suitable LED driver circuitry.

### Setup

Install the Python dependencies with `python -m pip install -r requirements.txt`. Route music into a virtual audio input, update `PORT` in the serial sender (the recovered default is COM3), upload the PWM sketch to compatible hardware, then run `python python/beat_sender_serial.py`.

## ESP32 Wi-Fi-to-IR version

```text
PC audio → Python FFT / adaptive band thresholds → UDP port 4210
                                                       ↓
                                               ESP32 → NEC IR → lamp
```

- [ESP32 firmware](firmware/lights_upgrade/lights_upgrade.ino) receives mode and beat messages and transmits NEC IR commands on GPIO 2.
- [Python sender](python/beat_sender_modes.py) detects bass and snare energy, applies cooldowns, and provides keyboard mode selection.
- ESP32 code requires the Arduino ESP32 core and IRremote library.
- Replace Wi-Fi placeholders in your local copy and set the sender's `ESP32_IP` to your device. The published IP is a documentation placeholder.

### Recovered protocol limitation

The firmware accepts `MODE1`, `MODE2`, `MODE3`, `BASS`, and `SNARE`. Mode 1 beat events flash white and return to smooth mode. Firmware Mode 2 cycles colors when it receives a beat event.

The newer Python sender sends named colors such as `RED1` in Mode 2, but the recovered firmware has no handler for those messages. That mode is not an interoperable pair in these snapshots. Mode 3 sends the firmware's white command, despite the Python UI calling it ambient mode. These differences are preserved and documented rather than presented as a tested release.

## Engineering work

Real-time audio capture, adaptive beat detection, FFT frequency bands, serial and UDP communication, PWM color control, NEC IR signaling, embedded timing, hardware integration, and iterative debugging.

The broader build included a modified commercial lamp and a custom enclosure. Matching enclosure CAD, final wiring, and photos have not been recovered for this repository.

## Verification and configuration

Python files pass a syntax check. Hardware flashing, audio routing, IR codes, and end-to-end behavior have not been retested in this packaging session. Credentials were replaced with placeholders in the published firmware; original local files were left unchanged.
