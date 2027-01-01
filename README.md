# DHAS · Directional Hearing Assistive System

**Record a conversation, see where speech came from and listen to selected directions.** DHAS pairs a four-microphone ESP32-S3 headset with a Python workstation. The dashboard also marks possible horns, alarms and sirens for optional vibration cues during browser playback.

A Biomedical Engineering capstone at Thapar Institute of Engineering & Technology, Patiala. The software demo works without hardware.

![DHAS dashboard showing three estimated directions, a mix control for each and a horn candidate at 3.60 seconds](docs/images/dashboard_overview.png)

## Try the ten-second recording

Open a terminal in a new directory. Use Python 3.12 and a virtual environment.

```sh
git clone https://github.com/raghavchugh505/DHAS---Directional-Hearing-Assistive-System.git
cd DHAS---Directional-Hearing-Assistive-System
python -m venv .venv
```

Activate it with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS or Linux. Then run

```sh
python -m pip install -r requirements.txt
python app.py
```

1. Open [the local dashboard](http://127.0.0.1:8000/) and select **Load 4-Speaker Simulated Scene**. Allow extra time for the first analysis.
2. Play the input mix. Use **Solo Only** on two different directions, then bring a second track into the mix at 25%.
3. Jump to the event near **3.6 s**. Compare the input and filtered tracks. The cue refers to the original recording even if filtering reduces the sound.
4. Inspect the voice activity timeline and direction plot. On a local run of the bundled WAV, four simulated sources produced **three direction groups**. A marker represents a cluster of observations, so several voices may share a marker.

Use one local session at a time. Uploads and processed WAVs remain in `data/uploads` and `data/processed`. The server shares files and session state across clients. Keep it local and use recordings you have permission to process.

## How it works

| Stage | Implementation |
| --- | --- |
| Capture | Four INMP441 microphones share clocks across two earcups. The ESP32-S3 sends four 16 kHz channels over USB. The host analyzes a completed recording. |
| Locate | For speech-like frames, GCC-PHAT estimates arrival-time differences for six pairs. A 2.5° search grid scores candidate directions against those delays. |
| Group | A circular histogram groups directions and time intervals. The same person can move between groups. Two people at one angle may merge. |
| Listen | Delay-and-sum beamforming aligns each track. A coherence mask, noise reduction and turn-based fades reduce competing sounds. Overlapping speech can leak through. |
| Review | The dashboard shows 13 MFCCs per track to explore timbre. Spectral rules flag possible events. Optional YAMNet predictions annotate the event data without deciding the trigger. |

**Input matters.** Use four synchronized channels in right-front, right-rear, left-front, left-rear order for array processing. Mono and stereo uploads use a simulated source at 45°. Their displayed direction is synthetic. Uploads must be at least 0.25 s long and at most 25 MiB.

## Hardware prototype

![Assembled DHAS headset prototype](docs/images/hardware_prototype.jpg)

The [headset firmware](hardware/dhas_headset_firmware/dhas_headset_firmware.ino) handles capture, playback and digital motor pulses. The [schematic](docs/dhas_circuit_schematic.html) is a design reference. Download it to view the SVG in a browser.

> **Hardware review needed.** The drawing shows a 3 V motor on a 5 V switched rail. The sketch drives GPIO 7 fully on during pulses, including at startup. It does not implement a PWM duty cap. Keep the motor supply disconnected until the actual wiring, motor rating and drive circuit have been verified.

Serial access is off by default. For a verified setup, set `DHAS_PORT` to the headset port before launching Python. For example, use `$env:DHAS_PORT = "COM5"` in PowerShell, substituting the actual port. Close any serial monitor first. The status message indicates port configuration only.

**Scope:** This is an educational prototype for recorded audio. Browser playback can request pulses at logged timestamps. The included firmware plays streamed audio without processing cue timestamps. There is no continuous hazard monitoring or demonstrated clinical or safety certification. Do not rely on DHAS for emergency alerts.

## Evidence and tests

Run the software checks without a headset from the repository root.

```sh
python -m unittest discover -s tests -v
```

The [tests](tests/test_pipeline.py) check steering in both directions, circular clustering, stereo silence, input validation, independent microphone history, the sample and mixer behavior. They substitute the model and headset. They do not measure device response or neural model accuracy.

The [technical reference](docs/DHAS_Complete_Project_and_Dashboard_KnowledgeBase.md) preserves the original capstone figures with their limitations. For example, the ten-case rule baseline reported 100% precision and **60% recall**. Some hazards were missed. The quoted 67.43 ms component sum cannot establish latency from sound onset to vibration. Historical results need remeasurement after DSP changes.

## Explore the implementation

- [Beginner walkthrough and demo exercises](docs/WALKTHROUGH.md)
- [FastAPI routes and recording pipeline](app.py)
- [Direction estimation and beamforming](core/dsp_engine.py) · [Grouping speech turns](core/speaker_engine.py)
- [Event rules and serial controller](hardware/haptic_controller.py) · [Optional classifier](hardware/yamnet_detector.py)
- [Browser controls](static/app.js) · [Dashboard layout](static/index.html)

### Optional audio generators

- `python core/generate_demo.py` regenerates the six-second fallback WAV. It overwrites that sample file.
- `python core/generate_human_convo.py` requires Windows, `pywin32` and three SAPI voices. Its outputs go to `data/generated/`. You can upload the generated conversation without replacing the bundled scene.

## Team

Raghav Chugh · Daksh Jain · Aditya N Chowdhury · Tanishq Gandharv · Sanya Chauhan

Supervised by Dr. Deepti Mittal and Dr. Debasmita Mondal, Department of Electrical & Instrumentation Engineering, TIET.
