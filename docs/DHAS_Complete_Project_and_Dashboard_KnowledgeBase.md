# DHAS — Directional Hearing Assistive System: Complete Project, Hardware & Software Dashboard Reference

A technical companion to the [quick start](../README.md) and [guided walkthrough](WALKTHROUGH.md). Run the demo locally with one user. Both the in-memory session and the generated files are shared.

---

## 1. Project Identity & Scope

- **Project Title:** Directional Hearing Assistive System (DHAS) with Spatial Filtering & Haptic Hazard Alerts
- **Institution:** Thapar Institute of Engineering and Technology (TIET), Patiala, Punjab, India — Department of Electrical & Instrumentation Engineering (B.Tech. Biomedical Engineering, 7th Semester, 2026)
- **Team Members:**
  - Raghav Chugh
  - Daksh Jain
  - Aditya N Chowdhury
  - Tanishq Gandharv
  - Sanya Chauhan
- **Faculty Supervisors:** Dr. Deepti Mittal (Associate Professor) & Dr. Debasmita Mondal (Assistant Professor)

### Problem Statement & Core Solution
People can struggle to follow a particular conversation in a noisy room. This prototype lets a listener compare spatially filtered tracks after a recording and explore tactile playback cues.
- **Our Architecture (User-Controlled Hybrid System):**
  1. **Spatial Capture & Selective Listening:** A 4-microphone digital MEMS array mounted across both earcups captures a 360° sound field, isolates speech segments, localizes talker azimuths (`0°–360°`), separates speaker turns via spatial clustering and beamforming, suppresses background noise, and lets the user **solo or mix individual speakers on the dashboard**.
  2. **Playback cues.** The host logs candidate sounds during file analysis. Browser playback can request a pulse when it reaches a logged time. The demo cannot monitor hazards continuously.

### Honest System Boundaries (Important Ground Truth)
- **Direction groups.** Labels follow the angle and timing of speech. A moving talker can appear in several groups and two simultaneous speakers may merge. MFCC plots do not establish identity.
- **Host processing.** The ESP32-S3 handles recording, speaker output and digital pulses. USB links it to Python. The host completes recording before starting analysis. Set `DHAS_PORT` explicitly to enable hardware. The default is software only.
- **Cost.** The team reported ₹4,500 in prototype components. An encased build under ₹10,000 was a design goal.

---

## 2. Hardware Architecture, Wiring Schematic & Component Rationale
> **Review before powering hardware.** The schematic labels M1 as 3 V but connects it to the 5 V switched supply. The sketch includes a boot pulse and uses digital on/off switching with no PWM duty limit. Leave the motor disconnected until its rating and actual supply circuit have been verified.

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
| **Shared I2S Clocks** | `GPIO 14` (`SCK` out) wired to all 4 mics, both MAX98357A amps, and `GPIO 9` (`I2S1 SCK` in)<br>`GPIO 15` (`WS` out) wired to all 4 mics, both MAX98357A amps, and `GPIO 10` (`I2S1 WS` in) | Firmware installs **`I2S1` (Slave RX)** first and **`I2S0` (Master)** second with `PIN_INPUT_ENABLE` GPIO matrix loopback so all 4 microphones stay sample-aligned with shared clock signals. |
| **Mic Data Lines** | Right earcup `U1+U2 SD` → `GPIO 16` (`SD_R`)<br>Left earcup `U3+U4 SD` → `GPIO 17` (`SD_L`) | Each mic has a **`100 nF`** decoupling capacitor (`VDD → GND`) close to the capsule. Each `SD` line has a **`100 kΩ`** pull-down resistor to `GND` to prevent floating CMOS input noise. Mics powered from ESP32 `3V3`. |
| **Audio Output Amps** | `GPIO 18` (`I2S0 DOUT`) → both **MAX98357A** (`U5` Right, `U6` Left) `DIN` | Right amp (`U5`) `SD_MODE` tied via `330 kΩ` (or `470 kΩ`) to `5V_SW` (`≈1.1 V` selects Right channel); Left amp (`U6`) `SD_MODE` tied directly to `5V_SW` (selects Left channel). Each VDD uses `10 µF + 100 nF` filtering. Drives **2× 28 mm 8 Ω speakers** in Bridge-Tied Load (BTL — never tie speaker `OUT-` to `GND`). |
| **Haptic Safety Stage** | `GPIO 7` → **`1 kΩ`** (`R1`) → **`2N2222` NPN BJT (`Q1`)** Base (`E → GND`, `C → M1−`) | Switches **`M1` (3 V coin ERM vibration motor)** on `5V_SW`. **`1N4007` (`D1`)** reverse-biased flyback diode (`cathode/stripe → 5V_SW`) across `M1` absorbs inductive back-EMF spikes; **`100 µF` (`C1`)** bulk capacitor stabilizes `5V_SW` during inrush. |
| **Switched Power (`5V_SW`)** | USB-C `VBUS` (`5 V`) → **SPST Slide Switch (`S1`)** → `5V_SW` | Powers only amps (`U5/U6`) and motor (`M1`) so they can be muted cleanly while ESP32-S3 stays powered over USB. |

