"""Offline checks. Run from the repository root with python -m unittest discover -s tests -v."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf
from fastapi import HTTPException
from pydantic import ValidationError

with patch.dict(os.environ, {"DHAS_PORT": ""}):
    import app
from core.dsp_engine import DirectionOfArrivalEstimator, SpatialBeamformer
from core.speaker_engine import SpeakerDiarizationEngine


class SpatialTests(unittest.TestCase):
    def test_demo_generator(self):
        from core.generate_demo import generate_demo
        with TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "test.wav"
            generate_demo(path)
            audio, sr = sf.read(path)
            self.assertEqual((sr, audio.shape), (16000, (96000, 4)))
            self.assertGreater(np.std(audio), .01)


    def test_right_and_left_steering(self):
        # Right-front and right-rear receive a right-hand source about 8 samples earlier.
        source = np.random.default_rng(8).normal(size=16000)
        for side, target in [(1, 90), (-1, 270)]:
            with self.subTest(target=target):
                audio = np.column_stack([np.roll(source, side * d) for d in (-4, -4, 4, 4)])
                angle, _ = DirectionOfArrivalEstimator(app.MIC_COORDS).estimate_azimuth(audio[:640])
                self.assertAlmostEqual(angle, target, delta=5)
                beam = SpatialBeamformer(app.MIC_COORDS)
                on = beam.beamform(audio, angle)
                off = beam.beamform(audio, (angle + 180) % 360)
                self.assertGreater(np.corrcoef(source, on)[0, 1], 0.95)
                self.assertGreater(np.std(on), np.std(off))

    def test_near_zero_is_one_direction(self):
        frames = [dict(time_ms=20*i, azimuth=359 if i % 2 else 1, confidence=2, energy_db=-20)
                  for i in range(40)]
        speakers = SpeakerDiarizationEngine().cluster_speakers(frames)
        self.assertEqual(len(speakers), 1)
        angle = speakers[0]["azimuth"]
        self.assertLess(min(angle, 360-angle), 3)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.wav = self.folder / "input.wav"
        self.model = Mock()
        self.model.classify.return_value = {"is_hazard": False}
        mock_app = patch.multiple(app, PROCESSED_DIR=temp.name, UPLOAD_DIR=temp.name,
                                  session_state=app.session_state.copy(), haptic_controller=Mock(),
                                  get_classifier=lambda: self.model)
        mock_app.start()
        self.addCleanup(mock_app.stop)

    def analyze(self, audio, rate=16000):
        sf.write(self.wav, audio, rate)
        return app.process_audio_file(str(self.wav), self.wav.name)

    def test_stereo_silence(self):
        result = self.analyze(np.zeros((22050, 2)), 44100)
        self.assertEqual((result["sample_rate"], result["input_channels"]), (16000, 2))
        self.assertTrue(result["simulated_direction"])
        self.assertEqual(result["speakers"], [])
        self.assertEqual(result["danger_events"], [])
        self.assertEqual(sf.info(self.folder / "original_mono.wav").frames, 8000)

    def test_reject_short_or_incompatible_inputs(self):
        for audio in [np.zeros(4), np.zeros((8000, 3))]:
            with self.assertRaises(HTTPException) as cm:
                self.analyze(audio)
            self.assertEqual(cm.exception.status_code, 422)

    def test_no_cross_channel_history_or_instant_trigger(self):
        tone = .25 * np.sin(2 * np.pi * 3100 * np.arange(16000) / 16000)
        result = self.analyze(np.tile(tone[:, None], (1, 4)))
        self.assertFalse(result["simulated_direction"])
        self.assertEqual(len(result["danger_events"]), 1)
        event = result["danger_events"][0]
        self.assertGreaterEqual(event["time_ms"], 40)
        self.assertIn("Alarm", event["type"])
        self.assertFalse(event["yamnet"]["is_hazard"])
        self.model.classify.assert_called_once()
        self.assertEqual(len(self.model.classify.call_args.args[0]), 15600)
        app.haptic_controller.trigger_haptic.assert_not_called()

    def test_sample_and_mixer(self):
        self.model.classify.return_value = None
        result = app.load_sample()
        self.assertEqual(result["channels"], 4)
        self.assertTrue(result["speakers"])
        self.assertTrue(any(3500 <= e["time_ms"] <= 4300 for e in result["danger_events"]))
        sp = result["speakers"][0]
        def mix(volume):
            item = app.MixSpeakerItem(speaker_id=sp["speaker_id"], azimuth=sp["azimuth"], volume=volume)
            app.mix_speakers_selective(app.MultiSpeakerMixRequest(speakers=[item]))
            return sf.read(self.folder / "selective_speaker_mix.wav")[0]
        full = mix(1)
        self.assertGreater(np.std(full), 0.001)
        np.testing.assert_allclose(mix(.25), full * .25, atol=1/32768)
        app.haptic_controller.play_audio_to_headset.return_value = True
        self.assertEqual(app.play_audio_to_headset()["file"], "selective_speaker_mix.wav")
        np.testing.assert_allclose(mix(0), 0)
        with self.assertRaises(ValidationError):
            mix(1.1)
        self.analyze(np.zeros(8000))
        with self.assertRaises(HTTPException):
            mix(1)


if __name__ == "__main__":
    unittest.main()
