# Follow one recording through DHAS

Start with **Load 4-Speaker Simulated Scene**. Keep the dashboard open beside the code. Search for the function names below to follow one click.

## 1. What happens when I click?

The **frontend** is the part you see. [index.html](../static/index.html) defines buttons, audio players and charts. [app.js](../static/app.js) decides what they do.

In `loadSampleScenario`, the browser asks for `GET /api/load_sample`. This address is an **endpoint**, a named way to ask a server for something. The **backend** is the Python program that answers it. In [app.py](../app.py), FastAPI routes this request to `load_sample`, which chooses a WAV and calls `process_audio_file`.

**Try it.** Open the browser's developer tools, select Network and load the sample. Inspect the response for `speakers` and `danger_events`. The response is JSON, a structured list of values. Separate requests fetch the WAVs for playback.

## 2. How do four microphones give a direction?

Imagine a person speaking on your right. The right microphones hear each syllable a little earlier. At 16,000 samples per second, a single sample lasts 62.5 microseconds. Across 16.8 cm, a side-on wave travels between earcups in about 0.49 ms at 343 m/s, roughly eight samples.

The code cuts the recording into 40 ms windows (640 samples) and moves forward 20 ms (320 samples) each time. The overlap means two successive windows share half their data.

- **VAD** estimates whether a window contains speech. Energy indicates how strong the signal is. Spectral flatness describes how evenly its energy spreads across frequencies.
- **GCC-PHAT** compares two channels, emphasizing timing. The peak tells us which shift best lines them up.
- **Direction of arrival** compares six pair delays with predictions for each angle. Front is 0°, right is 90°, rear is 180° and left is 270°. A fine grid gives more choices but cannot guarantee a small error.

Find these steps in [dsp_engine.py](../core/dsp_engine.py). Try explaining why a single microphone recording lacks the inter-microphone timing differences. That is why a mono demo uses an artificial direction.

## 3. What does “Speaker 1” mean?

[The grouping code](../core/speaker_engine.py) counts similar directions over time. Angles wrap around, so 359° and 1° are only 2° apart. A peak becomes a candidate speaker direction when it has enough support. The numbers follow angular order and have no persistent identity.

**Try it.** Count the radar markers in the example. Compare that count with the four sources in [the generator](../core/generate_4speaker_sim.py). Simultaneous sources, close directions and noisy frames make source counting imperfect. The algorithm estimates one dominant direction per accepted frame.

## 4. Why does Solo sound different?

A **beamformer** reverses the estimated arrival delays before averaging the channels. Sounds from the selected direction then reinforce one another. Other directions generally align less well. A further mask reduces poorly aligned frequency components.

The code also reduces sound outside the selected group's speaking times. This explains why taking turns is easier than separating two people talking at once. [The denoiser](../core/speech_denoiser.py) reduces stationary noise. [MFCCs](../core/mfcc_analyzer.py) describe the shape of a track's spectrum. They do not assign speaker identity here.

**Try it.** Keep a single speaker active and move its slider from 100% to 25%. In the test suite, the output amplitude falls to a quarter, within WAV rounding tolerance. Normalizing every mix to the same peak would undo that control.

## 5. What makes the headset vibrate?

The detector checks frequency bands, loudness and how concentrated the sound is in a few frequencies. Each microphone keeps its own six-window history. At least three windows must satisfy the loudness and tone checks. Event-specific rules then distinguish possible horns, alarms or sirens.

The example flags a horn-like sound near 3.6 seconds. This is a **position in the recording**. It says nothing about the time taken to detect it. Optional YAMNet annotations appear under `danger_events[].yamnet` when inference succeeds.

During browser playback, `attachHazardSyncToPlayer` watches the playhead and requests `POST /api/haptic/cue_vibe` near an event. A serial write is only a command. It does not prove the motor moved. The dashboard and the serial connection are separate, so a connected browser can work without a headset.

## 6. What do the tests measure?

- **Precision** asks how many reported alarms were correct. **Recall** asks how many true hazards were caught. An algorithm can make zero false alarms and still miss real hazards.
- A synthetic test has a known expected answer. For example, `test_right_and_left_steering` gives the microphones known delays and checks that the correct beam beats the opposite beam.
- A physical latency test would need synchronized observations of the incoming sound and actual motor motion. The software tests do not measure either.
- Run `python -m unittest discover -s tests -v` from the project root to check steering, clustering, sample playback preparation and mix levels.