### Component Selection Rationale & Prototype BOM (`₹4,500` Component Spend)
- **ESP32-S3 (`16R8`)** over Classic ESP32/C3/C6: Dual hardware I2S DMA + Native USB OTG + `8 MB` PSRAM + `128-bit` SIMD vector instructions + up to `45` GPIOs.
- **INMP441 MEMS** over Analog Electret (`MAX9814`) / `SPH0645`: Direct `24-bit` digital I2S output eliminates external ADCs and analog headband wire interference, provides `L/R` slot multiplexing (2 mics per wire), and delivers `61 dBA` SNR at low cost.
- **MAX98357A** over Analog Amps (`PAM8302 / LM386`): Single-IC I2S DAC + `~92%` efficient `3.2 W` Class-D amplifier with no external potentiometers or analog buzz.
- The prototype uses an ERM coin motor with a transistor switch on GPIO 7. The firmware ignores the command intensity field.

---

## 3. ESP32-S3 Firmware & Serial Protocol (`hardware/dhas_headset_firmware/dhas_headset_firmware.ino`)

- **Configuration:** `SAMPLE_RATE = 16000 Hz`, `BUFFER_LEN = 256`, `Serial.begin(2000000)` (`2 Mbps`), boot sequence triggers a `60 ms` tactile pulse and prints `DHAS_HEADSET_ONLINE`.
- **On-Chip Signal Conditioning:**
  - `toInt16(int32_t s, int ch)` shifts `32-bit` I2S words (`s >> 15`) and applies a per-channel `~10 Hz` exponential DC-blocking high-pass filter (`dc_est[ch] += (x - dc_est[ch]) >> 8`) with `int16` clamping.
  - On every recording start (`recordAndStream`), the firmware flushes `32` initial frames (`~260 ms`) so INMP441 power-up transients settle before streaming `REC_START:<bytes>` + raw interleaved 4-channel `int16` packets (`[Ch0, Ch1, Ch2, Ch3]`) + `REC_END`.
- **Bidirectional USB Command Protocol (`hardware/haptic_controller.py` ↔ ESP32-S3):**
  - `PING` → `PONG`
  - `RECORD:<duration_ms>` → switches to Dual I2S Mic RX (`I2S1` before `I2S0`), streams PCM packets, then restores `setupI2SSpeakers()`
  - `PLAY:<num_bytes>` → `PLAY_READY`, flow-controlled `REQ:<chunk_size>` blocks, then `PLAY_DONE`. Python duplicates mono samples into two channels and limits playback to 35 s. The included sketch reads only the byte count and does not schedule vibration from timestamps.
  - `CHIME` plays a three-tone speaker test and replies with `CHIME_DONE`.
  - `HAPTIC:<intensity>:<duration_ms>:<pattern>` → runs `EMERGENCY_DOUBLE_PULSE` (`120 ms` ON, `60 ms` OFF, `180 ms` ON) or timed pulse on `GPIO 7` → `HAPTIC_ACK`; Python sends `STOP\n` after `min(max(duration_ms, 150), 1200) ms` via `_schedule_stop` to prevent CDC buffer repeats
  - `MIC_DIAG` → hardware self-test checking `I2S0` alone, `I2S1` alone, and dual sync → `DIAG_END`

---

