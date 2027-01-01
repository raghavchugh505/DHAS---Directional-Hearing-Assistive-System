# DHAS — Directional Hearing Assistive System: Complete Project, Hardware & Software Dashboard Reference

> **Purpose of this document:** A complete, single-file technical reference covering the **DHAS Capstone Project** (concept, hardware, schematic, firmware, DSP/ML pipeline, benchmarks, and social impact) and the **DHAS Web Workstation Dashboard** (UI tabs, interactive controls, FastAPI REST/WebSocket APIs, and serial protocol). Upload or paste this file into ChatGPT or any assistant so it understands the entire system end-to-end.

---

## 1. Project Identity & Scope

- **Project Title:** Directional Hearing Assistive System (DHAS) with Spatial Filtering & Haptic Hazard Alerts
- **Institution:** Thapar Institute of Engineering and Technology (TIET), Patiala, Punjab, India — Department of Electrical & Instrumentation Engineering (B.Tech. Biomedical Engineering, 7th Semester, 2026)
- **Team Members:**
  - Raghav Chugh (`702483001`)
  - Daksh Jain (`702303019`)
  - Aditya N Chowdhury (`702303013`)
  - Tanishq Gandharv (`702303002`)
  - Sanya Chauhan (`702303028`)
- **Faculty Supervisors:** Dr. Deepti Mittal (Associate Professor) & Dr. Debasmita Mondal (Assistant Professor)

### Problem Statement & Core Solution
- **The Problem:** Conventional hearing aids amplify all ambient sounds indiscriminately. In multi-talker environments (classrooms, cafeterias, halls — "The Cocktail Party Problem"), listeners struggle with background drone and competing speech while also facing safety risks if horns, sirens, or fire alarms go unnoticed. Commercial directional hearing aids are proprietary and expensive (`₹1.5L–₹3.5L+`).
- **Our Architecture (User-Controlled Hybrid System):**
  1. **Spatial Capture & Selective Listening:** A 4-microphone digital MEMS array mounted across both earcups captures a 360° sound field, isolates speech segments, localizes talker azimuths (`0°–360°`), separates speaker turns via spatial clustering and beamforming, suppresses background noise, and lets the user **solo or mix individual speakers on the dashboard**.
  2. **Parallel Vibrotactile Safety Path:** An independent acoustic hazard detector watches continuously for sirens, smoke/fire alarms, and vehicle horns, driving a coin vibration (ERM) motor on the headset (`67.43 ms` measured end-to-end latency) without waiting for speech/diarization loops or interrupting clean speech.

### Honest System Boundaries (Important Ground Truth)
- **No Target Speaker-Locking:** Speaker-locking (locking onto one moving talker purely by voice biometric identity across overlaps) was **not achieved** and is **not claimed**. Separation works via **360° DOA spatial clustering + turn-interval gating + Delay-and-Sum beamforming with Zelinski coherence masking**, achieving `18.42 dB` isolation on conversational turn-taking and `+1.64 dB` aperture-limited SIR gain on simultaneous overlapping speech.
- **Phase-1 Hybrid Processing:** Audio acquisition, I2S playback, and PWM haptic actuation run natively on the **ESP32-S3**; heavy DSP/ML processing (`VAD`, `GCC-PHAT/SRP-PHAT`, `spectral subtraction`, `MFCC`, `YAMNet ONNX`) runs on the **Python host (FastAPI)** connected over high-speed Native USB-C CDC serial (`2,000,000` baud). Standalone on-device edge inference & wireless Wi-Fi/BLE transport are Phase-2 scope.
- **Cost Reality:** Raw prototype component purchases totaled **`₹4,500`**, while a realistic complete encased consumer-ready build target is **`< ₹10,000`** (still drastically below commercial `₹1.5L–₹3.5L+` devices).

---

## 2. Hardware Architecture, Wiring Schematic & Component Rationale

