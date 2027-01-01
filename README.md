# DHAS — Directional Hearing Assistive System with Haptic Hazard Alerts

An open-architecture, wearable 4-microphone spatial hearing assistive system powered by an **ESP32-S3** controller, real-time **Python/FastAPI DSP & ONNX hazard detection**, an **interactive 360° web workstation**, and **sub-70 ms vibrotactile safety alerts**.

Built as a B.Tech. Biomedical Engineering Capstone Project at **Thapar Institute of Engineering & Technology (TIET), Patiala** (`Department of Electrical & Instrumentation Engineering`).

![DHAS Web Dashboard](docs/images/dashboard_overview.png)

---

## Key Capabilities

- **Synchronized 4-Channel MEMS Acquisition (`16 kHz`):** Four **INMP441** digital I2S MEMS microphones arranged across both earcups (`168 mm` ear-to-ear × `52 mm` front–rear) captured sample-aligned via Dual I2S DMA (`I2S1` Slave RX started before `I2S0` Master RX/TX) over Native USB-C CDC (`2 Mbps`).
- **360° Localization & Multi-Speaker Turn Separation:** Dual-earcup Harmonic VAD + regularized `GCC-PHAT` / `SRP-PHAT` (`2.5°` grid search with parabolic sub-sample interpolation) + circular Gaussian-smoothed peak diarization + Delay-and-Sum spatial beamforming with Zelinski coherence masking.
- **Transparent Noise Reduction & MFCC Profiling:** `100 Hz` 4th-order Butterworth HPF + spectral subtraction (`0.58`) + `Q=25` siren notch filtering + `18.4 dB` downward pause expansion, preserving speech naturalness alongside `13`-band MFCC timbre plots.
- **Parallel Vibrotactile Safety Fast-Path (`67.43 ms`):** A dedicated 2-stage hazard detector (spectral/temporal crest & tonal classifier + **Google YAMNet ONNX** 521-class confirmation) triggers an **ERM coin vibration motor** via `GPIO 7` (`2N2222` NPN low-side driver + `1N4007` flyback diode) whenever car horns, sirens, or fire/smoke alarms occur—without interrupting speech playback.
- **Interactive 5-Tab Web Workstation:** Live `360°` polar radar, speaker Solo/Mix volume sliders, **4-Mic Tap Test & L/R Earcup Inspector**, VAD probability timeline, DOA trajectory scatter plot, MFCC cepstrogram heatmap, and playback-synchronized haptic hazard cues.

---

## Hardware Architecture & Wiring

| Component | Qty | Interface / GPIOs | Role |
| :--- | :---: | :--- | :--- |
| **ESP32-S3 (`16R8`)** | 1 | Native USB-C OTG (`2 Mbps`) | Dual-core LX7 MCU, Dual I2S DMA acquisition, speaker TX & haptic PWM |
| **INMP441 MEMS Mics** | 4 | `SCK`: GPIO 14, `WS`: GPIO 15<br>`SD_R`: GPIO 16, `SD_L`: GPIO 17 | `24-bit` digital I2S spatial array (`L/R` slot multiplexed, `100 nF` decoupling, `100 kΩ` pull-downs) |
| **MAX98357A Class-D Amps** | 2 | `DOUT`: GPIO 18 (+ shared `SCK/WS`) | Stereo I2S DAC + `3.2 W` BTL amplification (`SD_MODE` selects L/R ear) driving `28 mm 8 Ω` speakers |
| **3 V Coin ERM Motor Driver** | 1 | `GPIO 7` (5 kHz PWM) → `1 kΩ` → `2N2222` | Low-side tactile alert switch with `1N4007` flyback diode & `100 µF` bulk cap on switched `5V_SW` |

<p align="center">
  <img src="docs/images/hardware_prototype.jpg" alt="DHAS Assembled Hardware Prototype" width="48%" />
  <img src="docs/images/architecture_pipeline.png" alt="Hardware & DSP Pipeline" width="48%" />
</p>

