import os
import logging
from functools import lru_cache
import re
import time
import asyncio
from typing import Optional, List, Dict
import numpy as np
import soundfile as sf

from fastapi import FastAPI, UploadFile, File, Form, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core.dsp_engine import VoiceActivityDetector, DirectionOfArrivalEstimator, SpatialBeamformer
from core.speaker_engine import SpeakerDiarizationEngine
from core.mfcc_analyzer import MFCCSpeakerProfiler
from core.speech_denoiser import SpeechNoiseSeparator
from hardware.haptic_controller import DangerAcousticDetector, HapticAlertController

app = FastAPI(title="DHAS - Directional Hearing Assistive System")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DATA_DIR = os.path.join(BASE_DIR, "data")
PROCESSED_DIR = os.path.join(DATA_DIR, "processed")
SAMPLE_AUDIO_DIR = os.path.join(DATA_DIR, "sample_audio")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
os.makedirs(PROCESSED_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_AUDIO_EXT = {".wav", ".mp3", ".mp4", ".flac", ".m4a", ".ogg", ".aac"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def safe_filename(raw: Optional[str]) -> str:
    """Reduce a client-supplied name to a bare filename that cannot escape its directory."""
    candidate = (raw or "").replace("\\", "/").split("/")[-1].strip()
    if not candidate or candidate in {".", ".."} or ":" in candidate:
        raise HTTPException(status_code=400, detail="Invalid filename")
    return candidate

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Headset Earcup array coordinates (Schematic v6: 168mm inter-aural, 52mm front-rear)
MIC_COORDS = np.array([
    [+0.084, +0.026],  # Ch 0: Right Cup Front
    [+0.084, -0.026],  # Ch 1: Right Cup Rear
    [-0.084, +0.026],  # Ch 2: Left Cup Front
    [-0.084, -0.026]   # Ch 3: Left Cup Rear
])

# Opening a serial port can reset the board. Only connect to an explicitly selected headset.
esp_port = os.environ.get("DHAS_PORT", "").strip() or None
haptic_controller = HapticAlertController(port=esp_port)
active_websockets: List[WebSocket] = []

def broadcast_haptic(payload: dict):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.create_task(broadcast_message(payload))
        else:
            loop.run_until_complete(broadcast_message(payload))
    except Exception:
        pass

haptic_controller.register_callback(broadcast_haptic)

async def broadcast_message(msg: dict):
    disconnected = []
    for ws in active_websockets:
        try:
            await ws.send_json(msg)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        if ws in active_websockets:
            active_websockets.remove(ws)

# Session state cache
session_state = {
    "current_file": None,
    "sample_rate": 16000,
    "duration_sec": 0.0,
    "channels": 0,
    "vad_frames": [],
    "doa_history": [],
    "detected_speakers": [],
    "danger_events": [],
    "mfcc_profiles": {},
    "multi_channel_data": None
}

@app.get("/")
def get_dashboard():
    index_path = os.path.join(STATIC_DIR, "index.html")
    return FileResponse(index_path)

@app.get("/api/headset/status")
def headset_status():
    return {"configured": bool(haptic_controller.port)}


@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_websockets.append(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({"type": "PONG", "time": time.time()})
    except WebSocketDisconnect:
        if websocket in active_websockets:
            active_websockets.remove(websocket)

def load_audio_universal(filepath: str, target_sr: int = 16000):
    """Return mono or multichannel samples at the processing rate, retaining channel order."""
    from math import gcd
    from scipy.signal import resample_poly

    try:
        data, sr = sf.read(filepath, dtype="float32", always_2d=True)
    except sf.LibsndfileError:
        import av
        try:
            with av.open(filepath) as container:
                if not container.streams.audio:
                    raise HTTPException(422, "No audio track found")
                stream = container.streams.audio[0]
                resampler = av.AudioResampler(format="fltp", rate=target_sr)
                chunks = [out.to_ndarray().T for frame in container.decode(stream)
                          for out in resampler.resample(frame)]
                chunks.extend(out.to_ndarray().T for out in resampler.resample(None))
                data = np.concatenate(chunks)
                sr = target_sr
        except (av.error.FFmpegError, ValueError) as exc:
            raise HTTPException(422, "Cannot decode audio track") from exc

    if len(data) < sr * 0.25 or not np.isfinite(data).all():
        raise HTTPException(422, "Use finite audio samples at least 0.25 seconds long")
    if data.shape[1] not in (1, 2, 4):
        raise HTTPException(422, "Use a mono, stereo or four-channel recording")
    if sr != target_sr:
        factor = gcd(sr, target_sr)
        data = resample_poly(data, target_sr // factor, sr // factor, axis=0)
    return data, target_sr


@app.get("/api/load_sample")
def load_sample():
    sample_file = os.path.join(SAMPLE_AUDIO_DIR, "simulated_4speaker_scene.wav")
    if not os.path.exists(sample_file):
        sample_file = os.path.join(SAMPLE_AUDIO_DIR, "simulated_cocktail_party_4ch.wav")
    return process_audio_file(sample_file, filename=os.path.basename(sample_file))

@app.post("/api/upload_audio")
def upload_audio(file: UploadFile = File(...)):
    safe_name = safe_filename(file.filename)
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ALLOWED_AUDIO_EXT:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext or 'none'}")

    dest_path = os.path.join(UPLOAD_DIR, safe_name)
    written = 0
    with open(dest_path, "wb") as buffer:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_UPLOAD_BYTES:
                buffer.close()
                os.remove(dest_path)
                raise HTTPException(status_code=413, detail="File too large (max 25 MB)")
            buffer.write(chunk)

    return process_audio_file(dest_path, filename=safe_name)

def speech_agc_normalize(audio_arr: np.ndarray, target_rms: float = 0.14, max_gain: float = 6.0) -> np.ndarray:
    """Clean linear AGC with headroom to preserve natural human voice dynamics with zero distortion or clipping."""
    rms = float(np.sqrt(np.mean(audio_arr.astype(np.float64)**2))) + 1e-9
    if rms < 1e-4:
        return audio_arr.astype(np.float32)
    gain = min(target_rms / rms, max_gain)
    scaled = audio_arr * gain
    pk = float(np.max(np.abs(scaled)))
    if pk > 0.92:
        scaled = (scaled / pk) * 0.92
    return scaled.astype(np.float32)

@lru_cache(maxsize=1)
def get_classifier():
    try:
        from hardware.yamnet_detector import YAMNetAudioClassifier
        model = YAMNetAudioClassifier()
        return model if model.is_available else None
    except Exception:
        logging.exception("YAMNet unavailable, continuing with spectral rules")
        return None


def process_audio_file(filepath: str, filename: str, trigger_hardware_haptic: bool = False):
    data, sr = load_audio_universal(filepath, target_sr=16000)
    
    input_channels = data.shape[1]
    if input_channels != 4:
        # Ordinary audio cannot recover the four headset arrival times.
        mono = data.mean(axis=1)
        n_mics = 4
        multi_ch = np.zeros((len(mono), n_mics), dtype=np.float32)
        c = 343.0
        theta = np.deg2rad(45.0)
        dir_vec = np.array([np.sin(theta), np.cos(theta)])
        for ch in range(n_mics):
            delay = -np.dot(MIC_COORDS[ch, :2], dir_vec) / c
            delay_samples = int(np.round(delay * sr))
            shifted = np.roll(mono, delay_samples)
            if delay_samples > 0:
                shifted[:delay_samples] = 0
            elif delay_samples < 0:
                shifted[delay_samples:] = 0
            multi_ch[:, ch] = shifted
        data = multi_ch

    # Clean high-pass filter across all 4 channels (4th order Butterworth at 100 Hz)
    from scipy.signal import butter, sosfilt
    sos_hp = butter(4, 100, 'hp', fs=sr, output='sos')
    n_samples, n_channels = data.shape

    clean_data = np.zeros_like(data, dtype=np.float32)
    for ch in range(n_channels):
        filtered = sosfilt(sos_hp, data[:, ch].astype(np.float32))
        settle_len = min(int(sr * 0.05), len(filtered) - 1)
        if settle_len > 0:
            filtered[:settle_len] = filtered[settle_len]
        clean_data[:, ch] = filtered

    data = clean_data - np.mean(clean_data, axis=0, keepdims=True)
    duration = n_samples / sr

    session_state["current_file"] = filename
    session_state["sample_rate"] = sr
    session_state["duration_sec"] = duration
    session_state["channels"] = n_channels
    session_state["multi_channel_data"] = data

    vad = VoiceActivityDetector(sample_rate=sr, energy_thresh=0.0002)
    doa = DirectionOfArrivalEstimator(MIC_COORDS, sample_rate=sr)
    diarizer = SpeakerDiarizationEngine()
    # Each microphone advances its own temporal window once per hop.
    detectors = [DangerAcousticDetector(sample_rate=sr, use_yamnet=False)
                 for _ in range(n_channels)]
    classifier = get_classifier()
    mfcc_profiler = MFCCSpeakerProfiler(sample_rate=sr)
    denoiser = SpeechNoiseSeparator(sample_rate=sr)

    # Dual-earcup signals so head shadowing never hides a speaker sitting on the opposite ear
    right_vad_sig = (data[:, 0] + data[:, 1]) * 0.5 if n_channels >= 2 else data[:, 0]
    left_vad_sig = (data[:, 2] + data[:, 3]) * 0.5 if n_channels >= 4 else right_vad_sig

    frame_len = int(sr * 0.04)
    hop_len = int(sr * 0.02)

    speech_segments = []
    danger_events = []
    vad_timeline = []
    doa_timeline = []
    vad_sample_mask = np.zeros(n_samples, dtype=bool)
    danger_mask = np.zeros(n_samples, dtype=bool)
    last_danger_log_ms = -9999

    downsample_rate = 2
    step_count = 0

    for i in range(0, n_samples - frame_len + 1, hop_len):
        frame = data[i:i+frame_len]
        time_ms = int((i / sr) * 1000)
        step_count += 1

        # Evaluate active loudness and flatness on the louder earcup for this frame
        r_frame = right_vad_sig[i:i+frame_len]
        l_frame = left_vad_sig[i:i+frame_len]
        r_rms = float(np.mean(r_frame ** 2))
        l_rms = float(np.mean(l_frame ** 2))
        active_frame = r_frame if r_rms >= l_rms else l_frame

        energy_db = float(20 * np.log10(np.sqrt(max(r_rms, l_rms)) + 1e-9))
        flatness = vad.compute_spectral_flatness(active_frame)

        results = [detector.analyze_frame(frame[:, ch])
                   for ch, detector in enumerate(detectors)]
        source_ch = max(range(n_channels), key=lambda ch: (results[ch]["is_danger"], results[ch]["db"]))
        d_res = results[source_ch]

        if d_res["is_danger"]:
            danger_mask[i:i+frame_len] = True
            if time_ms - last_danger_log_ms >= 1500:
                last_danger_log_ms = time_ms
                sec_val = time_ms / 1000.0
                mins = int(sec_val // 60)
                secs = sec_val % 60
                ts_clock = f"{mins:02d}:{secs:05.2f}"
                ts_disp = f"{mins:02d}:{secs:04.1f} ({sec_val:.1f}s)"
                # Optional context for review. Only the spectral rules decide the event.
                annotation = None
                if classifier is not None:
                    start = max(0, min(i - 7800, n_samples - 15600))
                    try:
                        annotation = classifier.classify(data[start:start + 15600, source_ch])
                    except Exception:
                        logging.exception("YAMNet inference failed")
                danger_events.append({
                    "yamnet": annotation,
                    "time_ms": time_ms,
                    "time_sec": round(sec_val, 2),
                    "timestamp_str": ts_clock,
                    "time_formatted": ts_disp,
                    "type": d_res["event_type"],
                    "db": round(d_res["db"], 1),
                    "crest_factor": round(d_res["crest_factor"], 2),
                    "peak_freq_hz": round(d_res.get("peak_freq_hz", 0.0), 1),
                    "severity": "CRITICAL" if d_res["db"] > -28.0 else "WARNING"
                })
            # Dashboard inputs leave this off. Browser playback requests cues separately.
            if trigger_hardware_haptic:
                haptic_controller.trigger_haptic(
                    intensity=255,
                    duration_ms=400,
                    pattern="EMERGENCY_DOUBLE_PULSE",
                    display_msg=f"ALERT: {d_res['event_type']} ({d_res['db']} dB)"
                )
            # Treat candidate frames as non-speech for this demonstration.
            is_sp = False
            prob = 0.0
        else:
            # 2. Dual-Ear Voice Activity Detection (VAD) so both left and right speakers are captured
            is_sp_r, prob_r = vad.is_speech(r_frame)
            is_sp_l, prob_l = vad.is_speech(l_frame)
            is_sp = bool(is_sp_r or is_sp_l)
            prob = max(prob_r, prob_l)

        if is_sp and not d_res["is_danger"]:
            vad_sample_mask[i:i+frame_len] = True

        if step_count % downsample_rate == 0:
            vad_timeline.append({
                "time_ms": time_ms,
                "is_speech": is_sp,
                "prob": round(prob, 2),
                "energy_db": round(energy_db, 1),
                "flatness": round(flatness, 3)
            })

        # DoA: evaluate strictly on confirmed human voice (never background noise or sirens)
        if is_sp and not d_res["is_danger"]:
            az, conf = doa.estimate_azimuth(frame)
            if conf >= 1.12:
                speech_segments.append({
                    "time_ms": time_ms,
                    "azimuth": az,
                    "confidence": conf,
                    "energy_db": energy_db
                })
            if step_count % downsample_rate == 0:
                doa_timeline.append({
                    "time_ms": time_ms,
                    "azimuth": round(az, 1),
                    "confidence": round(conf, 2)
                })
        elif (energy_db > -35.0) and (step_count % (downsample_rate * 2) == 0):
            az, conf = doa.estimate_azimuth(frame)
            doa_timeline.append({
                "time_ms": time_ms,
                "azimuth": round(az, 1),
                "confidence": round(conf, 2)
            })

    # Apply 150ms speech hangover (temporal dilation) so complete words and syllables are preserved
    from scipy.ndimage import binary_dilation
    hangover_samples = int(sr * 0.15)
    vad_sample_mask = binary_dilation(vad_sample_mask, structure=np.ones(hangover_samples, dtype=bool))
    # Exclude event windows even after dilation.
    vad_sample_mask[danger_mask] = False

    # Diarize speakers
    clusters = diarizer.cluster_speakers(speech_segments)
    # An empty result is valid. Never invent a speaker from silence or a loud transient.
    session_state["detected_speakers"] = clusters
    session_state["danger_events"] = danger_events
    session_state["vad_frames"] = vad_timeline
    session_state["doa_history"] = doa_timeline

    # Mix all 4 microphones equally and normalize for clean, loud playback
    raw_mono = np.mean(data, axis=1)
    raw_mono = speech_agc_normalize(raw_mono, target_rms=0.18)

    # SEPARATE SPEECH FROM NOISE (Removes Sirens, Horns & Background Drone with Medium Reduction)
    siren_freqs = [float(e["peak_freq_hz"]) for e in danger_events if e.get("peak_freq_hz")]
    clean_speech, noise_only = denoiser.separate_speech_from_noise(raw_mono, vad_sample_mask, siren_freqs=siren_freqs)

    clean_speech = speech_agc_normalize(clean_speech, target_rms=0.18)
    clean_speech_path = os.path.join(PROCESSED_DIR, "clean_separated_speech.wav")
    noise_only_path = os.path.join(PROCESSED_DIR, "separated_noise_only.wav")
    selective_mix_path = os.path.join(PROCESSED_DIR, "selective_speaker_mix.wav")
    sf.write(clean_speech_path, clean_speech, sr)
    sf.write(noise_only_path, noise_only, sr)
    sf.write(selective_mix_path, clean_speech, sr)

    overall_mfcc = mfcc_profiler.extract_full_profile(clean_speech)

    # Pre-extract individual speaker tracks using temporal gating + spatial beamforming
    beamformer = SpatialBeamformer(MIC_COORDS, sample_rate=sr)
    speaker_profiles = {}
    for spk in clusters:
        spk_id = spk["speaker_id"]
        az = spk["azimuth"]
        
        # Spatial beamforming + coherence post-filter
        isolated_spatial = beamformer.beamform(data, az)
        clean_spatial, _ = denoiser.separate_speech_from_noise(isolated_spatial, vad_sample_mask)

        # Apply smooth raised-cosine temporal mask so ONLY this speaker's spoken turns are heard
        spk_mask = np.zeros(len(clean_spatial), dtype=np.float32)
        for (start_ms, end_ms) in spk.get("intervals", []):
            start_s = max(0, int((start_ms / 1000.0) * sr) - int(0.03 * sr))
            end_s = min(len(clean_spatial), int((end_ms / 1000.0) * sr) + int(0.03 * sr))
            spk_mask[start_s:end_s] = 1.0

        if np.any(spk_mask > 0):
            fade_len = max(8, int(sr * 0.025))
            fade_win = np.hanning(fade_len).astype(np.float32)
            fade_win /= np.sum(fade_win)
            spk_mask = np.clip(np.convolve(spk_mask, fade_win, mode='same'), 0.0, 1.0)
            spk_audio = clean_spatial * spk_mask
        else:
            spk_audio = clean_spatial

        if np.max(np.abs(spk_audio)) < 1e-4:
            spk_audio = clean_spatial

        spk_audio = speech_agc_normalize(spk_audio, target_rms=0.18)
        out_filename = f"isolated_speaker_{spk_id.replace(' ', '_')}.wav"
        sf.write(os.path.join(PROCESSED_DIR, out_filename), spk_audio, sr)
        
        prof = mfcc_profiler.extract_full_profile(spk_audio)
        speaker_profiles[spk_id] = prof

    session_state["mfcc_profiles"] = speaker_profiles

    orig_mono_path = os.path.join(PROCESSED_DIR, "original_mono.wav")
    sf.write(orig_mono_path, raw_mono, sr)

    # Separate Left and Right Ear Cup Microphone pairs for direct audio listening & validation
    left_mics = (data[:, 2] + data[:, 3]) / 2.0  # Ch 2: Left Front, Ch 3: Left Rear
    right_mics = (data[:, 0] + data[:, 1]) / 2.0 # Ch 0: Right Front, Ch 1: Right Rear
    left_mics_norm = speech_agc_normalize(left_mics, target_rms=0.18)
    right_mics_norm = speech_agc_normalize(right_mics, target_rms=0.18)

    left_ear_path = os.path.join(PROCESSED_DIR, "left_cup_mics.wav")
    right_ear_path = os.path.join(PROCESSED_DIR, "right_cup_mics.wav")
    sf.write(left_ear_path, left_mics_norm, sr)
    sf.write(right_ear_path, right_mics_norm, sr)

    # Save and calculate individual microphone metrics for Tap Test & channel identification
    channel_names = [
        "Mic 0: Right Front (GPIO 16, L/R=GND)",
        "Mic 1: Right Rear (GPIO 16, L/R=3V3)",
        "Mic 2: Left Front (GPIO 17, L/R=GND)",
        "Mic 3: Left Rear (GPIO 17, L/R=3V3)"
    ]
    rms_vals = [float(np.sqrt(np.mean(data[:, ch]**2))) for ch in range(4)]
    sum_rms = sum(rms_vals) + 1e-9
    peak_ch_idx = int(np.argmax(rms_vals))
    channel_stats = []

    for ch in range(4):
        ch_audio = data[:, ch]
        ch_boosted = speech_agc_normalize(ch_audio, target_rms=0.18)
        sf.write(os.path.join(PROCESSED_DIR, f"mic_{ch}.wav"), ch_boosted, sr)
        channel_stats.append({
            "channel": ch,
            "label": channel_names[ch],
            "rms": round(rms_vals[ch], 4),
            "energy_pct": round((rms_vals[ch] / sum_rms) * 100.0, 1),
            "is_loudest": bool(ch == peak_ch_idx),
            "audio_url": f"/api/audio/mic/{ch}"
        })

    e_left_total = float(np.mean(left_mics**2))
    e_right_total = float(np.mean(right_mics**2))
    total_e = e_left_total + e_right_total + 1e-12
    left_pct = round((e_left_total / total_e) * 100.0, 1)
    right_pct = round((e_right_total / total_e) * 100.0, 1)

    return {
        "status": "success",
        "filename": filename,
        "duration_sec": round(duration, 2),
        "sample_rate": sr,
        "channels": n_channels,
        "input_channels": input_channels,
        "simulated_direction": input_channels != 4,
        "speakers": clusters,
        "danger_events": danger_events,
        "speech_frames_count": len(speech_segments),
        "vad_timeline": vad_timeline,
        "doa_timeline": doa_timeline,
        "ear_balance": {
            "left_pct": left_pct,
            "right_pct": right_pct
        },
        "channel_stats": channel_stats,
        "loudest_mic": channel_names[peak_ch_idx],
        "mfcc_data": {
            "overall": overall_mfcc,
            "speakers": speaker_profiles
        },
        "original_audio_url": "/api/audio/original",
        "clean_speech_url": "/api/audio/clean_speech",
        "noise_only_url": "/api/audio/noise_only",
        "left_mics_url": "/api/audio/left_mics",
        "right_mics_url": "/api/audio/right_mics"
    }

@app.get("/api/audio/mic/{ch_id}")
def get_single_mic_audio(ch_id: int):
    if ch_id < 0 or ch_id > 3:
        raise HTTPException(status_code=400, detail="Channel must be 0, 1, 2, or 3")
    path = os.path.join(PROCESSED_DIR, f"mic_{ch_id}.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": f"Mic {ch_id} audio not found"}, status_code=404)

@app.get("/api/audio/original")
def get_original_audio():
    path = os.path.join(PROCESSED_DIR, "original_mono.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "Audio not processed yet"}, status_code=404)

@app.get("/api/audio/clean_speech")
def get_clean_speech():
    path = os.path.join(PROCESSED_DIR, "clean_separated_speech.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "Clean speech not processed yet"}, status_code=404)

@app.get("/api/audio/noise_only")
def get_noise_only():
    path = os.path.join(PROCESSED_DIR, "separated_noise_only.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "Noise track not processed yet"}, status_code=404)

@app.get("/api/audio/left_mics")
def get_left_mics():
    path = os.path.join(PROCESSED_DIR, "left_cup_mics.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "Left mic audio not processed yet"}, status_code=404)

@app.get("/api/audio/right_mics")
def get_right_mics():
    path = os.path.join(PROCESSED_DIR, "right_cup_mics.wav")
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "Right mic audio not processed yet"}, status_code=404)

class MixSpeakerItem(BaseModel):
    speaker_id: str
    azimuth: float
    volume: float = Field(ge=0, le=1)

class MultiSpeakerMixRequest(BaseModel):
    speakers: List[MixSpeakerItem]

@app.post("/api/mix_speakers")
def mix_speakers_selective(req: MultiSpeakerMixRequest):
    """
    Synthesizes custom user mix: mixes selected speakers with custom volume percentages (e.g. 50% spk1, 20% spk2),
    while completely silencing unselected speakers and external noises.
    """
    if session_state["multi_channel_data"] is None:
        return JSONResponse({"error": "No audio loaded to mix"}, status_code=400)

    sr = session_state["sample_rate"]
    data = session_state["multi_channel_data"]
    n_samples = len(data)

    mixed_audio = np.zeros(n_samples, dtype=np.float32)

    current_ids = {speaker["speaker_id"] for speaker in session_state["detected_speakers"]}
    for item in req.speakers:
        if item.speaker_id not in current_ids:
            raise HTTPException(400, "Speaker does not belong to this recording")
        safe_id = item.speaker_id.replace(' ', '_')
        if not re.fullmatch(r'[A-Za-z0-9_\-]+', safe_id):
            raise HTTPException(status_code=400, detail="Invalid speaker id")
        spk_file = f"isolated_speaker_{safe_id}.wav"
        spk_path = os.path.join(PROCESSED_DIR, spk_file)
        if os.path.exists(spk_path):
            spk_data, _ = sf.read(spk_path)
            mixed_audio += (item.volume * spk_data[:n_samples])

    # Attenuate peaks only. Normalizing quiet mixes would undo the volume slider.
    peak = np.max(np.abs(mixed_audio))
    if peak > 0.95:
        mixed_audio = (mixed_audio / peak) * 0.95

    mix_filename = "selective_speaker_mix.wav"
    mix_path = os.path.join(PROCESSED_DIR, mix_filename)
    sf.write(mix_path, mixed_audio, sr)

    return {
        "status": "success",
        "active_speakers": [s.speaker_id for s in req.speakers if s.volume > 0],
        "audio_url": f"/api/audio/download/{mix_filename}",
        "download_url": f"/api/audio/download/{mix_filename}"
    }

@app.get("/api/audio/download/{filename}")
def download_beamformed_audio(filename: str):
    try:
        safe_name = safe_filename(filename)
    except HTTPException:
        return JSONResponse({"error": "File not found"}, status_code=404)
    path = os.path.join(PROCESSED_DIR, safe_name)
    if os.path.exists(path):
        return FileResponse(path, media_type="audio/wav")
    return JSONResponse({"error": "File not found"}, status_code=404)

@app.post("/api/haptic/manual_test")
def manual_haptic_trigger(intensity: int = 255, duration_ms: int = 500, pattern: str = "RAPID_VIBE"):
    alert = haptic_controller.trigger_haptic(
        intensity=intensity,
        duration_ms=duration_ms,
        pattern=pattern,
        display_msg="Manual vibration request"
    )
    return {"status": "triggered", "details": alert}

@app.post("/api/haptic/cue_vibe")
def trigger_haptic_cue(time_ms: int = 0, event_type: str = "Acoustic Hazard"):
    """Trigger the hardware haptic motor synchronized to audio playback at a specific cue point."""
    alert = haptic_controller.trigger_haptic(
        intensity=255,
        duration_ms=350,
        pattern="EMERGENCY_DOUBLE_PULSE",
        display_msg=f"ALERT ({time_ms/1000.0:.1f}s): {event_type}"
    )
    return {"status": "triggered", "details": alert}

@app.post("/api/headset/play")
def play_audio_to_headset():
    """Play the latest mix. The shipped PLAY handler consumes audio only."""
    if session_state["multi_channel_data"] is None:
        raise HTTPException(400, "Load or record audio first")
    target_file = None
    for fname in ["selective_speaker_mix.wav", "clean_separated_speech.wav"]:
        p = os.path.join(PROCESSED_DIR, fname)
        if os.path.exists(p):
            target_file = p
            break

    if not target_file:
        raise HTTPException(400, "No processed audio to play")

    try:
        data, sr = sf.read(target_file)
        ok = haptic_controller.play_audio_to_headset(data, sr)
        return {"status": "playing" if ok else "failed", "file": os.path.basename(target_file)}
    except Exception as e:
        return JSONResponse({"status": "error", "message": str(e)}, status_code=500)

@app.post("/api/headset/chime")
def play_headset_chime():
    """Trigger the hardware speaker confirmation chime on the headset speakers."""
    ok = haptic_controller.play_chime()
    return {"status": "success" if ok else "failed", "message": "Headset speaker chime triggered!"}

@app.post("/api/headset/record")
def record_from_headset(duration: float = 30.0):
    """Record 4-channel audio from the headset microphones, process it, and update dashboard."""
    quad = haptic_controller.record_from_headset(duration_sec=duration)
    if quad is None or len(quad) < int(16000 * 0.5):
        return JSONResponse({
            "status": "error",
            "message": "Could not record sufficient audio from headset. Make sure the unified firmware is uploaded and Serial Monitor is closed."
        }, status_code=500)

    rec_filename = "live_headset_capture.wav"
    rec_path = os.path.join(UPLOAD_DIR, rec_filename)
    sf.write(rec_path, quad, 16000)

    # Browser playback can request vibration once the recording has been analyzed.
    result = process_audio_file(rec_path, filename=rec_filename, trigger_hardware_haptic=False)
    return {
        "status": "success",
        "message": f"Successfully captured and processed {duration}s live audio from 4 headset mics!",
        "result": result
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