### Physical & Acoustic Geometry (`MIC_COORDS`)
Four **INMP441** omnidirectional I2S MEMS microphones are mounted bilaterally on two earcups (`168 mm` inter-aural baseline × `52 mm` front–rear spacing):
- **Ch 0 (`+0.084 m, +0.026 m`):** Right Cup Front (`SD_R` / GPIO 16, `L/R → GND` = Left I2S time slot)
- **Ch 1 (`+0.084 m, -0.026 m`):** Right Cup Rear (`SD_R` / GPIO 16, `L/R → 3V3` = Right I2S time slot)
- **Ch 2 (`-0.084 m, +0.026 m`):** Left Cup Front (`SD_L` / GPIO 17, `L/R → GND` = Left I2S time slot)
- **Ch 3 (`-0.084 m, -0.026 m`):** Left Cup Rear (`SD_L` / GPIO 17, `L/R → 3V3` = Right I2S time slot)

### Complete Wiring & GPIO Pin Map (`Schematic v6` + `dhas_headset_firmware.ino`)

| Subsystem | Pins / Wiring | Electrical & Design Notes |
| :--- | :--- | :--- |
| **Main Controller** | **YD-ESP32-S3 (`N8R8 / N16R8`)**, Native USB-C OTG port (`2 Mbps`) | Dual-core Xtensa LX7 @ `240 MHz`, `8 MB` Octal PSRAM, built-in Wi-Fi/BLE, **two independent I2S peripherals (`I2S0` + `I2S1`)**. Native USB-OTG avoids the `115200` baud UART bottleneck (`4 ch × 16 kHz × 16-bit = 128 KB/s`). |
| **Shared I2S Clocks** | `GPIO 14` (`SCK` out) wired to all 4 mics, both MAX98357A amps, and `GPIO 9` (`I2S1 SCK` in)<br>`GPIO 15` (`WS` out) wired to all 4 mics, both MAX98357A amps, and `GPIO 10` (`I2S1 WS` in) | Firmware installs **`I2S1` (Slave RX)** first and **`I2S0` (Master)** second with `PIN_INPUT_ENABLE` GPIO matrix loopback so all 4 microphones stay sample-aligned with zero clock skew. |
| **Mic Data Lines** | Right earcup `U1+U2 SD` → `GPIO 16` (`SD_R`)<br>Left earcup `U3+U4 SD` → `GPIO 17` (`SD_L`) | Each mic has a **`100 nF`** decoupling capacitor (`VDD → GND`) close to the capsule. Each `SD` line has a **`100 kΩ`** pull-down resistor to `GND` to prevent floating CMOS input noise. Mics powered from ESP32 `3V3`. |
| **Audio Output Amps** | `GPIO 18` (`I2S0 DOUT`) → both **MAX98357A** (`U5` Right, `U6` Left) `DIN` | Right amp (`U5`) `SD_MODE` tied via `330 kΩ` (or `470 kΩ`) to `5V_SW` (`≈1.1 V` selects Right channel); Left amp (`U6`) `SD_MODE` tied directly to `5V_SW` (selects Left channel). Each VDD uses `10 µF + 100 nF` filtering. Drives **2× 28 mm 8 Ω speakers** in Bridge-Tied Load (BTL — never tie speaker `OUT-` to `GND`). |
| **Haptic Safety Stage** | `GPIO 7` → **`1 kΩ`** (`R1`) → **`2N2222` NPN BJT (`Q1`)** Base (`E → GND`, `C → M1−`) | Switches **`M1` (3 V coin ERM vibration motor)** on `5V_SW`. **`1N4007` (`D1`)** reverse-biased flyback diode (`cathode/stripe → 5V_SW`) across `M1` absorbs inductive back-EMF spikes; **`100 µF` (`C1`)** bulk capacitor stabilizes `5V_SW` during inrush. |
| **Switched Power (`5V_SW`)** | USB-C `VBUS` (`5 V`) → **SPST Slide Switch (`S1`)** → `5V_SW` | Powers only amps (`U5/U6`) and motor (`M1`) so they can be muted cleanly while ESP32-S3 stays powered over USB. |

### Component Selection Rationale & Prototype BOM (`₹4,500` Component Spend)
- **ESP32-S3 (`16R8`)** over Classic ESP32/C3/C6: Dual hardware I2S DMA + Native USB OTG + `8 MB` PSRAM + `128-bit` SIMD vector instructions + up to `45` GPIOs.
- **INMP441 MEMS** over Analog Electret (`MAX9814`) / `SPH0645`: Direct `24-bit` digital I2S output eliminates external ADCs and analog headband wire interference, provides `L/R` slot multiplexing (2 mics per wire), and delivers `61 dBA` SNR at low cost.
- **MAX98357A** over Analog Amps (`PAM8302 / LM386`): Single-IC I2S DAC + `~92%` efficient `3.2 W` Class-D amplifier with no external potentiometers or analog buzz.
- **ERM Coin Motor + `2N2222`** over `DRV2605L + LRA`: Flat low-profile actuator, requires no I2C haptic driver IC or resonance tuning, driven directly from one GPIO via PWM/digital switch.