## 4. Python Backend & DSP/AI Pipeline (`app.py`, `core/`, `hardware/`)

### Repository Module Map
- `app.py` — FastAPI server (`http://127.0.0.1:8000/`), audio ingestion (`soundfile` + `PyAV` universal fallback for `.wav, .mp3, .mp4, .flac, .m4a, .ogg, .aac`, max `25 MB`), full DSP orchestration, selective speaker mixing, serial bridge.
- `core/dsp_engine.py` — `VoiceActivityDetector`, `DirectionOfArrivalEstimator` (`GCC-PHAT` + `weighted delay scoring`), `SpatialBeamformer` (Delay-and-Sum + Zelinski coherence post-filter).
- `core/speaker_engine.py` — `SpeakerDiarizationEngine` (Circular Gaussian-Smoothed Density Peak Clustering).
- `core/speech_denoiser.py` — `SpeechNoiseSeparator` (HPF + notch + stationary spectral gating + downward pause expander).
- `core/mfcc_analyzer.py` — `MFCCSpeakerProfiler` (`13` MFCCs + delta + delta2 + heatmap downsampling).
- `hardware/haptic_controller.py` — per-channel spectral and temporal rules, serial communication and pulse requests. The Python host logs at most one candidate every 1.5 seconds.
- `hardware/yamnet_detector.py` — `YAMNetAudioClassifier` (`onnxruntime` inference on `yamnet.onnx` + `yamnet_class_map.csv` 521 AudioSet classes).

### Step-by-Step Processing Pipeline (`process_audio_file`)
1. **Resampling & Pre-Conditioning (`app.py`):**
   - Decodes and resamples to 16 kHz. Mono and stereo inputs become a mono signal with synthetic delays for a 45° source. Four-channel recordings preserve their channel order. Other channel counts and inputs shorter than 250 ms are rejected.
   - Applies a **4th-order `100 Hz` Butterworth High-Pass Filter** (`sosfilt`) per channel + DC mean removal to eliminate 50 Hz mains hum and mic DC offset.
   - Processes sliding frames of **`40 ms` (`640 samples`)** with **`20 ms` hop (`50%` overlap)**.
2. **Recorded event analysis** (`DangerAcousticDetector` in `haptic_controller.py`)
   - Analyze every microphone once per hop. If several channels flag an event, the event log uses the loudest flagged channel.
   - Computes FFT (Hanning-windowed), peak frequency (`>= 150 Hz`), `tonal_ratio` (top-3 bins / total energy), Spectral Flatness, Crest Factor (`peak / RMS`), and energy across speech fundamental (`90–360 Hz`), horn (`350–750 Hz`), siren (`550–2200 Hz`), alarm (`2700–3600 Hz`), and sub-bass (`< 200 Hz`) bands.
   - Each microphone has its own six-window history. With 40 ms frames and 20 ms hops it spans 140 ms. At least three frames must pass the level and tonal tests. The event timestamp is the start of the qualifying window.
     - **Fire / Smoke Alarm:** `2700–3600 Hz`, `dB > -36.0`, `alarm_band > 0.35`, `tonal_ratio > 0.25`, `sub_bass < 0.10`.
     - **Emergency Siren:** `550–4800 Hz`, `dB > -38.0`, `siren_band >= 0.18` or `mid_high >= 0.50`, low vocal fundamental (`voice_fund_band < 0.06`, `sub_bass < 0.25`), `tonal_ratio >= 0.16`.
     - **Vehicle Horn:** `350–750 Hz`, `dB > -24.0`, `horn_band > 0.45`, `tonal_ratio > 0.30`, `voice_fund_band < 0.15`.
   - After a rule match, optional YAMNet inference uses up to 15,600 samples around each logged event. Short clips are padded. The API stores the prediction under `danger_events[].yamnet` or returns `null` if unavailable. The neural output does not change the event decision. Candidate windows are excluded from the speech mask.
