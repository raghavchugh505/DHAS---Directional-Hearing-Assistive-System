import os
from pathlib import Path
import soundfile as sf
import numpy as np

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "data" / "generated"


def synthesize_direct_sapi():
    # Optional Windows-only generator. The dashboard never imports pywin32.
    import win32com.client
    temp_dir = OUTPUT_DIR / "temp_voices"
    os.makedirs(temp_dir, exist_ok=True)

    spk_engine = win32com.client.Dispatch("SAPI.SpVoice")
    voices = spk_engine.GetVoices()
    if voices.Count < 3:
        raise RuntimeError("This optional demo requires three Windows SAPI voices.")
    
    dialogue = [
        ("spk1.wav", 0, "Can you hear my voice clearly through all this background noise?"),
        ("spk2.wav", 2, "Yes David, the cats meowing and crow calls outside are very distracting."),
        ("spk3.wav", 1, "Let us see if the directional hearing system can separate our voices.")
    ]

    files = []
    for fname, voice_idx, text in dialogue:
        out_path = os.path.join(temp_dir, fname)
        spk_engine.Voice = voices.Item(voice_idx)
        spk_engine.Rate = 0

        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Open(out_path, 3, False)
        spk_engine.AudioOutputStream = stream
        spk_engine.Speak(text)
        stream.Close()
        files.append(out_path)

    return files

def generate_crow_caw(sr, duration=0.8):
    # Crow caw: raspy FM modulated guttural burst around 900-1400 Hz
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    f0 = 1100 + 200 * np.sin(2 * np.pi * 7 * t) - 400 * t
    phase = 2 * np.pi * np.cumsum(f0) / sr
    rasp = 0.5 * np.sin(phase) + 0.3 * np.sin(2 * phase) + 0.2 * np.sin(3 * phase)
    # Add harsh grit
    grit = np.random.normal(0, 0.25, len(t))
    env = np.sin(np.pi * t / duration) ** 1.5
    return (rasp + grit) * env * 0.45

def generate_cat_meow(sr, duration=1.2):
    # Cat meow: rising then falling pitch sweep from 450 Hz up to 850 Hz then down to 400 Hz
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # Pitch curve: peaks in middle
    f_pitch = 450 + 400 * np.sin(np.pi * t / duration)
    phase = 2 * np.pi * np.cumsum(f_pitch) / sr
    # Formants for 'me-oww'
    sig = np.sin(phase) + 0.5 * np.sin(2 * phase) + 0.25 * np.sin(3 * phase) + 0.15 * np.sin(4 * phase)
    env = (np.sin(np.pi * t / duration) ** 2)
    return sig * env * 0.40