---

## 3. ESP32-S3 Firmware & Serial Protocol (`hardware/dhas_headset_firmware/dhas_headset_firmware.ino`)

- **Configuration:** `SAMPLE_RATE = 16000 Hz`, `BUFFER_LEN = 256`, `Serial.begin(2000000)` (`2 Mbps`), boot sequence triggers a `60 ms` tactile pulse and prints `DHAS_HEADSET_ONLINE`.
- **On-Chip Signal Conditioning:**
  - `toInt16(int32_t s, int ch)` shifts `32-bit` I2S words (`s >> 15`) and applies a per-channel `~10 Hz` exponential DC-blocking high-pass filter (`dc_est[ch] += (x - dc_est[ch]) >> 8`) with `int16` clamping.
  - On every recording start (`recordAndStream`), the firmware flushes `32` initial frames (`~260 ms`) so INMP441 power-up transients settle before streaming `REC_START:<bytes>` + raw interleaved 4-channel `int16` packets (`[Ch0, Ch1, Ch2, Ch3]`) + `REC_END`.
- **Bidirectional USB Command Protocol (`hardware/haptic_controller.py` ↔ ESP32-S3):**
  - `PING` → `PONG`
  - `RECORD:<duration_ms>` → switches to Dual I2S Mic RX (`I2S1` before `I2S0`), streams PCM packets, then restores `setupI2SSpeakers()`
  - `PLAY:<num_bytes>` (+ optional cue timestamps) → responds `PLAY_READY`, pulls flow-controlled `REQ:<chunk_size>` blocks (preventing serial buffer overflow for up to `35 s` audio), plays stereo `32-bit` shifted samples to both MAX98357A amps, ends with `PLAY_DONE`
  - `CHIME` → plays 3-note confirmation chime (`C5 523.25 Hz` → `E5 659.25 Hz` → `G5 783.99 Hz`) → `CHIME_DONE`
  - `HAPTIC:<intensity>:<duration_ms>:<pattern>` → runs `EMERGENCY_DOUBLE_PULSE` (`120 ms` ON, `60 ms` OFF, `180 ms` ON) or timed pulse on `GPIO 7` → `HAPTIC_ACK`; Python sends `STOP\n` after `min(max(duration_ms, 150), 1200) ms` via `_schedule_stop` to prevent CDC buffer repeats
  - `MIC_DIAG` → hardware self-test checking `I2S0` alone, `I2S1` alone, and dual sync → `DIAG_END`

---

## 4. Python Backend & DSP/AI Pipeline (`app.py`, `core/`, `hardware/`)

### Repository Module Map
- `app.py` — FastAPI server (`http://127.0.0.1:8000/`), audio ingestion (`soundfile` + `PyAV` universal fallback for `.wav, .mp3, .mp4, .flac, .m4a, .ogg, .aac`, max `25 MB`), full DSP orchestration, selective speaker mixing, serial bridge.
- `core/dsp_engine.py` — `VoiceActivityDetector`, `DirectionOfArrivalEstimator` (`GCC-PHAT` + `SRP-PHAT`), `SpatialBeamformer` (Delay-and-Sum + Zelinski coherence post-filter).
- `core/speaker_engine.py` — `SpeakerDiarizationEngine` (Circular Gaussian-Smoothed Density Peak Clustering).
- `core/speech_denoiser.py` — `SpeechNoiseSeparator` (HPF + notch + spectral subtraction + downward pause expander).
- `core/mfcc_analyzer.py` — `MFCCSpeakerProfiler` (`13` MFCCs + delta + delta2 + heatmap downsampling).
- `hardware/haptic_controller.py` — `DangerAcousticDetector` (2-stage spectral/temporal + YAMNet) & `HapticAlertController` (thread-safe COM port serial manager with `0.5 s` debounce & `2.0 s` auto-reopen).
- `hardware/yamnet_detector.py` — `YAMNetAudioClassifier` (`onnxruntime` inference on `yamnet.onnx` + `yamnet_class_map.csv` 521 AudioSet classes).

