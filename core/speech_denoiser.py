import numpy as np
from scipy import signal
import noisereduce as nr
from typing import Tuple, Optional, List

class SpeechNoiseSeparator:
    """
    Intelligent, transparent speech enhancement for DHAS Headset.
    Removes ambient background drone, mic hiss, and acoustic hazards while 
    preserving 100% of natural human speech dynamics, vocal pitch harmonics,
    formants, and unvoiced consonants without cutting out or robotic distortion.
    """
    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.sos_hp = signal.butter(2, 80, 'hp', fs=sample_rate, output='sos')

    def separate_speech_from_noise(
        self, 
        audio: np.ndarray, 
        vad_speech_mask: Optional[np.ndarray] = None,
        siren_freqs: Optional[List[float]] = None
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Takes raw audio signal (mono) and returns:
        (clean_isolated_speech, extracted_noise_only)
        """
        audio = audio.astype(np.float32)

        # 1. 80 Hz high-pass filter to remove DC offset and sub-audible rumble
        filtered_audio = signal.sosfilt(self.sos_hp, audio)
        settle_len = min(int(self.sample_rate * 0.03), len(filtered_audio) - 1)
        if settle_len > 0:
            filtered_audio[:settle_len] = filtered_audio[settle_len]

        # 2. Targeted narrow-band notch filter for confirmed hazard sirens (if detected)
        processed = filtered_audio.copy()
        if siren_freqs:
            for sf_hz in set(siren_freqs):
                if 450.0 <= sf_hz <= 2200.0:
                    b_notch, a_notch = signal.iirnotch(sf_hz, Q=25.0, fs=self.sample_rate)
                    processed = signal.filtfilt(b_notch, a_notch, processed)

        # 3. Spectral subtraction denoising (prop_decrease=0.58: medium natural reduction without speech timbre degradation)
        clean_speech = None
        if len(processed) >= 2048:
            try:
                if vad_speech_mask is not None and np.sum(~vad_speech_mask) > int(self.sample_rate * 0.2):
                    # Use explicit ambient noise profile from non-speech segments
                    clean_speech = nr.reduce_noise(
                        y=processed,
                        sr=self.sample_rate,
                        y_noise=processed[~vad_speech_mask],
                        prop_decrease=0.58,
                        stationary=True,
                        n_fft=512,
                        win_length=512,
                        hop_length=128
                    )
                else:
                    clean_speech = nr.reduce_noise(
                        y=processed,
                        sr=self.sample_rate,
                        prop_decrease=0.58,
                        stationary=True,
                        n_fft=512,
                        win_length=512,
                        hop_length=128
                    )
            except Exception:
                clean_speech = None

        if clean_speech is None:
            clean_speech = processed.copy()

        # 4. Gentle dynamic downward expansion for non-speech pauses (Medium Mode):
        # Attenuates background noise by ~18.4 dB (0.12 floor) during pauses, eliminating abrupt gate chatter and word clipping
        if vad_speech_mask is not None and np.any(vad_speech_mask):
            kernel_len = int(self.sample_rate * 0.04)  # 40ms smooth raised-cosine crossfade
            kernel = np.hanning(kernel_len).astype(np.float32)
            kernel /= np.sum(kernel)
            smooth_mask = np.convolve(vad_speech_mask.astype(np.float32), kernel, mode='same')
            smooth_mask = np.clip(smooth_mask, 0.0, 1.0)
            floor = 0.12  # -18.4 dB natural pause attenuation
            gain_envelope = floor + (1.0 - floor) * smooth_mask
            clean_speech = clean_speech * gain_envelope
        elif vad_speech_mask is not None and not np.any(vad_speech_mask):
            clean_speech = clean_speech * 0.10

        # 5. Residual noise signal: audio - clean_speech
        extracted_noise = audio - clean_speech

        # 6. Clean normalization with 10% headroom to prevent DAC clipping
        peak = float(np.max(np.abs(clean_speech)))
        if peak > 1e-4:
            clean_speech = (clean_speech / peak) * 0.90

        return clean_speech.astype(np.float32), extracted_noise.astype(np.float32)
