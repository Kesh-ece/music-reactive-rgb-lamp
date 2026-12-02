import socket
import sys
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

# ==========================================================
# USER CONFIG
# ==========================================================
ESP32_IP = "192.0.2.1"   # <- set to your ESP32 IP
ESP32_PORT = 4210

# If you want to force a specific input device index, set this
# to an int (e.g., 5). Otherwise leave as None to auto-detect.
AUDIO_DEVICE = None

# Beat detection tuning
BASS_RANGE = (30, 160)       # Hz (tightened a bit for better bass isolation)
SNARE_RANGE = (200, 2400)    # Hz (snare / hats / presence)

ADAPTIVE_WINDOW = 80         # frames in rolling window (bigger = smoother)
BASS_MULT = 1.9              # higher = fewer bass hits
SNARE_MULT = 1.7             # higher = fewer snare hits

# Anti-spam / stability
COOLDOWN_BASS = 0.08         # seconds
COOLDOWN_SNARE = 0.06        # seconds
COOLDOWN_MODE2 = 0.06         # seconds (any hit -> one random color in Mode 2)

# MODE 2 palette (per your request): ONLY these, randomized on each hit
MODE2_COLORS = [
    'RED1', 'RED2', 'RED3', 'RED4',
    'GREEN1', 'GREEN2', 'GREEN3', 'GREEN4',
    'BLUE1', 'BLUE2', 'BLUE3', 'BLUE4',
]

MIN_WARMUP_FRAMES = 12

BLOCK_SIZE = 1024            # audio block size

# ==========================================================
# NETWORK
# ==========================================================
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def send(msg: str) -> None:
    """Best-effort UDP send (won't crash your audio callback)."""
    try:
        sock.sendto(msg.encode("utf-8"), (ESP32_IP, ESP32_PORT))
    except OSError:
        # If WiFi hiccups, ignore rather than killing the stream.
        pass

# ==========================================================
# DEVICE HELPERS
# ==========================================================
VAC_HINTS = (
    "virtual audio cable",
    "vb-audio",
    "cable output",
    "cable",
    "vac",
    "virtual",
)

def list_inputs() -> None:
    print("\nAvailable INPUT devices:")
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            print(f"  [{i}] {d['name']} (in={d['max_input_channels']}, default_sr={d.get('default_samplerate')})")
    print("")

def pick_input_device() -> tuple[int, dict]:
    devices = sd.query_devices()

    # 1) If user forced an index, validate it.
    if AUDIO_DEVICE is not None:
        if 0 <= AUDIO_DEVICE < len(devices) and devices[AUDIO_DEVICE].get("max_input_channels", 0) > 0:
            return AUDIO_DEVICE, devices[AUDIO_DEVICE]
        raise RuntimeError(f"AUDIO_DEVICE={AUDIO_DEVICE} is not a valid INPUT device index on this machine")

    # 2) Auto-detect based on common VAC/VB Cable names.
    for i, d in enumerate(devices):
        if d.get("max_input_channels", 0) <= 0:
            continue
        name = d.get("name", "").lower()
        if any(h in name for h in VAC_HINTS):
            return i, d

    # 3) Nothing found — print list so user can pick.
    list_inputs()
    raise RuntimeError(
        "Could not auto-detect Virtual Audio Cable / VB-Audio input. "
        "Set AUDIO_DEVICE to the correct input index from the list above."
    )

# ==========================================================
# STATE
# ==========================================================
# ==========================================================
# STATE
# ==========================================================

# Modes:
#   1 -> your original Mode 1 (ESP decides behavior; we send BASS/SNARE)
#   2 -> randomized colors on each hit (RED1-4/GREEN1-4/BLUE1-4 only)
#   3 -> ambient only (no hit messages)
current_mode = 1
mode_lock = threading.Lock()

bass_history = deque(maxlen=ADAPTIVE_WINDOW)
snare_history = deque(maxlen=ADAPTIVE_WINDOW)

running = True
last_bass = 0.0
last_snare = 0.0
last_mode2 = 0.0
warmup_frames = 0

# ==========================================================
# AUDIO CALLBACK
# ==========================================================