### Step-by-Step Processing Pipeline (`process_audio_file`)
1. **Resampling & Pre-Conditioning (`app.py`):**
   - Loads/resamples audio to `16 kHz`. (Single-channel/mono files are replicated into 4 simulated channels at `45°` for UI demonstration; real 4-ch headset recordings use raw spatial channels directly.)
   - Applies a **4th-order `100 Hz` Butterworth High-Pass Filter** (`sosfilt`) per channel + DC mean removal to eliminate 50 Hz mains hum and mic DC offset.
   - Processes sliding frames of **`40 ms` (`640 samples`)** with **`20 ms` hop (`50%` overlap)**.
2. **Parallel Hazard Path (`DangerAcousticDetector` in `haptic_controller.py`):**
   - Tested across **all 4 mic channels** per frame so hazards from any direction trigger immediately.
   - Computes FFT (Hanning-windowed), peak frequency (`>= 150 Hz`), `tonal_ratio` (top-3 bins / total energy), Spectral Flatness, Crest Factor (`peak / RMS`), and energy across speech fundamental (`90–360 Hz`), horn (`350–750 Hz`), siren (`550–2200 Hz`), alarm (`2700–3600 Hz`), and sub-bass (`< 200 Hz`) bands.
   - Tracks a **`6-frame` (`~240 ms`)** history window requiring **sustained tonal energy (`>= 3` frames)** to reject benign transient claps, thumps, or shouts:
     - **Fire / Smoke Alarm:** `2700–3600 Hz`, `dB > -36.0`, `alarm_band > 0.35`, `tonal_ratio > 0.25`, `sub_bass < 0.10`.
     - **Emergency Siren:** `550–4800 Hz`, `dB > -38.0`, `siren_band >= 0.18` or `mid_high >= 0.50`, low vocal fundamental (`voice_fund_band < 0.06`, `sub_bass < 0.25`), `tonal_ratio >= 0.16`.
     - **Vehicle Horn:** `350–750 Hz`, `dB > -24.0`, `horn_band > 0.45`, `tonal_ratio > 0.30`, `voice_fund_band < 0.15`.
   - When triggered, optionally runs **Google YAMNet (`yamnet.onnx`)** (`96 × 64` log-mel spectrogram over `0.975 s` / `15,600 samples`, `125–7500 Hz`) checking 521 AudioSet hazard classes (excluding `"french horn"`). Confirmed hazard segments (`danger_mask`) are excluded from VAD speech masks (`vad_sample_mask[danger_mask] = False`).
3. **Dual-Earcup Voice Activity Detection (`VoiceActivityDetector` + `app.py`):**
   - Evaluates **both** `(Ch0+Ch1)/2` (Right earcup) and `(Ch2+Ch3)/2` (Left earcup) so head shadowing never drops speakers on either side (`is_sp = is_sp_r or is_sp_l`, `prob = max(prob_r, prob_l)`).
   - Rejects electronic sirens (`(siren_band >= 0.18 or mid_high >= 0.50) and voice_fund < 0.06 and sub_bass < 0.25`), gates `energy_thresh = 0.0002` / `-36 dB`, tracks adaptive `noise_floor`, and combines SNR sigmoid with Spectral Flatness `(1 - flatness * 0.6)`.
   - Applies **`150 ms` binary dilation hangover** so trailing syllables and unvoiced consonants are preserved cleanly.
4. **360° DOA Estimation (`DirectionOfArrivalEstimator`):**
   - Runs on confirmed speech frames (`is_sp and not is_danger`) across all $\binom{4}{2} = 6$ microphone pairs after per-channel RMS normalization.
   - Computes regularized **GCC-PHAT** ($R_{12}^{\text{PHAT}} = \frac{X_1 X_2^*}{|X_1 X_2^*| + 0.05 \max}$) with **parabolic sub-sample peak interpolation**.
   - Performs a **`2.5°`-resolution `SRP-PHAT` grid search (`0°–360°`)** using far-field plane-wave delays ($c = 343\text{ m/s}$, $0^\circ=\text{Front } +Y$, $90^\circ=\text{Right } +X$, $180^\circ=\text{Rear } -Y$, $270^\circ=\text{Left } -X$). Keeps frames with `confidence >= 1.12`.
