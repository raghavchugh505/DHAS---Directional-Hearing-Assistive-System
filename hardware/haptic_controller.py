import time
import threading
import numpy as np
from typing import Optional, Dict, Any, Callable, List

class DangerAcousticDetector:
    """
    Spectral rules with optional model annotations for DHAS recordings.
    
    Filters out benign acoustic events (claps, door slams, speech, thumps)
    by analyzing spectral purity, frequency band concentration, and temporal duration.
    
    Detects:
    1. Emergency Vehicle Sirens (600 Hz - 1500 Hz frequency modulation)
    2. Fire / Smoke Alarms (2800 Hz - 3400 Hz ISO narrowband tone)
    3. Vehicle Horns (350 Hz - 700 Hz sustained dual-tone blast)
    """

    def __init__(self, sample_rate: int = 16000, min_db: float = -38.0, cooldown_sec: float = 0.8, use_yamnet: bool = True):
        self.sample_rate = sample_rate
        self.min_db = min_db
        self.cooldown_sec = cooldown_sec
        self.last_trigger_time = 0.0

        # Temporal history tracking (tracks recent 40ms frames to verify duration)
        self.history_frames = 6  # 140 ms span with 40 ms frames and 20 ms hops
        self.recent_peaks = []
        self.recent_tonal_ratios = []
        self.recent_dbs = []

        # Google YAMNet Deep Learning Classifier
        self.yamnet = None
        if use_yamnet:
            try:
                from hardware.yamnet_detector import YAMNetAudioClassifier
                self.yamnet = YAMNetAudioClassifier()
            except Exception:
                self.yamnet = None

    def compute_spectral_features(self, frame: np.ndarray):
        """Compute FFT, peak frequency, spectral flatness, and tonal concentration."""
        n = len(frame)
        # Apply Hanning window to prevent spectral leakage
        windowed = frame * np.hanning(n)
        fft_mag = np.abs(np.fft.rfft(windowed))
        freqs = np.fft.rfftfreq(n, 1.0 / self.sample_rate)

        total_energy = float(np.sum(fft_mag)) + 1e-9
        
        # Peak frequency (exclude DC / sub-bass < 150 Hz so hum never masks sirens or alarms)
        valid_indices = np.where(freqs >= 150.0)[0]
        if len(valid_indices) > 0:
            peak_bin = valid_indices[np.argmax(fft_mag[valid_indices])]
            peak_freq = float(freqs[peak_bin])
        else:
            peak_bin = np.argmax(fft_mag)
            peak_freq = float(freqs[peak_bin])
        
        # Tonal ratio (percentage of energy in top 3 frequency bins)
        sorted_mags = np.sort(fft_mag)[::-1]
        top3_energy = float(np.sum(sorted_mags[:3]))
        tonal_ratio = top3_energy / total_energy  # 0.0 = white noise/clap, >0.30 = pure tone/siren

        # Spectral Flatness (Wiener entropy): ratio of geometric mean to arithmetic mean
        safe_mag = fft_mag + 1e-12
        geom_mean = np.exp(np.mean(np.log(safe_mag)))
        arith_mean = np.mean(safe_mag)
        spectral_flatness = float(geom_mean / (arith_mean + 1e-12))

        # Band energy distributions
        voice_fund_band = np.sum(fft_mag[(freqs >= 90) & (freqs <= 360)]) / total_energy
        siren_band = np.sum(fft_mag[(freqs >= 550) & (freqs <= 2200)]) / total_energy
        alarm_band = np.sum(fft_mag[(freqs >= 2700) & (freqs <= 3600)]) / total_energy
        horn_band  = np.sum(fft_mag[(freqs >= 350) & (freqs <= 750)]) / total_energy
        sub_bass_band = np.sum(fft_mag[freqs < 200]) / total_energy
        mid_high_band = np.sum(fft_mag[freqs >= 600]) / total_energy

        return {
            'peak_freq': peak_freq,
            'tonal_ratio': tonal_ratio,
            'spectral_flatness': spectral_flatness,
            'voice_fund_band': float(voice_fund_band),
            'siren_band': float(siren_band),
            'alarm_band': float(alarm_band),
            'horn_band': float(horn_band),
            'sub_bass_band': float(sub_bass_band),
            'mid_high_band': float(mid_high_band)
        }

    def analyze_frame(self, audio_mono: np.ndarray) -> Dict[str, Any]:
        now = time.time()
        peak_amp = float(np.max(np.abs(audio_mono))) + 1e-9
        rms = float(np.sqrt(np.mean(audio_mono ** 2))) + 1e-9
        db = float(20.0 * np.log10(rms))
        crest_factor = peak_amp / rms

        # 1. Energy gate: If too quiet, record background and return safe
        if db < self.min_db:
            self.recent_dbs.append(db)
            self.recent_peaks.append(0.0)
            self.recent_tonal_ratios.append(0.0)
            if len(self.recent_dbs) > self.history_frames:
                self.recent_dbs.pop(0)
                self.recent_peaks.pop(0)
                self.recent_tonal_ratios.pop(0)
            return {
                'is_danger': False,
                'event_type': None,
                'confidence': 0.0,
                'db': round(db, 1),
                'peak_amplitude': round(peak_amp, 3),
                'crest_factor': round(crest_factor, 2),
                'peak_freq_hz': 0.0,
                'timestamp': now
            }

        # 2. Extract Spectral Signatures
        feats = self.compute_spectral_features(audio_mono)
        peak_freq = feats['peak_freq']
        tonal_ratio = feats['tonal_ratio']
        flatness = feats['spectral_flatness']

        # Update sliding history
        self.recent_dbs.append(db)
        self.recent_peaks.append(peak_freq)
        self.recent_tonal_ratios.append(tonal_ratio)
        if len(self.recent_dbs) > self.history_frames:
            self.recent_dbs.pop(0)
            self.recent_peaks.pop(0)
            self.recent_tonal_ratios.pop(0)

        is_danger = False
        event_type = None
        confidence = 0.0

        # Check sustained duration: how many of the last N frames were loud & tonal?
        # Three qualifying frames out of six, including the current history slot.
        sustained_tonal_count = sum(1 for t, d in zip(self.recent_tonal_ratios, self.recent_dbs) if t > 0.15 and d > self.min_db)
        is_sustained = sustained_tonal_count >= 3

        # -------------------------------------------------------------
        # CLASSIFIER 1: Fire / Smoke Detector (2.7 kHz - 3.6 kHz ISO Tone)
        # -------------------------------------------------------------
        if (2700 <= peak_freq <= 3600) and db > -36.0 and feats['alarm_band'] > 0.35 and tonal_ratio > 0.25 and feats['sub_bass_band'] < 0.10 and is_sustained:
            is_danger = True
            event_type = 'Smoke / Fire Alarm (3.1 kHz Tone)'
            confidence = min(0.99, feats['alarm_band'] * 1.5 + (1.0 - flatness) * 0.4)

        # -------------------------------------------------------------
        # CLASSIFIER 2: Emergency Vehicle Siren (550 Hz - 4800 Hz Wail/Yelp)
        # Real room sirens have electronic tonal wails in mid/high bands with virtually ZERO vocal fundamental.
        # Human speech is rejected because speech fundamental F0 (90-360 Hz) and sub-bass (>25%) dominate.
        # -------------------------------------------------------------
        elif (550 <= peak_freq <= 4800) and db > -38.0 and (feats['siren_band'] >= 0.18 or feats['mid_high_band'] >= 0.50) and feats['voice_fund_band'] < 0.06 and feats['sub_bass_band'] < 0.25 and tonal_ratio >= 0.16 and is_sustained:
            is_danger = True
            event_type = 'Emergency Siren (Modulated Wail/Yelp)'
            confidence = 0.96

        # -------------------------------------------------------------
        # CLASSIFIER 3: Vehicle Horn Blast (350 Hz - 750 Hz Blast)
        # A car horn is a loud sustained blast (> -24 dBFS) with low vocal fundamental.
        # -------------------------------------------------------------
        elif (350 <= peak_freq <= 750) and db > -24.0 and feats['horn_band'] > 0.45 and tonal_ratio > 0.30 and feats['sub_bass_band'] < 0.18 and feats['voice_fund_band'] < 0.15 and is_sustained:
            is_danger = True
            event_type = 'Vehicle Horn Blast'
            confidence = 0.94

        if is_danger:
            self.last_trigger_time = now

        yamnet_res = None
        if is_danger and self.yamnet and self.yamnet.is_available:
            try:
                yamnet_res = self.yamnet.classify(audio_mono)
            except Exception:
                pass

        return {
            'is_danger': is_danger,
            'event_type': event_type,
            'confidence': round(confidence, 2),
            'db': round(db, 1),
            'peak_amplitude': round(peak_amp, 3),
            'crest_factor': round(crest_factor, 2),
            'peak_freq_hz': round(peak_freq, 1),
            'tonal_ratio': round(tonal_ratio, 3),
            'spectral_flatness': round(flatness, 3),
            'yamnet': yamnet_res,
            'timestamp': now
        }


