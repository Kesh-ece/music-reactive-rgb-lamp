import time
import numpy as np
import serial
import sounddevice as sd

# ---------------- Serial (Arduino) ----------------
PORT = "COM3"
BAUD = 115200

ser = serial.Serial(PORT, BAUD, timeout=0)
time.sleep(2)

def send(cmd: str):
    ser.write((cmd.strip() + "\n").encode("utf-8"))

# ---------------- Find Virtual Audio Cable input ----------------
def find_vac_device():
    devs = sd.query_devices()
    candidates = []

    for i, d in enumerate(devs):
        name = d["name"].lower()
        if d["max_input_channels"] > 0:
            if (
                "virtual audio cable" in name
                or "vb-audio" in name
                or ("line 1" in name and "virtual" in name)
            ):
                candidates.append((i, d))

    if not candidates:
        raise RuntimeError(
            "Virtual Audio Cable input not found.\n"
            "Run: python -c \"import sounddevice as sd; print(sd.query_devices())\"\n"
            "and confirm 'Line 1 (Virtual Audio Cable)' exists as an INPUT."
        )

    return candidates[0]  # (device_id, device_info)

DEVICE_ID, DEVICE_INFO = find_vac_device()
DEVICE_NAME = DEVICE_INFO["name"]
MAX_CH = DEVICE_INFO["max_input_channels"]

print(f"Using VAC input device: {DEVICE_ID} - {DEVICE_NAME} (max_in={MAX_CH})")
print("Play music routed to Line 1. Ctrl+C to stop.")

# ---------------- Audio + beat detection ----------------
SAMPLE_RATE = 48000
BLOCK = 1024
CHANNELS = 2 if MAX_CH >= 2 else 1   # VAC is normally stereo

COOLDOWN_SEC = 0.1   # minimum time between beats
SENSITIVITY = 1.6     # lower = more beats, higher = fewer
alpha = 0.02          # baseline smoothing

ema_energy = 0.0
ema_var = 1e-6
last_beat = 0.0
beat_count = 0

def audio_callback(indata, frames, time_info, status):
    global ema_energy, ema_var, last_beat, beat_count

    # stereo -> mono if needed
    if indata.shape[1] >= 2:
        x = np.mean(indata[:, :2], axis=1).astype(np.float32)
    else:
        x = indata[:, 0].astype(np.float32)

    e = float(np.mean(x * x))

    diff = e - ema_energy
    ema_energy += alpha * diff
    ema_var = (1 - alpha) * ema_var + alpha * (diff * diff)

    thresh = ema_energy + SENSITIVITY * np.sqrt(ema_var + 1e-12)

    now = time.time()
    if e > thresh and (now - last_beat) > COOLDOWN_SEC:
        last_beat = now
        beat_count += 1
        print(f"BEAT {beat_count}")
        send("BEAT")

try:
    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        blocksize=BLOCK,
        device=DEVICE_ID,
        channels=CHANNELS,
        dtype="float32",
        callback=audio_callback,
    ):
        while True:
            time.sleep(0.2)

except KeyboardInterrupt:
    pass
finally:
    ser.close()