5. **Spatial Speaker Diarization (`SpeakerDiarizationEngine`):**
   - Bins speech azimuths into **72 circular `5°` bins** weighted by DOA confidence, smoothed with a circular 1D Gaussian (`sigma = 2.0` bins = `10°`, `mode='wrap'`).
   - Performs peak detection + greedy non-maximum suppression (`>= 35°` minimum separation, density `>= max(2.0, 0.16 * max_peak)`), eliminating DBSCAN single-linkage chaining that previously collapsed multi-speaker live captures into one cluster.
   - Assigns each frame to the nearest peak (within `50°`), extracts turn intervals (`gap > 220 ms`, requiring `>= 200 ms` total active speech and `>= 8` frames), merges near-duplicates `< 28°`, and orders clusters by polar azimuth (`Speaker 1, Speaker 2, ...`).
6. **Beamforming, Noise Reduction & Per-Speaker Isolation:**
   - **Clean Mix (`clean_separated_speech.wav`):** Uses `SpeechNoiseSeparator` (`80 Hz` 2nd-order HPF → `Q=25` IIR notch filters on detected siren frequencies in `450–2200 Hz` → `noisereduce` spectral subtraction with `prop_decrease=0.58`, `n_fft=512`, `hop=128`, non-speech VAD noise reference → smooth `40 ms` Hanning downward expansion to `0.12` floor = `-18.4 dB` pause attenuation) + linear AGC (`target_rms=0.18`). Also writes `separated_noise_only.wav` and `original_mono.wav`.
   - **Per-Speaker Tracks (`isolated_speaker_<ID>.wav`):** Runs **STFT Delay-and-Sum `SpatialBeamformer`** (`n_fft=1024`, `hop=256`, Hann window) enhanced with a **Zelinski coherence spatial post-filter** ($\text{mask} = 0.08 + 0.92 \cdot C^{1.5}$ where $C = |S_{\text{sum}}|^2 / \overline{|S_{\text{aligned}}|^2}$), passes through `SpeechNoiseSeparator`, applies a `25 ms` smooth raised-cosine turn-interval mask (`±30 ms` padding), and saves WAV + MFCC profile.
   - **Diagnostic Ear/Mic WAVs:** Writes `left_cup_mics.wav`, `right_cup_mics.wav`, and `mic_0.wav`..`mic_3.wav` with RMS energy percentages for the 4-Mic Tap Test.

### FastAPI Endpoints & WebSocket Reference (`app.py`)

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Serves `static/index.html` dashboard |
| `/ws/live` | `WebSocket` | Real-time push channel for `HAPTIC_TRIGGER` alert events & keepalive (`PONG`) |
| `/api/load_sample` | `GET` | Runs full pipeline on `simulated_4speaker_scene.wav` (or `simulated_cocktail_party_4ch.wav`) |
| `/api/upload_audio` | `POST` | Multipart upload (`.wav/.mp3/.mp4/.flac/.m4a/.ogg/.aac`, ≤ `25 MB`), runs full pipeline |
| `/api/mix_speakers` | `POST` | Mixes per-speaker isolated WAVs with custom `0.0–1.0` volume sliders into `selective_speaker_mix.wav` |
| `/api/headset/record?duration=30.0` | `POST` | Triggers `RECORD:<ms>` over serial, saves `live_headset_capture.wav`, runs full pipeline |
| `/api/headset/play` | `POST` | Streams `clean_separated_speech.wav` / `selective_speaker_mix.wav` to ESP32 MAX98357A speakers with hazard cue timestamps |
| `/api/headset/chime` | `POST` | Triggers hardware 3-note headset speaker chime (`CHIME`) |
| `/api/haptic/manual_test` | `POST` | Manual ESP32 haptic pulse test (`HAPTIC:255:500:RAPID_VIBE`) |
| `/api/haptic/cue_vibe` | `POST` | Triggered automatically during browser audio playback when reaching a logged hazard timestamp |
| `/api/audio/original`, `/clean_speech`, `/noise_only`, `/left_mics`, `/right_mics`, `/mic/{0..3}`, `/download/{filename}` | `GET` | Streams processed WAV files (`200 OK` / `FileResponse`) to browser `<audio>` elements |

---

## 5. Software Web Dashboard (`static/index.html` + `static/app.js`)