3. **Dual-Earcup Voice Activity Detection (`VoiceActivityDetector` + `app.py`):**
   - Evaluates **both** `(Ch0+Ch1)/2` (Right earcup) and `(Ch2+Ch3)/2` (Left earcup) to reduce the effect of head shadowing (`is_sp = is_sp_r or is_sp_l`, `prob = max(prob_r, prob_l)`).
   - Rejects electronic sirens (`(siren_band >= 0.18 or mid_high >= 0.50) and voice_fund < 0.06 and sub_bass < 0.25`), gates `energy_thresh = 0.0002` / `-36 dB`, tracks adaptive `noise_floor`, and combines SNR sigmoid with Spectral Flatness `(1 - flatness * 0.6)`.
   - Applies **`150 ms` binary dilation hangover** so trailing syllables and unvoiced consonants are preserved cleanly.
4. **360° DOA Estimation (`DirectionOfArrivalEstimator`):**
   - Runs on confirmed speech frames (`is_sp and not is_danger`) across all $\binom{4}{2} = 6$ microphone pairs after per-channel RMS normalization.
   - Computes regularized **GCC-PHAT** ($R_{12}^{\text{PHAT}} = \frac{X_1 X_2^*}{|X_1 X_2^*| + 0.05 \max}$) with **parabolic sub-sample peak interpolation**.
   - A 2.5° grid search scores agreement between measured and predicted pair delays, using a Gaussian weight on timing error. Predicted arrival time for microphone i is −positionᵢ · direction / 343. Coordinates use 0° front, 90° right, 180° rear and 270° left. Speech frames need a peak-to-mean score of at least 1.12 to enter clustering.
5. **Spatial Speaker Diarization (`SpeakerDiarizationEngine`):**
   - Bins speech azimuths into **72 circular `5°` bins** weighted by DOA confidence, smoothed with a circular 1D Gaussian (`sigma = 2.0` bins = `10°`, `mode='wrap'`).
   - Performs peak detection + greedy non-maximum suppression (`>= 35°` minimum separation, density `>= max(2.0, 0.16 * max_peak)`), eliminating DBSCAN single-linkage chaining that previously collapsed multi-speaker live captures into one cluster.
   - Assigns each frame to the nearest peak (within `50°`), extracts turn intervals (`gap > 220 ms`, requiring `>= 200 ms` total active speech and `>= 8` frames), merges near-duplicates `< 28°`, and orders clusters by polar azimuth (`Speaker 1, Speaker 2, ...`).
6. **Beamforming, Noise Reduction & Per-Speaker Isolation:**
   - **Clean Mix (`clean_separated_speech.wav`):** Uses `SpeechNoiseSeparator` (`80 Hz` 2nd-order HPF → `Q=25` IIR notch filters on detected siren frequencies in `450–2200 Hz` → `noisereduce` stationary spectral gating with `prop_decrease=0.58`, `n_fft=512`, `hop=128`, non-speech VAD noise reference → smooth `40 ms` Hanning downward expansion to `0.12` floor = `-18.4 dB` pause attenuation) + linear AGC (`target_rms=0.18`). Also writes `separated_noise_only.wav` and `original_mono.wav`.
   - **Per-Speaker Tracks (`isolated_speaker_<ID>.wav`):** Runs **STFT Delay-and-Sum `SpatialBeamformer`** (`n_fft=1024`, `hop=256`, Hann window) enhanced with a **Zelinski coherence spatial post-filter** ($\text{mask} = 0.08 + 0.92 \cdot C^{1.5}$ where $C = |S_{\text{sum}}|^2 / \overline{|S_{\text{aligned}}|^2}$), passes through `SpeechNoiseSeparator`, applies a `25 ms` smooth raised-cosine turn-interval mask (`±30 ms` padding), and saves WAV + MFCC profile.
   - **Diagnostic Ear/Mic WAVs:** Writes `left_cup_mics.wav`, `right_cup_mics.wav`, and `mic_0.wav`..`mic_3.wav` with RMS energy percentages for the 4-Mic Tap Test.

