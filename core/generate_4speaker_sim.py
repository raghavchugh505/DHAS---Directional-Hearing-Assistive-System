# -*- coding: utf-8 -*-
import numpy as np
import soundfile as sf
import os

def create_rich_harmonic_voice(f0, duration_sec, sr, bursts, vibrato_rate=5.0, vibrato_depth=4.0):
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    sig = np.zeros_like(t)

    # Vibrato (FM)
    f_mod = f0 + vibrato_depth * np.sin(2 * np.pi * vibrato_rate * t)
    phase = 2 * np.pi * np.cumsum(f_mod) / sr

    # Harmonic richness (formants & overtones)
    weights = [1.0, 0.7, 0.45, 0.35, 0.22, 0.15, 0.08, 0.04]
    for h_idx, w in enumerate(weights, start=1):
        sig += w * np.sin(h_idx * phase)

    # Speech envelope & syllables
    am_mod = 0.5 * (1.0 + np.sin(2 * np.pi * 3.8 * t))
    sig = sig * am_mod

    # Active speaking intervals
    active_mask = np.zeros_like(t, dtype=bool)
    for start, end in bursts:
        active_mask |= (t >= start) & (t <= end)

    sig[~active_mask] *= 0.005
    return sig * 0.40

def generate_4speaker_simulation(output_path, duration_sec=10.0, sr=16000, mic_radius=0.045):
    t = np.linspace(0, duration_sec, int(sr * duration_sec), endpoint=False)
    n_samples = len(t)
    n_mics = 4
    c = 343.0

    # DHAS Headset Earcup array coordinates (Schematic v6: 168mm inter-aural, 52mm front-rear)
    mic_coords = np.array([
        [+0.084, +0.026],  # Ch 0: Right Cup Front
        [+0.084, -0.026],  # Ch 1: Right Cup Rear
        [-0.084, +0.026],  # Ch 2: Left Cup Front
        [-0.084, -0.026]   # Ch 3: Left Cup Rear
    ])

    # 4 Distinct Speakers with speaking turns happening directly amidst the background noise:
    # Speaker 1: Low-pitch male voice (~115 Hz) at 35 deg (Front-Right)
    s1 = create_rich_harmonic_voice(115.0, duration_sec, sr, [(0.4, 2.5), (7.5, 9.6)], vibrato_rate=4.5)

    # Speaker 2: High-pitch female voice (~240 Hz) at 115 deg (Rear-Right)
    s2 = create_rich_harmonic_voice(240.0, duration_sec, sr, [(2.2, 4.4), (6.0, 7.8)], vibrato_rate=5.5)

    # Speaker 3: Tenor voice (~170 Hz) at 205 deg (Rear-Left)
    s3 = create_rich_harmonic_voice(170.0, duration_sec, sr, [(4.0, 6.2), (8.2, 9.8)], vibrato_rate=5.0)

    # Speaker 4: Deep Baritone (~90 Hz) at 295 deg (Front-Left)
    s4 = create_rich_harmonic_voice(90.0, duration_sec, sr, [(0.8, 3.0), (5.5, 7.2)], vibrato_rate=4.2)

    # Emergency Hazard: Loud Dual-Tone Siren / Horn blast at t = 3.6 to 4.25 sec at 90 deg
    hazard = np.zeros_like(t)
    hazard_mask = (t >= 3.6) & (t <= 4.25)
    hazard[hazard_mask] = 0.90 * np.sin(2 * np.pi * 520 * t[hazard_mask]) + 0.90 * np.sin(2 * np.pi * 660 * t[hazard_mask])

    sources = [
        (s1, np.deg2rad(35.0)),
        (s2, np.deg2rad(115.0)),
        (s3, np.deg2rad(205.0)),
        (s4, np.deg2rad(295.0)),
        (hazard, np.deg2rad(90.0))
    ]

    multi_ch = np.zeros((n_samples, n_mics), dtype=np.float32)

    for sig, theta in sources:
        # Navigation coordinates: 0° = Front (+Y), 90° = Right (+X), 180° = Rear (-Y), 270° = Left (-X)
        dir_vec = np.array([np.sin(theta), np.cos(theta)])
        for ch in range(n_mics):
            delay_sec = -np.dot(mic_coords[ch], dir_vec) / c
            delay_samples = int(np.round(delay_sec * sr))
            multi_ch[:, ch] += np.roll(sig, delay_samples)

    # SUBSTANTIAL REALISTIC CONTINUOUS NOISE:
    # 1. Low-frequency AC / Engine Drone (120 Hz hum + 240 Hz harmonic)
    hum = 0.05 * np.sin(2 * np.pi * 120 * t) + 0.03 * np.sin(2 * np.pi * 240 * t)
    
    # 2. Continuous Pink / HVAC Airflow noise
    white = np.random.normal(0, 0.035, size=multi_ch.shape)
    hvac_noise = np.zeros_like(white)
    for ch in range(n_mics):
        hvac_noise[:, ch] = np.convolve(white[:, ch], [0.4, 0.3, 0.2, 0.1], mode="same")

    for ch in range(n_mics):
        multi_ch[:, ch] += hum + hvac_noise[:, ch]

    # Normalize audio
    peak = np.max(np.abs(multi_ch))
    if peak > 0:
        multi_ch = (multi_ch / peak) * 0.92

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    sf.write(output_path, multi_ch.astype(np.float32), sr)
    print("4-Speaker Acoustic Simulation with continuous noise created at:", output_path)

if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(base_dir, "data", "sample_audio", "simulated_4speaker_scene.wav")
    generate_4speaker_simulation(out)
