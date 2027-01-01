"""
Google YAMNet Deep Learning Classifier for DHAS Acoustic Hazard Detection
Uses ONNX Runtime with AudioSet 521-class taxonomy.
"""

import os
import csv
import numpy as np
import librosa
import onnxruntime as ort

class YAMNetAudioClassifier:
    """
    Lightweight MobileNet-based Audio Event Classifier.
    Classifies 16 kHz audio waveforms into 521 AudioSet categories,
    focusing on emergency sirens, alarms, and horns.
    """

    HAZARD_KEYWORDS = [
        'police car (siren)',
        'ambulance (siren)',
        'fire engine, fire truck (siren)',
        'siren',
        'civil defense siren',
        'car alarm',
        'smoke detector, smoke alarm',
        'fire alarm',
        'vehicle horn, car horn, honking',
        'air horn, truck horn',
        'train horn',
        'alarm'
    ]

    def __init__(self, model_path: str = None, class_map_path: str = None):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        if model_path is None:
            model_path = os.path.join(base_dir, 'yamnet.onnx')
        if class_map_path is None:
            class_map_path = os.path.join(base_dir, 'yamnet_class_map.csv')

        self.model_path = model_path
        self.class_map_path = class_map_path
        self.session = None
        self.class_names = []
        self.hazard_indices = []

        if os.path.exists(model_path) and os.path.exists(class_map_path):
            self._load_model()

    def _load_model(self):
        # Load class names
        with open(self.class_map_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader)  # Header
            self.class_names = [row[2] for row in reader]

        # Map hazard indices
        for idx, name in enumerate(self.class_names):
            nl = name.lower()
            if any(hk in nl for hk in self.HAZARD_KEYWORDS) and 'french horn' not in nl:
                self.hazard_indices.append((idx, name))

        # Initialize ONNX inference session
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(self.model_path, sess_options=opts)

    @property
    def is_available(self) -> bool:
        return self.session is not None and len(self.class_names) > 0

    def extract_yamnet_spectrogram(self, waveform_16k: np.ndarray) -> np.ndarray:
        """Extract 96x64 log-mel spectrogram matching YAMNet frontend specifications."""
        target_len = 15600  # 0.975s @ 16 kHz
        if len(waveform_16k) < target_len:
            padded = np.pad(waveform_16k, (0, target_len - len(waveform_16k)))
        else:
            padded = waveform_16k[:target_len]

        # Standard YAMNet Mel frontend: 25ms win, 10ms hop, 64 mel bins (125-7500 Hz)
        mel = librosa.feature.melspectrogram(
            y=padded.astype(np.float32),
            sr=16000,
            n_fft=512,
            hop_length=160,
            win_length=400,
            window='hann',
            n_mels=64,
            fmin=125,
            fmax=7500,
            power=2.0
        )
        # Log mel spectrogram: log(mel + 0.001)
        log_mel = np.log(mel.T[:96, :] + 0.001).astype(np.float32)
        return log_mel.reshape(1, 1, 96, 64)

    def classify(self, waveform_16k: np.ndarray, top_k: int = 5):
        """Run YAMNet inference on audio waveform and check for emergency hazards."""
        if not self.is_available:
            return {'is_hazard': False, 'top_classes': [], 'detected_hazard': None, 'confidence': 0.0}

        inp = self.extract_yamnet_spectrogram(waveform_16k)
        scores = self.session.run(None, {'audio': inp})[0][0]

        # Top K general predictions
        top_indices = np.argsort(scores)[::-1][:top_k]
        top_classes = [(self.class_names[i], float(scores[i])) for i in top_indices]

        # Check hazard classes
        detected_hazard = None
        max_hazard_score = 0.0

        for h_idx, h_name in self.hazard_indices:
            score = float(scores[h_idx])
            if score > max_hazard_score:
                max_hazard_score = score
                detected_hazard = h_name

        # Hazard threshold (e.g. > 0.15 score on AudioSet multi-label classification)
        is_hazard = max_hazard_score >= 0.15

        return {
            'is_hazard': is_hazard,
            'detected_hazard': detected_hazard if is_hazard else None,
            'confidence': round(max_hazard_score, 2),
            'top_classes': top_classes
        }