Interactive SVG circuit diagram: open [`docs/dhas_circuit_schematic.html`](docs/dhas_circuit_schematic.html) in any browser.

---

## Repository Structure

```text
├── app.py                              # FastAPI server, audio pipeline & REST/WebSocket endpoints
├── core/
│   ├── dsp_engine.py                   # Harmonic VAD, GCC-PHAT / SRP-PHAT DOA, Delay-and-Sum + Zelinski
│   ├── speaker_engine.py               # Circular Gaussian density-peak speaker diarization
│   ├── speech_denoiser.py              # HPF + notch filter + noisereduce + pause expander
│   ├── mfcc_analyzer.py                # 13-band MFCC, delta & timbre profiling
│   └── generate_*.py                   # 4-channel synthetic test scene generators
├── hardware/
│   ├── dhas_headset_firmware/          # Production ESP32-S3 Arduino sketch (Dual I2S + 2Mbps USB CDC)
│   ├── haptic_controller.py            # 2-stage hazard detector & serial controller
│   ├── yamnet_detector.py              # ONNX Runtime classifier (yamnet.onnx + 521 AudioSet labels)
│   └── dhas_*_test/                    # Bring-up sketches for mics, speakers, I2S & board diagnostics
├── static/                             # 5-tab Web Dashboard UI (index.html, app.js, chart.js, shots/)
├── data/sample_audio/                  # Ready-to-run 4-channel & simulated test audio clips
├── docs/                               # Full technical guide, wiring schematic & poster visuals
├── requirements.txt
└── Dockerfile
```

---

## Quick Start

### 1. Run the Software Dashboard (No Hardware Required for Sample/Upload Testing)

```bash
git clone https://github.com/raghavchugh505/DHAS---Directional-Hearing-Assistive-System.git
cd DHAS---Directional-Hearing-Assistive-System

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser and click **"Load 4-Speaker Simulated Scene (With Noise)"** or upload any `.wav / .mp3 / .mp4 / .flac` file.

### 2. Flash the ESP32-S3 Hardware (Optional Live Mode)
1. Open `hardware/dhas_headset_firmware/dhas_headset_firmware.ino` in **Arduino IDE** with the **ESP32-S3** board package installed.
2. Connect the board via its **Native USB-C** port (`COM/CDC`, not UART-only port) and upload.
3. Close Arduino Serial Monitor so Python (`app.py`) can auto-detect the COM port at `2,000,000` baud, then use **"Record Live from Headset"** on the dashboard.

---

## Verified Measured Results

| Metric | Measured Performance |
| :--- | :--- |
| **360° DOA Localization Accuracy** | **`2.92°` MAE** (`100%` within `±10°`) in free-field; **`4.58°` MAE** (`100%` within `±20°`) in typical room |
| **Turn-Taking Voice Isolation** | **`18.42 dB`** cross-talk isolation (`> 88%` rejection); **`+1.64 dB` SIR** for simultaneous overlap (`90°` offset) |
| **Noise Reduction (`-5 dB` Heavy Noise)** | **`+5.98 dB` SNR gain** (`15.33 dB` pause attenuation) preserving vocal formants |
| **Haptic Safety Alert Latency** | **`67.43 ms`** end-to-end (`< 100 ms` ISO 7731 threshold) with **`100%` precision (`0` false triggers)** on hazard test set |
| **Prototype Component BOM** | **`₹4,500`** raw hardware components (`< ₹10,000` target encased build vs. `₹1.5L–₹3.5L+` commercial aids) |

---

## Team & Supervisors

**Students (B.Tech. BME, 7th Semester — TIET Patiala):**
- Raghav Chugh (`702483001`) · Daksh Jain (`702303019`) · Aditya N Chowdhury (`702303013`) · Tanishq Gandharv (`702303002`) · Sanya Chauhan (`702303028`)

**Faculty Supervisors:**
- Dr. Deepti Mittal (Associate Professor, DEIE) · Dr. Debasmita Mondal (Assistant Professor, DEIE)