def make_callback(sample_rate: int, channels: int):
    # precompute FFT freqs for the given block size
    freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / sample_rate)

    bass_mask = (freqs >= BASS_RANGE[0]) & (freqs <= BASS_RANGE[1])
    snare_mask = (freqs >= SNARE_RANGE[0]) & (freqs <= SNARE_RANGE[1])

    def audio_callback(indata, frames, time_info, status):
        nonlocal freqs, bass_mask, snare_mask
        global last_bass, last_snare, last_mode2, warmup_frames

        if status:
            # Don't spam; sounddevice status often repeats.
            # Print once in a while if needed.
            pass

        if frames == 0:
            return

        # Convert to mono safely (VAC can be mono or stereo depending on setup)
        if channels == 1:
            audio = indata[:, 0]
        else:
            audio = np.mean(indata[:, :channels], axis=1)

        # If blocksize != BLOCK_SIZE for some reason, recompute masks.
        if len(audio) != BLOCK_SIZE:
            local_freqs = np.fft.rfftfreq(len(audio), 1.0 / sample_rate)
            local_fft = np.abs(np.fft.rfft(audio))

            bass_energy = float(np.sum(local_fft[(local_freqs >= BASS_RANGE[0]) & (local_freqs <= BASS_RANGE[1])]))
            snare_energy = float(np.sum(local_fft[(local_freqs >= SNARE_RANGE[0]) & (local_freqs <= SNARE_RANGE[1])]))
        else:
            fft = np.abs(np.fft.rfft(audio))
            bass_energy = float(np.sum(fft[bass_mask]))
            snare_energy = float(np.sum(fft[snare_mask]))

        bass_history.append(bass_energy)
        snare_history.append(snare_energy)

        warmup_frames += 1
        if warmup_frames < MIN_WARMUP_FRAMES or len(bass_history) < MIN_WARMUP_FRAMES:
            return

        bass_avg = float(np.mean(bass_history))
        snare_avg = float(np.mean(snare_history))

        # Avoid divide-by-zero behavior on silence
        bass_avg = max(bass_avg, 1e-9)
        snare_avg = max(snare_avg, 1e-9)

        now = time.time()

        bass_hit = bass_energy > bass_avg * BASS_MULT
        snare_hit = snare_energy > snare_avg * SNARE_MULT

        # Mode behavior
        with mode_lock:
            mode = current_mode

        if mode == 3:
            return

        if mode == 2:
            # Any hit triggers one random color message
            if (bass_hit or snare_hit) and (now - last_mode2) >= COOLDOWN_MODE2:
                last_mode2 = now
                send(str(np.random.choice(MODE2_COLORS)))
            return

        # Mode 1 (default): send beat-type events
        # Apply independent cooldowns
        if bass_hit and (now - last_bass) >= COOLDOWN_BASS:
            last_bass = now
            send('BASS')

        if snare_hit and (now - last_snare) >= COOLDOWN_SNARE:
            last_snare = now
            send('SNARE')

        # if bass_hit and snare_hit:
        #     send("BOTH")

    return audio_callback

# ==========================================================
# KEY LISTENER (non-blocking-ish)
# ==========================================================

def key_listener():
    """
    Controls (type then press Enter):
      1 -> MODE1 (send BASS/SNARE events)
      2 -> MODE2 (random RED1-4/GREEN1-4/BLUE1-4 on any hit)
      3 -> MODE3 (no hit messages)
      q -> quit
    """
    global running, current_mode
    while running:
        line = sys.stdin.readline()
        if not line:
            continue
        cmd = line.strip().lower()
        if cmd == 'q':
            running = False
            print('Exiting...')
            return
        if cmd in {'1','2','3'}:
            with mode_lock:
                current_mode = int(cmd)
            send(f'MODE{cmd}'.upper())
            if cmd == '1':
                print('→ MODE 1: send BASS/SNARE')
            elif cmd == '2':
                print('→ MODE 2: random RED/GREEN/BLUE 1-4 on hits')
            else:
                print('→ MODE 3: ambient only (no hit messages)')

# ==========================================================
# MAIN

# ==========================================================

def main():
    global running

    device_id, dev = pick_input_device()

    # Pick safe channel count
    max_in = int(dev.get("max_input_channels", 1) or 1)
    channels = 2 if max_in >= 2 else 1

    # Use device default sample rate if available (VAC is often 48000)
    sample_rate = int(dev.get("default_samplerate", 48000) or 48000)

    print("\n====================================")
    print("🎧 Beat Sender (UDP) - FIXED")
    print("====================================")
    print(f"Input device : [{device_id}] {dev['name']}")
    print(f"Channels     : {channels}")
    print(f"Sample rate  : {sample_rate}")
    print(f"Block size   : {BLOCK_SIZE}")
    print(f"ESP32 target : {ESP32_IP}:{ESP32_PORT}")
    print("\nType 'q' then Enter to quit.")
    print("====================================\n")

    send('MODE1')
    threading.Thread(target=key_listener, daemon=True).start()

    cb = make_callback(sample_rate, channels)

    try:
        with sd.InputStream(
            device=device_id,
            channels=channels,
            samplerate=sample_rate,
            blocksize=BLOCK_SIZE,
            dtype="float32",
            callback=cb,
        ):
            while running:
                time.sleep(0.1)
    except Exception as e:
        print("\n❌ Audio stream failed:")
        print(e)
        print("\nIf this is a device error, run again and pick an input index from the list.")
        list_inputs()
        raise


if __name__ == "__main__":
    main()