def build_multichannel_conversation():
    voice_files = synthesize_direct_sapi()
    target_sr = 16000
    n_mics = 4
    c = 343.0
    mic_coords = np.array([[.084, .026], [.084, -.026], [-.084, .026], [-.084, -.026]])

    audio_tracks = []
    for vf in voice_files:
        d, sr = sf.read(vf)
        if len(d.shape) > 1:
            d = d[:, 0]
        if sr != target_sr:
            from scipy import signal
            num_samples = int(len(d) * float(target_sr) / sr)
            d = signal.resample(d, num_samples)
        peak = np.max(np.abs(d))
        if peak > 0:
            d = (d / peak) * 0.90
        audio_tracks.append(d)

    d1, d2, d3 = audio_tracks

    # Trim silence from speech tracks
    d1 = d1[int(np.where(np.abs(d1)>0.015)[0][0]):int(np.where(np.abs(d1)>0.015)[0][-1])]
    d2 = d2[int(np.where(np.abs(d2)>0.015)[0][0]):int(np.where(np.abs(d2)>0.015)[0][-1])]
    d3 = d3[int(np.where(np.abs(d3)>0.015)[0][0]):int(np.where(np.abs(d3)>0.015)[0][-1])]

    total_dur_sec = 25.0
    total_samples = int(total_dur_sec * target_sr)
    t = np.linspace(0, total_dur_sec, total_samples, endpoint=False)

    s1_full = np.zeros(total_samples, dtype=np.float32)
    s2_full = np.zeros(total_samples, dtype=np.float32)
    s3_full = np.zeros(total_samples, dtype=np.float32)

    # 1. Speaker 1: David at 35° (t = 0.5s to ~5.0s)
    idx1 = int(0.5 * target_sr)
    len1 = min(len(d1), total_samples - idx1)
    s1_full[idx1 : idx1 + len1] = d1[:len1]

    # 2. Cat Meow at 70°: t = 5.3s to 6.5s
    cat_sound = generate_cat_meow(target_sr, duration=1.2) * 0.70
    noise_cat = np.zeros(total_samples, dtype=np.float32)
    idx_cat = int(5.3 * target_sr)
    noise_cat[idx_cat : idx_cat + len(cat_sound)] = cat_sound

    # 3. Speaker 2: Zira at 135° (t = 7.0s to ~13.1s)
    idx2 = int(7.0 * target_sr)
    len2 = min(len(d2), total_samples - idx2)
    s2_full[idx2 : idx2 + len2] = d2[:len2]

    # 4. Loud Car Horn at 90°: t = 13.5s to 14.1s (Danger Transient Alert)
    noise_horn = np.zeros(total_samples, dtype=np.float32)
    h_mask = (t >= 13.5) & (t <= 14.1)
    noise_horn[h_mask] = 0.45 * np.sin(2 * np.pi * 520 * t[h_mask]) + 0.45 * np.sin(2 * np.pi * 660 * t[h_mask])

    # 5. Crow Cawing at 190°: t = 14.4s to 15.8s
    crow1 = generate_crow_caw(target_sr, duration=0.6) * 0.85
    crow2 = generate_crow_caw(target_sr, duration=0.6) * 0.85
    noise_crow = np.zeros(total_samples, dtype=np.float32)
    idx_crow1 = int(14.4 * target_sr)
    idx_crow2 = int(15.1 * target_sr)
    noise_crow[idx_crow1 : idx_crow1 + len(crow1)] = crow1
    noise_crow[idx_crow2 : idx_crow2 + len(crow2)] = crow2

    # 6. Speaker 3: Hazel at 270° (t = 16.2s to ~22.6s)
    idx3 = int(16.2 * target_sr)
    len3 = min(len(d3), total_samples - idx3)
    s3_full[idx3 : idx3 + len3] = d3[:len3]

    sources = [
        (s1_full, np.deg2rad(35.0)),
        (s2_full, np.deg2rad(135.0)),
        (s3_full, np.deg2rad(270.0)),
        (noise_cat, np.deg2rad(70.0)),
        (noise_crow, np.deg2rad(190.0)),
        (noise_horn, np.deg2rad(90.0))
    ]

    multi_ch = np.zeros((total_samples, n_mics), dtype=np.float32)
    clean_mic0 = np.zeros(total_samples, dtype=np.float32)
    for source_index, (sig, theta) in enumerate(sources):
        dir_vec = np.array([np.sin(theta), np.cos(theta)])
        for ch in range(n_mics):
            delay_sec = -np.dot(mic_coords[ch], dir_vec) / c
            delay_samples = int(np.round(delay_sec * target_sr))
            shifted = np.roll(sig, delay_samples)
            multi_ch[:, ch] += shifted
            if source_index < 3 and ch == 0:
                clean_mic0 += shifted

    # Add gentle ambient pink noise
    white = np.random.normal(0, 0.020, size=multi_ch.shape)
    hvac_noise = np.zeros_like(white)
    for ch in range(n_mics):
        hvac_noise[:, ch] = np.convolve(white[:, ch], [0.4, 0.3, 0.2, 0.1], mode="same")
        multi_ch[:, ch] += hvac_noise[:, ch]

    peak = np.max(np.abs(multi_ch))
    scaling_factor = 1.0
    if peak > 0:
        scaling_factor = 0.94 / peak
        multi_ch = multi_ch * scaling_factor

    # Generate ground-truth clean speech signal (S1 + S2 + S3 with no cat, crow, horn, or hiss)
    clean_dialogue_speech = clean_mic0 * scaling_factor
    noise_only_track = multi_ch[:, 0] - clean_dialogue_speech

    out_dir = OUTPUT_DIR
    final_out = os.path.join(out_dir, "three_voice_conversation.wav")
    clean_out = os.path.join(out_dir, "simulated_clean_speech_reference.wav")
    noise_out = os.path.join(out_dir, "simulated_noise_reference.wav")

    sf.write(final_out, multi_ch.astype(np.float32), target_sr)
    sf.write(clean_out, clean_dialogue_speech.astype(np.float32), target_sr)
    sf.write(noise_out, noise_only_track.astype(np.float32), target_sr)
    print("Conversation file with Crows, Cats, and Horns successfully written to:", final_out)
    print("Reference Clean Speech saved to:", clean_out)
    print("Reference Noise saved to:", noise_out)

if __name__ == "__main__":
    build_multichannel_conversation()