### FastAPI Endpoints & WebSocket Reference (`app.py`)

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Serves `static/index.html` dashboard |
| `/ws/live` | WebSocket | Dashboard connection and event messages. Connection does not establish headset availability. |
| `/api/headset/status` | GET | Reports whether a serial port was configured. |
| `/api/load_sample` | `GET` | Runs full pipeline on `simulated_4speaker_scene.wav` (or `simulated_cocktail_party_4ch.wav`) |
| `/api/upload_audio` | `POST` | Multipart upload (`.wav/.mp3/.mp4/.flac/.m4a/.ogg/.aac`, ≤ `25 MB`), runs full pipeline |
| `/api/mix_speakers` | `POST` | Mixes per-speaker isolated WAVs with custom `0.0–1.0` volume sliders into `selective_speaker_mix.wav` |
| `/api/headset/record?duration=30.0` | `POST` | Triggers `RECORD:<ms>` over serial, saves `live_headset_capture.wav`, runs full pipeline |
| `/api/headset/play` | POST | Streams the latest mix or filtered track. The bundled firmware supports audio only on this path. |
| `/api/headset/chime` | `POST` | Triggers hardware 3-note headset speaker chime (`CHIME`) |
| `/api/haptic/manual_test` | `POST` | Manual ESP32 haptic pulse test (`HAPTIC:255:500:RAPID_VIBE`) |
| `/api/haptic/cue_vibe` | `POST` | Triggered automatically during browser audio playback when reaching a logged hazard timestamp |
| `/api/audio/original`, `/clean_speech`, `/noise_only`, `/left_mics`, `/right_mics`, `/mic/{0..3}`, `/download/{filename}` | `GET` | Streams processed WAV files (`200 OK` / `FileResponse`) to browser `<audio>` elements |

---

## 5. Reading the dashboard

1. **Overview.** Load the simulation, upload a file or record through a verified headset. Compare the input reference, processed speech and estimated residual. Selecting Solo plays a track associated with one direction. The radar cones illustrate the selected mix and do not measure beam width.
2. **Voice activity.** Inspect energy, the speech score and event windows. The score is a heuristic. Head shadow, reflections and overlap can change the result.
3. **Direction of arrival.** The plot includes diagnostic angles from some loud frames. Only accepted speech frames enter the clustering stage. Silence can return an empty speaker list.
4. **Voice features.** Inspect the MFCC heatmap and mean coefficients of the mix or a track. These are descriptive features.
5. **Playback cues.** The browser checks playback against logged events within a 0.35 s tolerance. A pulse preview or a successful serial write cannot confirm physical motion.

## 6. Historical capstone figures and limitations

These figures come from the original capstone summary. The repository does not include sufficient raw trials to reproduce this table. Test conditions and the split between simulation and hardware need confirmation. Changes to steering, event history and processing invalidate any assumption that these values apply to this revision.

| Evaluation | Historical figure | Interpretation |
| --- | --- | --- |
| Direction error over 24 angles | Mean absolute errors of 2.92°, 4.58°, 8.44° and 14.11° under four increasingly noisy or reverberant conditions | The 2.5° grid spacing is a search increment. Actual error depends on signal and room. |
| Isolation | 18.42 dB during turn-taking | Temporal gating helps when people alternate. |
| Simultaneous speech | SIR change of +1.64 dB at 90° and −0.21 dB at 180° | An overlapping source remained audible. |
| Noise reduction | At −5 dB input SNR, +0.98 dB output SNR. At 0 dB input, +2.36 dB output. | The first difference is +5.98 dB. |
| Rule detector, ten examples | 80% accuracy, 100% precision, 60% recall | With five positives, three were found and two missed. No model improvement is established. |
| Timing estimate | 40 ms frame + 2.35 ms processing + 0.08 ms transfer + 25 ms spin-up = 67.43 ms | Component sum only. It excludes recording completion, the multi-frame decision, playback scheduling and actual response measurements. |

This project does not establish compliance with medical device or alarm standards. For current regression checks run `python -m unittest discover -s tests -v`. For hardware validation record synchronized acoustic onset and motor motion separately from software execution time.

### Future Scope (Phase 2)
1. Deploy full on-device DSP/TinyML (TFLite Micro / `ESP-DL` INT8 quantized siren/horn CNN + `ESP-DSP` FFT) directly on ESP32-S3 Xtensa LX7 SIMD cores without host PC tethering.
2. Replace wired USB-C streaming with low-latency wireless audio/control (`Wi-Fi UDP/WebSocket` + `BLE 5.0` mobile companion app).
3. Upgrade overlapping-speech separation using deep neural mask estimators or custom ASIC miniaturization and clinical audiogram gain tuning.
