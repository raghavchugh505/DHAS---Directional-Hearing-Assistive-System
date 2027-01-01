import numpy as np
import soundfile as sf
from pathlib import Path
sr = 16000
dur = 6.0
t = np.linspace(0, dur, int(sr * dur), endpoint=False)
n_samples = len(t)
n_mics = 4
mic_coords = np.array([[.084, .026], [.084, -.026], [-.084, .026], [-.084, -.026]])
c = 343.0

def speech_sim(f0, t_arr, bursts):
    sig = np.zeros_like(t_arr)
    for h in range(1, 8):
        amp = (1.0 / h) * (1.0 + 0.15 * np.sin(2 * np.pi * 5 * t_arr))
        sig += amp * np.sin(2 * np.pi * h * f0 * t_arr)
    env = 0.5 * (1.0 + np.sin(2 * np.pi * 3.5 * t_arr))
    mask = np.zeros_like(t_arr, dtype=bool)
    for start, end in bursts:
        mask |= (t_arr >= start) & (t_arr <= end)
    sig[~mask] *= 0.05
    return sig * env * 0.25

def generate_demo(file_path):
    s1 = speech_sim(130, t, [(0.4, 2.8), (3.6, 5.8)])
    s2 = speech_sim(230, t, [(1.0, 3.8), (4.5, 5.9)])
    s3 = speech_sim(310, t, [(0.2, 1.8), (2.5, 4.0)])

    horn_mask = (t >= 4.2) & (t <= 4.75)
    horn = np.zeros_like(t)
    horn[horn_mask] = 0.7 * np.sin(2 * np.pi * 440 * t[horn_mask]) + 0.7 * np.sin(2 * np.pi * 554 * t[horn_mask])

    sources = [
        (s1, np.deg2rad(45.0)),
        (s2, np.deg2rad(160.0)),
        (s3, np.deg2rad(290.0)),
        (horn, np.deg2rad(90.0))
    ]

    multi_ch = np.zeros((n_samples, n_mics), dtype=np.float32)
    for sig, theta in sources:
        direction = np.array([np.sin(theta), np.cos(theta)])
        for ch in range(n_mics):
            delay = -np.dot(mic_coords[ch], direction) / c
            delay_samples = int(np.round(delay * sr))
            multi_ch[:, ch] += np.roll(sig, delay_samples)

    multi_ch += np.random.default_rng(42).normal(0, 0.015, size=multi_ch.shape)
    peak = np.max(np.abs(multi_ch))
    if peak > 0:
        multi_ch = multi_ch / peak * 0.92

    file_path = Path(file_path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(file_path, multi_ch, sr)


if __name__ == "__main__":
    generate_demo(Path(__file__).resolve().parents[1] / "data/sample_audio/simulated_cocktail_party_4ch.wav")