The dashboard is branded **`DHAS // Directional Hearing Assistive System`** (*Multi-Stage Acoustic Pipeline*) with a dark slate engineering theme (`Space Grotesk` + `JetBrains Mono` + `Chart.js` + HTML5 Canvas + WebSockets).

### Top Header & Live Status
- Displays live connection indicator (`ws://.../ws/live` → **"Live WebSocket Connected"** green dot).

### Tab 1: **Overview & Selective Listening** (`3-Column Workstation`)
1. **Left Card — `1. Audio Ingestion` (`Dual Flow`):**
   - **Live Capture Controls:** Duration selector (`3.5s`, `5.0s`, `10.0s`, `15.0s`, `30.0s`) + **Record Live from Headset** button (shows live countdown & switches to processing state), **Load 4-Speaker Simulated Scene**, and **Upload Audio / Video** file picker.
   - **Clean Speech (`Filtered Output`) Player:** Built-in HTML5 scrubber + **Play Clean Speech on Laptop** button.
   - **Raw Mic Input & Earcup Inspector:**
     - **Raw Audio Player** + **Earcup Mic Distinction** live L/R energy balance percentage (`L: --% | R: --%`) + separate **Left Cup (Ch 2,3)** and **Right Cup (Ch 0,1)** playback buttons.
     - **4-Mic Channel Tap Test:** Lists `Mic 0..3` with real-time RMS energy share (`%`), highlights the loudest mic, and provides individual `▶ Play` buttons per mic for instant hardware verification.
     - **Stream Audio to Headset Speaker** button (`/api/headset/play`).
   - **Extracted Environmental Noise Only** player + **Acoustic Session Metadata** (`Duration`, `Sample Rate`, `Speech Frames`, `Microphone Channels`).
2. **Center Card — `2. Spatial Radar & Beamformer`:**
   - Interactive **`320 × 320` 360° Polar Radar Canvas** (`0 deg FRONT`, `90 deg RIGHT`, `180 deg REAR`, `270 deg LEFT`) rendering detected speakers at their estimated azimuths, drawing directional `±25°` blue beamforming cones weighted by each speaker's active mix volume (`0–100%`).
   - **Target Isolated Audio** `<audio>` player streaming `selective_speaker_mix.wav` dynamically from `/api/mix_speakers`.
   - **Detected Distinct Speakers List:** Each detected speaker card displays azimuth (`deg`) + **Solo Only** button (`100%` target, `0%` others), **+ Add to Mix / ✓ Active** toggle, and smooth **`0–100%` volume slider** with instant radar + audio mix regeneration.
3. **Right Card — `3. Safety Haptics` (`Headset Alert`):**
   - Live animated **Haptic Status Banner** (flashes red + triggers `navigator.vibrate([200, 100, 200])` + shaking `vibeIcon` when a `HAPTIC_TRIGGER` WebSocket event arrives).
   - **Test Headset Vibration Pulse** and **Test Headset Speaker Chime** buttons.
   - **Acoustic Hazard Log & Timestamps:** Lists every detected horn/siren/alarm with clock timestamp (`mm:ss.xx`), level (`dBFS`), peak frequency (`Hz`), and clickable **▶ Play at timestamp** jump buttons. **Playback-Synced Haptics (`attachHazardSyncToPlayer`)** watches every HTML5 `<audio>` player's `timeupdate` event and fires `/api/haptic/cue_vibe` (`±0.35 s` window) to vibrate the physical coin motor in sync with audio playback!

### Tab 2: **Method 1: Voice Activity Detection (VAD)**
- Displays the mathematical formulations (`E(m)`, Spectral Flatness / Wiener Entropy `SF`, `P(Speech) = σ(SNR) · (1 - SF)`).
- Renders a dual-axis `Chart.js` line plot (**Green:** `P(Speech)`, **Red stepped overlay:** detected Siren/Alarm hazard windows, **Amber dashed:** Short-Time Energy `dBFS`).

### Tab 3: **Method 2: Direction of Arrival (DoA)**
- Displays `R_PHAT(f)`, theoretical pair TDOA $\tau_{ij}(\theta) = (\vec{d}_{ij} \cdot \vec{u}(\theta))/c$, and `P_SRP(θ)` equations.
- Renders a `Chart.js` time-vs-azimuth scatter plot (`0°–360°` at `45°` ticks) showing speaker turn trajectories over time.

