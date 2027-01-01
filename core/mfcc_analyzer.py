import numpy as np
import librosa
from typing import Dict, Any, List

class MFCCSpeakerProfiler:
    """
    Extracts Mel-Frequency Cepstral Coefficients (MFCCs) for speaker biometric differentiation.
    Calculates 13-20 cepstral coefficients, delta (velocity) and delta-delta (acceleration)
    to profile acoustic vocal tract characteristics of each speaker.
    """
    def __init__(self, sample_rate: int = 16000, n_mfcc: int = 13, n_fft: int = 512, hop_length: int = 256):
        self.sample_rate = sample_rate
        self.n_mfcc = n_mfcc
        self.n_fft = n_fft
        self.hop_length = hop_length

    def extract_mfcc(self, audio: np.ndarray) -> np.ndarray:
        """
        Computes static MFCCs, shape: (n_mfcc, n_time_frames)
        """
        if len(audio) < self.n_fft:
            audio = np.pad(audio, (0, self.n_fft - len(audio)))
        
        mfccs = librosa.feature.mfcc(
            y=audio.astype(np.float32),
            sr=self.sample_rate,
            n_mfcc=self.n_mfcc,
            n_fft=self.n_fft,
            hop_length=self.hop_length
        )
        return mfccs

    def extract_full_profile(self, audio: np.ndarray) -> Dict[str, Any]:
        """
        Computes MFCC matrix, delta, delta2, spectral centroid, and downsampled heatmap data for UI.
        """
        mfccs = self.extract_mfcc(audio)
        delta_mfccs = librosa.feature.delta(mfccs)
        delta2_mfccs = librosa.feature.delta(mfccs, order=2)
        
        # Mean acoustic timbre vector (Speaker Signature)
        timbre_vector = np.mean(mfccs, axis=1)
        
        # Downsample time frames for smooth browser rendering (max 60 points)
        n_frames = mfccs.shape[1]
        step = max(1, n_frames // 50)
        downsampled_mfcc = mfccs[:, ::step]
        
        # Prepare JSON serializable heatmap: List of rows [coef_index, list_of_values]
        heatmap = []
        for i in range(self.n_mfcc):
            heatmap.append({
                "coeff": f"c{i+1}",
                "values": [round(float(v), 3) for v in downsampled_mfcc[i]]
            })

        # Spectral Centroid
        centroid = librosa.feature.spectral_centroid(y=audio, sr=self.sample_rate, n_fft=self.n_fft, hop_length=self.hop_length)[0]
        downsampled_centroid = [round(float(v), 1) for v in centroid[::step]]

        return {
            "n_mfcc": self.n_mfcc,
            "mean_timbre_vector": [round(float(v), 3) for v in timbre_vector],
            "heatmap": heatmap,
            "spectral_centroid": downsampled_centroid,
            "total_frames": n_frames
        }
