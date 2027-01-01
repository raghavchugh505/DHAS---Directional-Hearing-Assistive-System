import numpy as np
from scipy import signal
from typing import Tuple, List, Dict, Optional

class VoiceActivityDetector:
    def __init__(self, sample_rate: int = 16000, frame_duration_ms: float = 30.0, energy_thresh: float = 0.0002):
        self.sample_rate = sample_rate
        self.frame_len = int(sample_rate * (frame_duration_ms / 1000.0))
        self.energy_thresh = energy_thresh
        self.noise_floor = 1e-4

    def compute_energy(self, frame: np.ndarray) -> float:
        return float(np.mean(frame ** 2))

    def compute_spectral_flatness(self, frame: np.ndarray) -> float:
        spectrum = np.abs(np.fft.rfft(frame * np.hanning(len(frame)))) ** 2 + 1e-12
        geometric_mean = np.exp(np.mean(np.log(spectrum)))
        arithmetic_mean = np.mean(spectrum)
        return float(geometric_mean / arithmetic_mean)

    def is_speech(self, frame: np.ndarray) -> Tuple[bool, float]:
        energy = self.compute_energy(frame)
        flatness = self.compute_spectral_flatness(frame)
        
        if energy < self.energy_thresh * 0.5:
            self.noise_floor = 0.95 * self.noise_floor + 0.05 * energy

        # Check phonetic vocal harmonics vs electronic sirens
        n = len(frame)
        w = frame * np.hanning(n)
        fft_mag = np.abs(np.fft.rfft(w))
        freqs = np.fft.rfftfreq(n, 1.0 / self.sample_rate)
        tot = float(np.sum(fft_mag)) + 1e-9
        
        voice_fund = float(np.sum(fft_mag[(freqs >= 90) & (freqs <= 360)])) / tot
        sub_bass = float(np.sum(fft_mag[freqs < 200])) / tot
        mid_high = float(np.sum(fft_mag[freqs >= 600])) / tot
        siren_band = float(np.sum(fft_mag[(freqs >= 550) & (freqs <= 2200)])) / tot

        # Electronic sirens and high-pitched alarms have virtually zero vocal fundamental
        if (siren_band >= 0.18 or mid_high >= 0.50) and voice_fund < 0.06 and sub_bass < 0.25:
            return False, 0.0

        db = float(20.0 * np.log10(np.sqrt(energy) + 1e-9))
        if db < -36.0 or energy < self.energy_thresh:
            return False, 0.0

        snr_ratio = energy / (self.noise_floor + 1e-6)
        speech_prob = 1.0 / (1.0 + np.exp(-0.5 * (snr_ratio - 4.0))) * (1.0 - np.clip(flatness, 0, 1) * 0.6)
        if voice_fund >= 0.08 or sub_bass >= 0.35:
            speech_prob = max(speech_prob, 0.75)
        is_active = bool(speech_prob > 0.40 and energy > self.energy_thresh)
        return is_active, float(np.clip(speech_prob, 0.0, 1.0))