### Tab 4: **Method 3: MFCC & Speaker Biometrics**
- Displays Mel scale conversion ($\text{Mel}(f) = 2595 \log_{10}(1 + f/700)$) and DCT equations, plus a **Speaker Selector dropdown** (`Clean Separated Speech` or any detected `Speaker i`).
- Renders a **13-band color-coded MFCC Acoustic Cepstrogram heatmap** (`50` time steps × `13` cepstral rows) alongside a `Chart.js` bar chart of the speaker's mean timbral feature vector (`c1..c13`).

### Tab 5: **Haptic Danger Alert System**
- Documents the Crest Factor / energy / spectral danger rules, serial command (`HAPTIC:...`), and hardware signal chain diagram, plus a quick **Test Emergency Headset Vibration** trigger.

---

## 6. Measured Benchmarks, Standards & Roadmap

| Evaluation Area | Measured Benchmark Result | Notes / Takeaway |
| :--- | :--- | :--- |
| **360° DOA Accuracy** (`24` angles, `0°–345°`) | Quiet free-field (`30 dB` SNR, `T60=0 ms`): **`2.92°` MAE** (`100%` within `±10°`)<br>Typical room (`15 dB` SNR, `T60≈200 ms`): **`4.58°` MAE** (`100%` within `±20°`)<br>Echo-prone (`8 dB`, `T60≈400 ms`): **`8.44°` MAE**<br>Harsh hall (`3 dB`, `T60≈600 ms`): **`14.11°` MAE** | Sub-sample GCC-PHAT + SRP-PHAT handles realistic rooms reliably; multipath reverberation (`T60 ≥ 600 ms`) is the main physical boundary. |
| **Voice Separation** | Turn-taking mode (clustered turns + smooth gating): **`18.42 dB` isolation (`> 88%` cross-talk rejection)**<br>Simultaneous overlap (4-mic Delay-and-Sum @ `90°`): **`+1.64 dB` SIR gain** (`-0.21 dB` at `180°` rear) | Excels on natural conversational turn-taking; 4-mic head-aperture physically limits purely linear simultaneous source separation (upgraded with Zelinski post-filter in code). |
| **Noise Reduction** (`Medium` preset: `0.58` sub + `0.12` floor) | At `-5.0 dB` input SNR: **`+0.98 dB` output (`+5.98 dB` SNR gain)**, **`15.33 dB` pause attenuation**<br>At `0.0 dB` input SNR: **`+2.36 dB` output**, **`13.09 dB` pause attenuation** | Removes stationary fan/AC drone cleanly while keeping vocal formants intact (`2.03–6.50 dB` gentle gating in clean `+10/+15 dB` rooms). |
| **Safety Haptic Path** | **Total Latency:** **`67.43 ms`** (`40.00 ms` frame buffer + `2.35 ms` DSP features + `0.08 ms` `2 Mbps` serial + `25.00 ms` ERM spin-up) vs **`< 100 ms` ISO 7731 limit**<br>**Classification (`n=10` rule baseline):** `80.0%` accuracy, **`100.0%` precision (`0` false triggers)**, `60.0%` recall | Stage-2 `yamnet.onnx` confirmation and neural upgrades boost hazard recall beyond heuristic thresholds. |
| **Compliance & Impact** | **ANSI/ASA S3.22** (electroacoustic tolerances), **ISO 7731:2003** (`< 100 ms` danger signals), **IEEE 2413** (sensor-processor IoT); aligned with **UN SDGs 3, 4, and 10** (`1.5B` global hearing loss / `430M` disabling — WHO). | Open-source hardware/software architecture designed for `< ₹10,000` encased build target. |

### Future Scope (Phase 2)
1. Deploy full on-device DSP/TinyML (TFLite Micro / `ESP-DL` INT8 quantized siren/horn CNN + `ESP-DSP` FFT) directly on ESP32-S3 Xtensa LX7 SIMD cores without host PC tethering.
2. Replace wired USB-C streaming with low-latency wireless audio/control (`Wi-Fi UDP/WebSocket` + `BLE 5.0` mobile companion app).
3. Upgrade overlapping-speech separation using deep neural mask estimators or custom ASIC miniaturization and clinical audiogram gain tuning.
