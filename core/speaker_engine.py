import numpy as np
from typing import List, Dict, Any
from scipy.ndimage import gaussian_filter1d

class SpeakerDiarizationEngine:
    def __init__(self, angle_cluster_eps: float = 35.0, min_samples: int = 8):
        self.angle_cluster_eps = angle_cluster_eps
        self.min_samples = min_samples

    def _angular_distance(self, a1: float, a2: float) -> float:
        diff = abs(a1 - a2) % 360.0
        return min(diff, 360.0 - diff)

    def _circular_mean(self, angles: np.ndarray, weights: np.ndarray = None) -> float:
        rad = np.deg2rad(angles)
        if weights is None:
            weights = np.ones_like(rad)
        sin_mean = float(np.sum(np.sin(rad) * weights))
        cos_mean = float(np.sum(np.cos(rad) * weights))
        return float(np.rad2deg(np.arctan2(sin_mean, cos_mean)) % 360.0)

    def cluster_speakers(self, speech_segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not speech_segments or len(speech_segments) < self.min_samples:
            return []

        # Build confidence-weighted 5-degree circular azimuth histogram (72 bins)
        # Avoids single-linkage DBSCAN chaining where scattered transition frames merge distinct speakers.
        n_bins = 72
        bin_width = 360.0 / n_bins
        hist = np.zeros(n_bins, dtype=np.float64)
        for seg in speech_segments:
            b = int((seg["azimuth"] % 360.0) / bin_width) % n_bins
            hist[b] += float(seg.get("confidence", 1.0))

        smooth = gaussian_filter1d(hist, sigma=2.0, mode="wrap")
        max_peak = float(np.max(smooth))
        if max_peak <= 0.0:
            return []

        min_peak_val = max(2.0, max_peak * 0.16)
        candidate_peaks = []
        for i in range(n_bins):
            prev_v = smooth[(i - 1) % n_bins]
            next_v = smooth[(i + 1) % n_bins]
            if smooth[i] >= prev_v and smooth[i] >= next_v and smooth[i] >= min_peak_val:
                candidate_peaks.append((i * bin_width + bin_width * 0.5, smooth[i]))

        if not candidate_peaks:
            best_b = int(np.argmax(smooth))
            candidate_peaks = [(best_b * bin_width + bin_width * 0.5, float(smooth[best_b]))]

        # Non-maximum suppression: keep strongest peaks separated by at least angle_cluster_eps (35 deg)
        candidate_peaks.sort(key=lambda x: x[1], reverse=True)
        centers: List[float] = []
        for az, _ in candidate_peaks:
            if all(self._angular_distance(az, c) >= self.angle_cluster_eps for c in centers):
                centers.append(az)

        # Assign each speech frame to its nearest speaker direction within 50 deg
        assignments: Dict[int, List[int]] = {idx: [] for idx in range(len(centers))}
        for seg_idx, seg in enumerate(speech_segments):
            dists = [self._angular_distance(seg["azimuth"], c) for c in centers]
            best_c = int(np.argmin(dists))
            if dists[best_c] <= 50.0:
                assignments[best_c].append(seg_idx)

        clusters = []
        for c_idx, seg_indices in assignments.items():
            if len(seg_indices) < self.min_samples:
                continue

            cluster_angles = np.array([speech_segments[i]["azimuth"] for i in seg_indices], dtype=np.float64)
            cluster_confs = np.array([speech_segments[i].get("confidence", 1.0) for i in seg_indices], dtype=np.float64)
            mean_angle = self._circular_mean(cluster_angles, cluster_confs)
            mean_conf = float(np.mean(cluster_confs))
            mean_db = float(np.mean([speech_segments[i].get("energy_db", -30.0) for i in seg_indices]))

            times = sorted([speech_segments[i]["time_ms"] for i in seg_indices])
            intervals = []
            cur_start = times[0]
            prev_t = times[0]
            for t_val in times[1:]:
                if t_val - prev_t > 220:
                    intervals.append((cur_start, prev_t + 120))
                    cur_start = t_val
                prev_t = t_val
            intervals.append((cur_start, prev_t + 120))

            total_active_ms = sum(end - start for (start, end) in intervals)
            if total_active_ms < 200:
                continue

            clusters.append({
                "speaker_id": "",
                "azimuth": round(mean_angle, 1),
                "confidence": round(mean_conf, 2),
                "sample_indices": times,
                "intervals": intervals,
                "energy_db": round(mean_db, 1),
                "total_active_ms": total_active_ms
            })

        # Merge only near-duplicate centroids (< 28 deg apart)
        merged = []
        for c in clusters:
            merged_into_existing = False
            for m in merged:
                if self._angular_distance(c["azimuth"], m["azimuth"]) < 28.0:
                    m["sample_indices"] = sorted(list(set(m["sample_indices"] + c["sample_indices"])))
                    m["intervals"].extend(c["intervals"])
                    w_m = max(1, m["total_active_ms"])
                    w_c = max(1, c["total_active_ms"])
                    m["azimuth"] = round(self._circular_mean(np.array([m["azimuth"], c["azimuth"]]), np.array([w_m, w_c])), 1)
                    m["confidence"] = round((m["confidence"] + c["confidence"]) / 2.0, 2)
                    m["total_active_ms"] += c["total_active_ms"]
                    merged_into_existing = True
                    break
            if not merged_into_existing:
                merged.append(c)

        merged.sort(key=lambda x: x["azimuth"])
        for idx, c in enumerate(merged, start=1):
            c["speaker_id"] = f"Speaker {idx}"

        return merged