class DirectionOfArrivalEstimator:
    def __init__(self, mic_coords: np.ndarray, sample_rate: int = 16000, speed_of_sound: float = 343.0):
        self.mic_coords = np.array(mic_coords)
        self.n_mics = self.mic_coords.shape[0]
        self.sample_rate = sample_rate
        self.c = speed_of_sound

    def gcc_phat(self, sig1: np.ndarray, sig2: np.ndarray, max_tau: Optional[float] = None) -> Tuple[float, float]:
        n = len(sig1) + len(sig2)
        n_fft = 2 ** int(np.ceil(np.log2(n)))

        SIG1 = np.fft.rfft(sig1, n=n_fft)
        SIG2 = np.fft.rfft(sig2, n=n_fft)
        
        R12 = SIG1 * np.conj(SIG2)
        # Regularized PHAT prevents division by zero-padded noise
        R12_phat = R12 / (np.abs(R12) + 0.05 * (np.max(np.abs(R12)) + 1e-12))
        cc = np.fft.irfft(R12_phat, n=n_fft)
        
        max_lag = int(self.sample_rate * max_tau) if max_tau else len(sig1)
        cc = np.concatenate((cc[-max_lag:], cc[:max_lag + 1]))
        
        peak_idx = int(np.argmax(cc))
        
        # Sub-sample parabolic peak interpolation
        sub_peak = float(peak_idx)
        if 0 < peak_idx < len(cc) - 1:
            alpha = float(cc[peak_idx - 1])
            beta = float(cc[peak_idx])
            gamma = float(cc[peak_idx + 1])
            denom = 2.0 * (alpha - 2.0 * beta + gamma)
            if abs(denom) > 1e-12:
                delta = (alpha - gamma) / denom
                if abs(delta) < 1.0:
                    sub_peak = peak_idx + delta

        delay = (sub_peak - max_lag) / float(self.sample_rate)
        return float(delay), float(np.max(cc))

    def estimate_azimuth(self, multi_channel_frame: np.ndarray, grid_res_deg: float = 2.5) -> Tuple[float, float]:
        # Pre-normalize each mic channel by its RMS to eliminate hardware sensitivity discrepancies
        norm_frame = np.zeros_like(multi_channel_frame, dtype=np.float32)
        for ch in range(self.n_mics):
            rms_ch = float(np.sqrt(np.mean(multi_channel_frame[:, ch] ** 2))) + 1e-9
            norm_frame[:, ch] = multi_channel_frame[:, ch] / rms_ch

        angles = np.deg2rad(np.arange(0, 360, grid_res_deg))
        srp_energy = np.zeros(len(angles))

        pairs = []
        for i in range(self.n_mics):
            for j in range(i + 1, self.n_mics):
                pairs.append((i, j))

        tdoas = {}
        weights = {}
        for (i, j) in pairs:
            dist = np.linalg.norm(self.mic_coords[i, :2] - self.mic_coords[j, :2])
            max_tau = dist / self.c
            tdoa, weight = self.gcc_phat(norm_frame[:, i], norm_frame[:, j], max_tau=max_tau)
            tdoas[(i, j)] = tdoa
            weights[(i, j)] = weight

        for k, theta in enumerate(angles):
            # Navigation coordinates: 0° = Front (+Y), 90° = Right (+X), 180° = Rear (-Y), 270° = Left (-X)
            direction = np.array([np.sin(theta), np.cos(theta)])
            power = 0.0
            for (i, j) in pairs:
                mic_vec = self.mic_coords[i, :2] - self.mic_coords[j, :2]
                theoretical_tdoa = -np.dot(mic_vec, direction) / self.c
                error = np.abs(tdoas[(i, j)] - theoretical_tdoa)
                power += weights[(i, j)] * np.exp(-0.5 * (error / (1.5 / self.sample_rate)) ** 2)
            
            srp_energy[k] = power

        best_idx = np.argmax(srp_energy)
        best_angle = float(np.rad2deg(angles[best_idx]))
        confidence = float(srp_energy[best_idx] / (np.mean(srp_energy) + 1e-6))
        return best_angle, confidence


class SpatialBeamformer:
    def __init__(self, mic_coords: np.ndarray, sample_rate: int = 16000, speed_of_sound: float = 343.0):
        self.mic_coords = np.array(mic_coords)
        self.n_mics = self.mic_coords.shape[0]
        self.sample_rate = sample_rate
        self.c = speed_of_sound

    def beamform(self, multi_channel_audio: np.ndarray, target_angle_deg: float) -> np.ndarray:
        n_samples, n_mics = multi_channel_audio.shape
        theta = np.deg2rad(target_angle_deg)
        source_dir = np.array([np.sin(theta), np.cos(theta)])
        
        centroid = np.mean(self.mic_coords[:, :2], axis=0)
        delays = []
        for i in range(n_mics):
            pos = self.mic_coords[i, :2] - centroid
            tau = -np.dot(pos, source_dir) / self.c
            delays.append(tau)

        n_fft = 1024
        hop_size = 256
        window = np.hanning(n_fft)

        stfts = [signal.stft(multi_channel_audio[:, ch], fs=self.sample_rate, window=window, nperseg=n_fft, noverlap=n_fft-hop_size)[2] 
                 for ch in range(n_mics)]
        stfts = np.array(stfts)
        freqs = signal.stft(multi_channel_audio[:, 0], fs=self.sample_rate, window=window, nperseg=n_fft, noverlap=n_fft-hop_size)[0]

        aligned_stfts = np.zeros_like(stfts)
        for ch in range(n_mics):
            # Undo the arrival delay. A delayed channel needs a phase advance.
            phase_shift = np.exp(1j * 2 * np.pi * freqs[:, None] * delays[ch])
            aligned_stfts[ch] = stfts[ch] * phase_shift

        beamformed_stft = np.mean(aligned_stfts, axis=0)

        # Zelinski coherence spatial post-filter: suppresses off-axis speakers/noise per time-frequency bin
        if n_mics > 1:
            sum_power = np.abs(beamformed_stft) ** 2
            mean_power = np.mean(np.abs(aligned_stfts) ** 2, axis=0) + 1e-12
            coherence = np.clip(sum_power / mean_power, 0.0, 1.0)
            spatial_mask = 0.08 + 0.92 * (coherence ** 1.5)
            beamformed_stft = beamformed_stft * spatial_mask

        _, enhanced_audio = signal.istft(beamformed_stft, fs=self.sample_rate, window=window, nperseg=n_fft, noverlap=n_fft-hop_size)
        
        if len(enhanced_audio) > n_samples:
            enhanced_audio = enhanced_audio[:n_samples]
        elif len(enhanced_audio) < n_samples:
            enhanced_audio = np.pad(enhanced_audio, (0, n_samples - len(enhanced_audio)))
            
        return enhanced_audio.astype(np.float32)