class HapticAlertController:
    MIN_TRIGGER_INTERVAL = 0.5
    REOPEN_INTERVAL = 2.0

    def __init__(self, port: Optional[str] = None, baudrate: int = 2000000):
        self.port = port
        self.baudrate = baudrate
        self.serial_conn = None
        self.listeners = []
        self._serial_lock = threading.Lock()
        self._stop_timer = None
        self._last_serial_write = 0.0
        self._last_reopen_attempt = 0.0

        if self.port:
            try:
                self.serial_conn = self._open_port()
                print(f"Connected to Haptic Hardware on {self.port}")
            except Exception as e:
                print(f"Could not connect to serial port {self.port}: {e}. Will retry on each alert.")

    def register_callback(self, callback: Callable[[Dict[str, Any]], None]):
        self.listeners.append(callback)

    def _open_port(self):
        if not self.port:
            raise RuntimeError("Headset disabled. Set DHAS_PORT to select a device.")
        import serial
        conn = serial.Serial()
        conn.port = self.port
        conn.baudrate = self.baudrate
        conn.timeout = 0.1
        conn.dtr = False
        conn.rts = False
        conn.open()
        try:
            conn.set_buffer_size(rx_size=1048576, tx_size=65536)
        except Exception:
            pass
        return conn

    def _drop_port(self):
        try:
            if self.serial_conn:
                self.serial_conn.close()
        except Exception:
            pass
        self.serial_conn = None

    def _write(self, text: str) -> bool:
        """Write to the board, reopening the port once if the handle went stale.

        Windows hands the port to whoever grabs it when an ESP32-S3 re-enumerates,
        so serial_conn.is_open can still report True long after writes start
        failing with Access is denied."""
        with self._serial_lock:
            for attempt in (0, 1):
                if self.serial_conn is None:
                    now = time.time()
                    if now - self._last_reopen_attempt < self.REOPEN_INTERVAL:
                        return False
                    self._last_reopen_attempt = now
                    try:
                        self.serial_conn = self._open_port()
                        print(f"Haptic serial reconnected on {self.port}")
                    except Exception:
                        return False
                try:
                    self.serial_conn.write(text.encode('utf-8'))
                    self.serial_conn.flush()
                    return True
                except Exception as e:
                    self._drop_port()
                    if attempt:
                        print(f"Serial write failed, port unavailable: {e}")
            return False

    def _schedule_stop(self, duration_ms: int):
        """The ESP32-S3 USB-CDC layer re-runs a buffered command hundreds of times,
        so one alert would otherwise buzz forever. An explicit STOP ends it and is
        itself not repeated."""
        if self._stop_timer is not None:
            self._stop_timer.cancel()
        delay = min(max(duration_ms, 150), 1200) / 1000.0
        self._stop_timer = threading.Timer(delay, self._send_stop)
        self._stop_timer.daemon = True
        self._stop_timer.start()

    def _send_stop(self):
        try:
            self._write("STOP\n")
        except Exception:
            pass

    def trigger_haptic(self, intensity: int = 255, duration_ms: int = 350, pattern: str = 'PULSE_SER', display_msg: str = 'DANGER LOUD NOISE'):
        alert_payload = {
            'type': 'HAPTIC_TRIGGER',
            'serial_written': False,
            'intensity': intensity,
            'duration_ms': duration_ms,
            'pattern': pattern,
            'message': display_msg,
            'time': time.time()
        }

        if self.port:
            now = time.time()
            if now - self._last_serial_write >= self.MIN_TRIGGER_INTERVAL:
                self._last_serial_write = now
                if self._write(f"HAPTIC:{intensity}:{duration_ms}:{pattern}\n"):
                    alert_payload["serial_written"] = True
                    self._schedule_stop(duration_ms)

        for cb in self.listeners:
            try:
                cb(alert_payload)
            except Exception:
                pass

        return alert_payload

    def play_chime(self) -> bool:
        """Trigger the hardware confirmation chime on the headset speakers."""
        with self._serial_lock:
            if not self.serial_conn:
                try:
                    self.serial_conn = self._open_port()
                except Exception:
                    return False
            try:
                self.serial_conn.reset_input_buffer()
                self.serial_conn.reset_output_buffer()
                self.serial_conn.write(b"\nCHIME\n")
                self.serial_conn.flush()
                t0 = time.time()
                while time.time() - t0 < 3.0:
                    if self.serial_conn.in_waiting > 0:
                        l = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                        if "CHIME_DONE" in l:
                            return True
                    time.sleep(0.02)
                return True
            except Exception as e:
                print(f"Error triggering chime: {e}")
                self._drop_port()
                return False

    def play_audio_to_headset(
        self, 
        audio_data: np.ndarray, 
        sample_rate: int = 16000,
        danger_cues_ms: Optional[List[int]] = None
    ) -> bool:
        """Stream audio. The bundled firmware ignores optional cue timestamps."""
        with self._serial_lock:
            if not self.serial_conn:
                try:
                    self.serial_conn = self._open_port()
                except Exception:
                    return False
            try:
                # Convert to mono
                if len(audio_data.shape) > 1 and audio_data.shape[1] > 1:
                    mono = np.mean(audio_data, axis=1)
                else:
                    mono = audio_data.squeeze()

                # Scale float to safe int16 headroom for MAX98357A speaker amp (prevents speaker clipping)
                if mono.dtype != np.int16:
                    peak = np.max(np.abs(mono)) + 1e-9
                    scaled = (mono / max(1.0, peak) * 18000.0).astype(np.int16)
                else:
                    scaled = mono

                # Support up to 35.0s of headset playback
                max_samples = int(sample_rate * 35.0)
                if len(scaled) > max_samples:
                    scaled = scaled[:max_samples]

                # Interleave to stereo (Left + Right identical)
                stereo = np.empty((len(scaled) * 2,), dtype=np.int16)
                stereo[0::2] = scaled
                stereo[1::2] = scaled
                raw_bytes = stereo.tobytes()

                # Format PLAY header with optional synchronized danger cue timestamps
                play_header = f"PLAY:{len(raw_bytes)}"
                if danger_cues_ms:
                    valid_cues = sorted(list(set([int(c) for c in danger_cues_ms if c > 0])))
                    if valid_cues:
                        play_header += ":" + ",".join(str(c) for c in valid_cues)

                # Clean buffer and send PLAY header
                self.serial_conn.reset_input_buffer()
                self.serial_conn.reset_output_buffer()
                time.sleep(0.05)
                self.serial_conn.write(f"\n{play_header}\n".encode('utf-8'))
                self.serial_conn.flush()

                # Wait for PLAY_READY (up to 3.5s)
                ready = False
                t0 = time.time()
                while time.time() - t0 < 3.5:
                    if self.serial_conn.in_waiting > 0:
                        line = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                        if "PLAY_READY" in line:
                            ready = True
                            break
                    time.sleep(0.01)

                if not ready:
                    self.serial_conn.write(b"\nCANCEL\n")
                    self.serial_conn.flush()
                    return False

                # Stream via flow-controlled REQ chunks (prevents buffer overrun for 10s-30s playback)
                offset = 0
                total_bytes = len(raw_bytes)
                t_stream = time.time()
                max_play_time = (total_bytes / 64000.0) + 6.0

                while offset < total_bytes and (time.time() - t_stream < max_play_time):
                    if self.serial_conn.in_waiting > 0:
                        line = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                        if line.startswith("REQ:"):
                            try:
                                to_send = int(line.split(":")[1])
                            except Exception:
                                to_send = min(1024, total_bytes - offset)
                            chunk = raw_bytes[offset:offset + to_send]
                            self.serial_conn.write(chunk)
                            self.serial_conn.flush()
                            offset += len(chunk)
                            t_stream = time.time()
                        elif "PLAY_DONE" in line:
                            break
                    else:
                        time.sleep(0.001)

                # Wait for final PLAY_DONE marker
                t_done = time.time()
                while time.time() - t_done < 2.5:
                    if self.serial_conn.in_waiting > 0:
                        l = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                        if "PLAY_DONE" in l:
                            break
                    time.sleep(0.02)

                return offset >= (total_bytes * 0.95)
            except Exception as e:
                print(f"Error streaming audio to headset: {e}")
                self._drop_port()
                return False

    def record_from_headset(self, duration_sec: float = 30.0) -> Optional[np.ndarray]:
        """Record 4-channel audio from the 4 INMP441 headset microphones."""
        with self._serial_lock:
            if not self.serial_conn:
                try:
                    self.serial_conn = self._open_port()
                except Exception:
                    return None
            try:
                duration_ms = int(duration_sec * 1000)
                self.serial_conn.reset_input_buffer()
                self.serial_conn.reset_output_buffer()
                time.sleep(0.05)
                self.serial_conn.write(f"\nRECORD:{duration_ms}\n".encode('utf-8'))
                self.serial_conn.flush()

                # Wait for REC_START:<num_bytes>
                line = ""
                t0 = time.time()
                while time.time() - t0 < 4.0:
                    if self.serial_conn.in_waiting > 0:
                        l = self.serial_conn.readline().decode('utf-8', errors='ignore').strip()
                        if "REC_START:" in l:
                            line = l
                            break
                    time.sleep(0.005)

                if "REC_START:" not in line:
                    print(f"Failed to receive REC_START, got: '{line}'")
                    return None

                total_bytes = int(line[line.find("REC_START:") + 10:].strip())
                raw_data = bytearray()
                start_t = time.time()
                # Generous transfer timeout covering both recording duration and serial streaming
                transfer_timeout = (total_bytes / 120000.0) + duration_sec + 8.0

                while len(raw_data) < (total_bytes + 16) and (time.time() - start_t < transfer_timeout):
                    avail = self.serial_conn.in_waiting
                    if avail > 0:
                        raw_data.extend(self.serial_conn.read(avail))
                        end_idx = raw_data.find(b"\nREC_END")
                        if end_idx != -1:
                            raw_data = raw_data[:end_idx]
                            break
                    else:
                        time.sleep(0.002)

                # Strip trailing REC_END if boundary split it, and trim to exact expected length
                end_idx = raw_data.find(b"\nREC_END")
                if end_idx != -1:
                    raw_data = raw_data[:end_idx]
                if len(raw_data) > total_bytes:
                    raw_data = raw_data[:total_bytes]

                # Drain any leftover serial marker bytes
                time.sleep(0.02)
                while self.serial_conn.in_waiting > 0:
                    self.serial_conn.read(self.serial_conn.in_waiting)
                    time.sleep(0.005)

                # Ensure raw_data length is an exact multiple of 8 (4 channels * 2 bytes per int16 sample)
                clean_len = (len(raw_data) // 8) * 8
                min_expected_bytes = int(total_bytes * 0.5)
                if clean_len < min_expected_bytes:
                    print(f"Incomplete recording: received {clean_len}/{total_bytes} bytes.")
                    return None

                samples = np.frombuffer(raw_data[:clean_len], dtype=np.int16)
                n_frames = clean_len // 8
                quad = samples.reshape((n_frames, 4)).astype(np.float32)
                quad /= 32768.0
                return quad
            except Exception as e:
                print(f"Error recording from headset: {e}")
                self._drop_port()
                return None
