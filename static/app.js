
let currentPipelineData = null;
let speakerVolumeState = {}; // { 'Speaker 1': 1.0, 'Speaker 2': 0.0, ... }
let vadChartInst = null;
let doaChartInst = null;
let mfccBarChartInst = null;

const canvas = document.getElementById("radarCanvas");
const ctx = canvas.getContext("2d");

function switchTab(tabId) {
    document.querySelectorAll(".tab-btn").forEach(function(b) { b.classList.remove("active"); });
    document.querySelectorAll(".tab-pane").forEach(function(p) { p.classList.remove("active"); });

    event.currentTarget.classList.add("active");
    document.getElementById(tabId).classList.add("active");

    if (tabId === "tab-vad" && vadChartInst) vadChartInst.resize();
    if (tabId === "tab-doa" && doaChartInst) doaChartInst.resize();
    if (tabId === "tab-mfcc" && mfccBarChartInst) mfccBarChartInst.resize();
    if (tabId === "tab-overview") drawRadar();
}

const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
const ws = new WebSocket(protocol + "//" + window.location.host + "/ws/live");

ws.onopen = function() {
    document.getElementById("wsStatus").innerText = "Dashboard connected";
    document.getElementById("wsDot").style.background = "#10b981";
};

ws.onmessage = function(event) {
    try {
        const data = JSON.parse(event.data);
        if (data.type === "HAPTIC_TRIGGER") {
            triggerHapticUiAlert(data);
        }
    } catch(e) {}
};

function triggerHapticUiAlert(data) {
    const banner = document.getElementById("hapticBanner");
    const icon = document.getElementById("vibeIcon");
    const title = document.getElementById("hapticTitle");
    const desc = document.getElementById("hapticDesc");

    title.innerText = data.message || "HIGH VIBRATION ALERT TRIGGERED!";
    desc.innerText = data.serial_written ? "Serial command sent. Motor response unverified." : "Preview only · No serial command sent";

    banner.classList.add("pulsing");
    icon.classList.add("active");

    if (navigator.vibrate) {
        navigator.vibrate([200, 100, 200]);
    }

    setTimeout(function() {
        banner.classList.remove("pulsing");
        icon.classList.remove("active");
    }, data.duration_ms || 600);
}

function drawRadar() {
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const r = w / 2 - 20;

    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "#1e293b";
    ctx.lineWidth = 1.5;
    for (let i = 1; i <= 3; i++) {
        ctx.beginPath();
        ctx.arc(cx, cy, (r / 3) * i, 0, 2 * Math.PI);
        ctx.stroke();
    }

    ctx.beginPath();
    ctx.moveTo(cx, cy - r); ctx.lineTo(cx, cy + r);
    ctx.moveTo(cx - r, cy); ctx.lineTo(cx + r, cy);
    ctx.stroke();

    ctx.fillStyle = "#38bdf8";
    ctx.beginPath();
    ctx.arc(cx, cy, 6, 0, 2 * Math.PI);
    ctx.fill();

    ctx.fillStyle = "#64748b";
    ctx.font = "10px JetBrains Mono";
    ctx.fillText("0 deg FRONT", cx - 28, cy - r + 14);
    ctx.fillText("90 deg RIGHT", cx + r - 65, cy - 6);
    ctx.fillText("180 deg REAR", cx - 30, cy + r - 8);
    ctx.fillText("270 deg LEFT", cx - r + 8, cy - 6);

    const speakers = (currentPipelineData && currentPipelineData.speakers) ? currentPipelineData.speakers : [];

    speakers.forEach(function(spk) {
        const rad = (spk.azimuth - 90) * (Math.PI / 180.0);
        const dist = r * 0.72;
        const sx = cx + dist * Math.cos(rad);
        const sy = cy + dist * Math.sin(rad);

        const vol = speakerVolumeState[spk.speaker_id] || 0.0;
        const isActive = vol > 0.0;

        if (isActive) {
            ctx.save();
            ctx.beginPath();
            ctx.moveTo(cx, cy);
            const beamHalf = (25 * Math.PI) / 180.0;
            ctx.arc(cx, cy, r, rad - beamHalf, rad + beamHalf);
            ctx.closePath();
            ctx.fillStyle = "rgba(56, 189, 248, " + (0.10 + 0.20 * vol) + ")";
            ctx.fill();
            ctx.restore();
        }

        ctx.beginPath();
        ctx.arc(sx, sy, isActive ? 12 : 7, 0, 2 * Math.PI);
        ctx.fillStyle = isActive ? "#38bdf8" : "#475569";
        ctx.fill();
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = isActive ? 2.5 : 1;
        ctx.stroke();

        ctx.fillStyle = isActive ? "#f8fafc" : "#94a3b8";
        ctx.font = "11px Space Grotesk";
        ctx.fillText(spk.speaker_id + " (" + Math.round(vol * 100) + "%)", sx + 14, sy + 4);
    });
}

function recordFromHeadset() {
    const sel = document.getElementById("recordDurationSelect");
    const dur = sel ? parseFloat(sel.value) || 30.0 : 30.0;

    const btn = document.getElementById("btnRecordHeadset");
    const origText = btn ? btn.innerHTML : "🎙️ Record from Headset";
    
    let countdown = Math.round(dur);
    let timerId = null;

    if (btn) {
        btn.innerHTML = "🔴 Recording... (" + countdown + "s remaining)";
        btn.style.background = "linear-gradient(135deg, #ef4444, #dc2626)";
        btn.disabled = true;

        timerId = setInterval(function() {
            countdown--;
            if (countdown > 0) {
                btn.innerHTML = "🔴 Recording... (" + countdown + "s remaining)";
            } else {
                btn.innerHTML = "⚙️ Processing Audio Pipeline...";
                btn.style.background = "linear-gradient(135deg, #f59e0b, #d97706)";
                clearInterval(timerId);
            }
        }, 1000);
    }

    fetch("/api/headset/record?duration=" + dur, { method: "POST" })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (timerId) clearInterval(timerId);
            if (btn && data.status === "success") {
                btn.innerHTML = "✅ Recorded & Processed!";
                btn.style.background = "linear-gradient(135deg, #10b981, #059669)";
                setTimeout(function() {
                    btn.innerHTML = origText;
                    btn.disabled = false;
                }, 2000);
            }
            if (data.status === "success") {
                handlePipelineResult(data.result);
            } else {
                if (btn) {
                    btn.innerHTML = origText;
                    btn.disabled = false;
                }
                alert("Headset Recording Error: " + data.message);
            }
        })
        .catch(function(err) {
            if (timerId) clearInterval(timerId);
            if (btn) {
                btn.innerHTML = origText;
                btn.style.background = "linear-gradient(135deg, #10b981, #059669)";
                btn.disabled = false;
            }
            alert("Error communicating with headset: " + err);
        });
}

function playThroughHeadsetSpeakers() {
    const btn = document.getElementById("btnPlayHeadset");
    const origText = btn ? btn.innerHTML : "🔊 Play Output through Headset Speakers";
    if (btn) {
        btn.innerHTML = "⏳ Streaming to Headset Speakers...";
        btn.disabled = true;
    }

    fetch("/api/headset/play", { method: "POST" })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (btn) {
                btn.disabled = false;
            }
            if (data.status === "playing") {
                if (btn) {
                    btn.innerHTML = "🎶 Playing through Headset Speakers!";
                    btn.style.background = "linear-gradient(135deg, #10b981, #059669)";
                    setTimeout(function() {
                        btn.innerHTML = origText;
                        btn.style.background = "linear-gradient(135deg, #0284c7, #38bdf8)";
                    }, 4000);
                }
            } else {
                if (btn) btn.innerHTML = origText;
                alert("Headset Playback: " + (data.message || data.status));
            }
        })
        .catch(function(err) {
            if (btn) {
                btn.innerHTML = origText;
                btn.disabled = false;
            }
            alert("Error playing to headset: " + err);
        });
}

function playRawInBrowser() {
    const player = document.getElementById("rawAudioPlayer");
    if (player && player.src && player.src.length > 5) {
        if (currentPipelineData) {
            player.src = currentPipelineData.original_audio_url + "?t=" + Date.now();
            document.getElementById("rawAudioLabel").innerText = "Input mix · " + currentPipelineData.filename;
        }
        player.currentTime = 0;
        player.play().catch(function(e) {
            console.log("Raw playback error:", e);
        });
    } else {
        alert("No audio recorded yet! Click '🎙️ Record from Headset' first.");
    }
}

function playLeftMicsInBrowser() {
    const player = document.getElementById("rawAudioPlayer");
    if (player) {
        player.src = "/api/audio/left_mics?t=" + Date.now();
        player.play().catch(function(e) { console.log(e); });
    }
    const lbl = document.getElementById("rawAudioLabel");
    if (lbl) lbl.innerText = "🎧 Playing: Left Ear Cup Mics (Ch 2 & 3)";
}

function playRightMicsInBrowser() {
    const player = document.getElementById("rawAudioPlayer");
    if (player) {
        player.src = "/api/audio/right_mics?t=" + Date.now();
        player.play().catch(function(e) { console.log(e); });
    }
    const lbl = document.getElementById("rawAudioLabel");
    if (lbl) lbl.innerText = "🎧 Playing: Right Ear Cup Mics (Ch 0 & 1)";
}

function playSingleMic(chId) {
    const player = document.getElementById("rawAudioPlayer");
    if (player) {
        player.src = "/api/audio/mic/" + chId + "?t=" + Date.now();
        player.play().catch(function(e) { console.log(e); });
    }
    const lbl = document.getElementById("rawAudioLabel");
    const names = [
        "Mic 0: Right Front (GPIO 16, L/R=GND)",
        "Mic 1: Right Rear (GPIO 16, L/R=3V3)",
        "Mic 2: Left Front (GPIO 17, L/R=GND)",
        "Mic 3: Left Rear (GPIO 17, L/R=3V3)"
    ];
    if (lbl) lbl.innerText = "🎧 Playing: " + names[chId];
}

function playCleanInBrowser() {
    const player = document.getElementById("cleanAudioPlayer");
    if (player && player.src && player.src.length > 5) {
        player.currentTime = 0;
        player.play().catch(function(e) {
            console.log("Playback error:", e);
        });
    } else {
        alert("No audio recorded yet! Click '🎙️ Record from Headset' first.");
    }
}

function loadSampleScenario() {
    fetch("/api/load_sample")
        .then(function(res) { return res.json(); })
        .then(function(data) { handlePipelineResult(data); })
        .catch(function(err) { alert("Error: " + err); });
}

function handleFileUpload(e) {
    const file = e.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);

    fetch("/api/upload_audio", { method: "POST", body: formData })
        .then(function(res) { return res.json(); })
        .then(function(data) { handlePipelineResult(data); })
        .catch(function(err) { alert("Upload error: " + err); });
}

function handlePipelineResult(data) {
    if (data.status !== "success") throw new Error(data.detail || data.message || "Processing failed");
    currentPipelineData = data;
    
    // Initialize volume state: by default, isolate Speaker 1 at 100%, others at 0%
    speakerVolumeState = {};
    if (data.speakers && data.speakers.length > 0) {
        data.speakers.forEach(function(spk, idx) {
            speakerVolumeState[spk.speaker_id] = (idx === 0) ? 1.0 : 0.0;
        });
    }

    // 1. Raw Audio Player
    const rawLabel = document.getElementById("rawAudioLabel");
    if (rawLabel) {
        if (data.filename && data.filename.includes("live")) {
            rawLabel.innerText = "🎙️ Live Headset 4-Mic Capture (" + data.duration_sec + "s)";
        } else {
            rawLabel.innerText = data.filename + " (" + data.duration_sec + "s)";
        }
    }
    const rawPlayer = document.getElementById("rawAudioPlayer");
    if (rawPlayer) rawPlayer.src = data.original_audio_url + "?t=" + Date.now();

    // 2. Clean Separated Speech Player
    const cleanLabel = document.getElementById("cleanAudioLabel");
    if (cleanLabel) cleanLabel.innerText = "✨ Clean Separated Speech (" + data.duration_sec + "s)";
    const cleanPlayer = document.getElementById("cleanAudioPlayer");
    if (cleanPlayer && data.clean_speech_url) cleanPlayer.src = data.clean_speech_url + "?t=" + Date.now();

    // 3. Extracted Noise Only Player
    const noiseLabel = document.getElementById("noiseAudioLabel");
    if (noiseLabel) noiseLabel.innerText = "Residual signal · may contain speech";
    const noisePlayer = document.getElementById("noiseAudioPlayer");
    if (noisePlayer && data.noise_only_url) noisePlayer.src = data.noise_only_url + "?t=" + Date.now();

    // 4. Update Earcup Energy Balance indicator
    const balSpan = document.getElementById("earEnergyBalance");
    if (balSpan) {
        if (data.ear_balance) {
            balSpan.innerText = "L: " + data.ear_balance.left_pct + "% | R: " + data.ear_balance.right_pct + "%";
            if (data.ear_balance.left_pct > 65) {
                balSpan.style.color = "#38bdf8";
            } else if (data.ear_balance.right_pct > 65) {
                balSpan.style.color = "#c084fc";
            } else {
                balSpan.style.color = "#10b981";
            }
        } else {
            balSpan.innerText = "L: 50% | R: 50%";
        }
    }

    // 5. Update 4-Mic Channel Tap Test Visualizer
    if (data.channel_stats && data.channel_stats.length === 4) {
        data.channel_stats.forEach(function(cs) {
            const el = document.getElementById("mic" + cs.channel + "Level");
            if (el) {
                el.innerText = cs.energy_pct + "%";
                if (cs.is_loudest) {
                    el.style.color = "#10b981";
                    el.style.fontWeight = "bold";
                } else {
                    el.style.color = "#94a3b8";
                    el.style.fontWeight = "normal";
                }
            }
        });
        const verdict = document.getElementById("tapTestVerdict");
        if (verdict && data.loudest_mic) {
            verdict.innerText = "👉 Loudest: " + data.loudest_mic.split("(")[0].trim();
        }
    }

    document.getElementById("statDur").innerText = data.duration_sec + " s";
    document.getElementById("statSr").innerText = data.sample_rate + " Hz";
    document.getElementById("statSpeech").innerText = data.speech_frames_count + " frames";
    document.getElementById("statCh").innerText = data.simulated_direction ? data.input_channels + " input · simulated 45°" : data.channels + " channels";

    renderSpeakerList();
    drawRadar();
    updateSpeakerMix();

    const select = document.getElementById("mfccSpeakerSelect");
    select.innerHTML = "<option value=\"overall\">Clean Separated Speech</option>";
    if (data.speakers) {
        data.speakers.forEach(function(spk) {
            select.innerHTML += "<option value=\"" + spk.speaker_id + "\">" + spk.speaker_id + " (" + spk.azimuth + " deg)</option>";
        });
    }

    // Attach synchronized haptic pulsing to all HTML5 audio players
    attachHazardSyncToPlayer(document.getElementById("cleanAudioPlayer"));
    attachHazardSyncToPlayer(document.getElementById("rawAudioPlayer"));
    attachHazardSyncToPlayer(document.getElementById("isolatedAudioPlayer"));
    attachHazardSyncToPlayer(document.getElementById("noiseAudioPlayer"));

    const logContainer = document.getElementById("dangerLog");
    if (data.danger_events && data.danger_events.length > 0) {
        const firstEv = data.danger_events[0];
        const hapticTitle = document.getElementById("hapticTitle");
        const hapticDesc = document.getElementById("hapticDesc");
        if (hapticTitle && hapticDesc) {
            hapticTitle.innerText = "🚨 " + data.danger_events.length + (data.danger_events.length === 1 ? " possible event" : " possible events");
            hapticDesc.innerText = "First detected at " + (firstEv.timestamp_str || firstEv.time_formatted || (firstEv.time_ms/1000).toFixed(1) + "s") + " (" + firstEv.type + ")";
        }

        logContainer.innerHTML = data.danger_events.map(function(ev, idx) {
            const timeDisplay = ev.timestamp_str || ((ev.time_ms / 1000).toFixed(2) + "s");
            const sec = ev.time_sec !== undefined ? ev.time_sec : (ev.time_ms / 1000.0);
            return "<div style=\"background: #180f1a; border: 1px solid #dc2626; padding: 10px 12px; border-radius: 8px; font-size: 12px; margin-bottom: 6px; box-shadow: 0 2px 8px rgba(220, 38, 38, 0.15);\">" +
                   "<div style=\"display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;\">" +
                       "<span style=\"color: #f87171; font-weight: 700; font-size: 13px;\">🚨 " + ev.type + "</span>" +
                       "<span style=\"background: rgba(239, 68, 68, 0.25); color: #fca5a5; padding: 2px 8px; border-radius: 4px; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 11px;\">" +
                       "⏱️ " + timeDisplay + " (" + sec.toFixed(1) + "s)" +
                       "</span>" +
                   "</div>" +
                   "<div style=\"display: flex; justify-content: space-between; align-items: center; color: var(--text-secondary); margin-top: 6px; font-size: 11px;\">" +
                       "<span>Level: <strong style=\"color: #fff;\">" + ev.db + " dBFS</strong> | Peak: <strong style=\"color: #fff;\">" + (ev.peak_freq_hz || "--") + " Hz</strong></span>" +
                       "<button class=\"btn btn-outline\" style=\"padding: 3px 8px; font-size: 11px; margin: 0; border-color: #f87171; color: #f87171; cursor: pointer;\" onclick=\"jumpToHazardTime(" + sec + ")\">▶ Play at " + timeDisplay + "</button>" +
                   "</div>" +
                   "</div>";
        }).join("");
    } else {
        const hapticTitle = document.getElementById("hapticTitle");
        const hapticDesc = document.getElementById("hapticDesc");
        if (hapticTitle && hapticDesc) {
            hapticTitle.innerText = "Playback cues";
            hapticDesc.innerText = "No candidate sounds flagged";
        }
        logContainer.innerHTML = "<div style=\"font-size: 12px; color: var(--text-secondary); padding: 8px;\">No rule matches. Some sounds may be missed.</div>";
    }

    renderVadChart(data.vad_timeline, data.danger_events);
    renderDoaChart(data.doa_timeline);
    renderMfccForSelectedSpeaker();
}

function renderSpeakerList() {
    const list = document.getElementById("speakerList");
    const speakers = (currentPipelineData && currentPipelineData.speakers) ? currentPipelineData.speakers : [];
    if (speakers.length === 0) {
        list.innerHTML = "<div style=\"color: var(--text-secondary); font-size: 12px; text-align: center; padding: 20px;\">No distinct speech sources detected.</div>";
        return;
    }

    list.innerHTML = "";
    speakers.forEach(function(spk) {
        const vol = speakerVolumeState[spk.speaker_id] !== undefined ? speakerVolumeState[spk.speaker_id] : 0.0;
        const isMuted = vol === 0.0;

        const item = document.createElement("div");
        item.className = "speaker-item " + (!isMuted ? "active" : "");
        item.style.flexDirection = "column";
        item.style.alignItems = "stretch";
        item.style.gap = "8px";

        // Top Row: Title, Mute/Solo, and Angle
        const topRow = document.createElement("div");
        topRow.style.display = "flex";
        topRow.style.justifyContent = "space-between";
        topRow.style.alignItems = "center";

        const titleSpan = document.createElement("div");
        titleSpan.innerHTML = "<h4 style=\"font-size: 14px; font-weight: 600;\">🎯 " + spk.speaker_id + "</h4>" +
                              "<div style=\"font-family: JetBrains Mono; font-size: 11px; color: var(--text-secondary);\">" +
                              "Angle: " + spk.azimuth + " deg</div>";

        const buttonGroup = document.createElement("div");
        buttonGroup.style.display = "flex";
        buttonGroup.style.gap = "6px";

        // Solo Button (isolates only this speaker, sets others to 0%)
        const soloBtn = document.createElement("button");
        soloBtn.className = "btn";
        soloBtn.style.width = "auto";
        soloBtn.style.padding = "4px 10px";
        soloBtn.style.fontSize = "11px";
        soloBtn.innerText = "Solo Only";
        soloBtn.onclick = function() {
            currentPipelineData.speakers.forEach(function(s) {
                speakerVolumeState[s.speaker_id] = (s.speaker_id === spk.speaker_id) ? 1.0 : 0.0;
            });
            renderSpeakerList();
            drawRadar();
            updateSpeakerMix();
        };

        // Toggle Switch / Button (Adds or removes from current multi-speaker mix)
        const toggleBtn = document.createElement("button");
        toggleBtn.className = "btn " + (isMuted ? "btn-outline" : "");
        toggleBtn.style.width = "auto";
        toggleBtn.style.padding = "4px 10px";
        toggleBtn.style.fontSize = "11px";
        toggleBtn.style.marginTop = "0";
        toggleBtn.innerText = isMuted ? "+ Add to Mix" : "✓ Active";
        toggleBtn.onclick = function() {
            speakerVolumeState[spk.speaker_id] = isMuted ? 0.70 : 0.0;
            renderSpeakerList();
            drawRadar();
            updateSpeakerMix();
        };

        buttonGroup.appendChild(soloBtn);
        buttonGroup.appendChild(toggleBtn);
        topRow.appendChild(titleSpan);
        topRow.appendChild(buttonGroup);

        // Bottom Row: Volume Slider Control (0% to 100%)
        const sliderRow = document.createElement("div");
        sliderRow.style.display = "flex";
        sliderRow.style.alignItems = "center";
        sliderRow.style.gap = "10px";
        sliderRow.style.marginTop = "4px";

        const volLabel = document.createElement("span");
        volLabel.style.fontSize = "11px";
        volLabel.style.fontFamily = "JetBrains Mono";
        volLabel.style.color = isMuted ? "var(--text-secondary)" : "var(--accent)";
        volLabel.style.minWidth = "65px";
        volLabel.innerText = "Vol: " + Math.round(vol * 100) + "%";

        const slider = document.createElement("input");
        slider.type = "range";
        slider.min = "0";
        slider.max = "100";
        slider.value = Math.round(vol * 100);
        slider.style.flex = "1";
        slider.style.accentColor = "var(--accent)";
        slider.oninput = function() {
            const newVol = parseFloat(slider.value) / 100.0;
            speakerVolumeState[spk.speaker_id] = newVol;
            volLabel.innerText = "Vol: " + Math.round(newVol * 100) + "%";
            drawRadar();
        };
        slider.onchange = function() {
            updateSpeakerMix();
        };

        sliderRow.appendChild(volLabel);
        sliderRow.appendChild(slider);

        item.appendChild(topRow);
        item.appendChild(sliderRow);
        list.appendChild(item);
    });
}

let mixRequest = 0;
let mixQueue = Promise.resolve();
function updateSpeakerMix(autoPlay) {
    const request = ++mixRequest;
    if (autoPlay === undefined) autoPlay = false;
    if (!currentPipelineData || !currentPipelineData.speakers) return;

    const payloadSpeakers = currentPipelineData.speakers.map(function(s) {
        return {
            speaker_id: s.speaker_id,
            azimuth: s.azimuth,
            volume: speakerVolumeState[s.speaker_id] !== undefined ? speakerVolumeState[s.speaker_id] : 0.0
        };
    });

    const activeList = payloadSpeakers.filter(function(s) { return s.volume > 0; });
    const badge = document.getElementById("activeSpeakerBadge");
    const label = document.getElementById("isolatedAudioLabel");

    if (activeList.length === 0) {
        const player = document.getElementById("isolatedAudioPlayer");
        player.pause();
        player.removeAttribute("src");
        player.load();
        if (!payloadSpeakers.length) {
            badge.innerText = "No direction found";
            label.innerText = "No speaker mix available. You can still play the input and filtered audio.";
            return;
        }
        badge.innerText = "All Speakers Muted";
        label.innerText = "All speakers muted. Select one or more speakers above to listen.";
    } else if (activeList.length === 1) {
        badge.innerText = "Focused: " + activeList[0].speaker_id + " (" + Math.round(activeList[0].volume * 100) + "%)";
        label.innerText = "Isolated: " + activeList[0].speaker_id + " (Rest of speakers silenced)";
    } else {
        badge.innerText = "Multi-Speaker Mix: " + activeList.length + " Active";
        label.innerText = "Synthesizing Custom Multi-Speaker Mix (" + activeList.map(function(s) { return s.speaker_id + " @" + Math.round(s.volume*100) + "%"; }).join(", ") + ")...";
    }

    // Serialize writes to the shared WAV and discard superseded slider positions.
    mixQueue = mixQueue.then(function() {
        if (request !== mixRequest) return;
        return fetch("/api/mix_speakers", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({ speakers: payloadSpeakers })
        })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (data.status === "success" && activeList.length && request === mixRequest) {
                const player = document.getElementById("isolatedAudioPlayer");
                player.src = data.audio_url + "?t=" + Date.now();
                if (autoPlay) {
                    player.play().catch(function() {});
                }
                label.innerText = "Selective Mix: " + activeList.map(function(s) { return s.speaker_id + " (" + Math.round(s.volume*100) + "%)"; }).join(" + ");
            }
        });
    }).catch(function(err) { console.error("Mix failed", err); });
}

function jumpToHazardTime(seconds) {
    const players = [
        document.getElementById("cleanAudioPlayer"),
        document.getElementById("isolatedAudioPlayer"),
        document.getElementById("rawAudioPlayer")
    ];
    let targetPlayer = null;
    for (let p of players) {
        if (p && p.src && p.src.length > 5) {
            targetPlayer = p;
            break;
        }
    }
    if (targetPlayer) {
        targetPlayer.currentTime = Math.max(0, seconds - 0.3);
        targetPlayer.play().catch(function() {});
    }
}

function attachHazardSyncToPlayer(player) {
    if (!player || player.dataset.hazardSynced === "true") return;
    player.dataset.hazardSynced = "true";
    let triggeredCues = new Set();

    player.addEventListener("play", function() {
        triggeredCues.clear();
    });
    player.addEventListener("seeked", function() {
        triggeredCues.clear();
    });

    player.addEventListener("timeupdate", function() {
        if (player.paused || player.seeking) return;
        if (!currentPipelineData || !currentPipelineData.danger_events) return;
        const curSec = player.currentTime;
        currentPipelineData.danger_events.forEach(function(ev, idx) {
            const evSec = ev.time_sec !== undefined ? ev.time_sec : (ev.time_ms / 1000.0);
            if (Math.abs(curSec - evSec) <= 0.35 && !triggeredCues.has(idx)) {
                triggeredCues.add(idx);
                // Trigger physical vibration motor on headset
                fetch("/api/haptic/cue_vibe?time_ms=" + ev.time_ms + "&event_type=" + encodeURIComponent(ev.type), { method: "POST" })
                    .then(function(res) { return res.json(); })
                    .then(function(data) { triggerHapticUiAlert(data.details); })
                    .catch(function(err) { console.warn("Playback cue unavailable", err); });
            }
        });
    });
}

function renderVadChart(timeline, dangerEvents) {
    if (!timeline) return;
    const ctxVad = document.getElementById("vadChart").getContext("2d");
    const times = timeline.map(function(t) { return (t.time_ms / 1000).toFixed(2) + "s"; });
    const probs = timeline.map(function(t) { return t.prob; });
    const energies = timeline.map(function(t) { return t.energy_db; });
    const hazards = timeline.map(function(t) {
        if (!dangerEvents || dangerEvents.length === 0) return 0;
        const isHazard = dangerEvents.some(function(ev) {
            return Math.abs(t.time_ms - ev.time_ms) <= 750;
        });
        return isHazard ? 1.0 : 0.0;
    });

    if (vadChartInst) vadChartInst.destroy();

    vadChartInst = new Chart(ctxVad, {
        type: "line",
        data: {
            labels: times,
            datasets: [
                {
                    label: "P(Speech)",
                    data: probs,
                    borderColor: "#10b981",
                    backgroundColor: "rgba(16, 185, 129, 0.15)",
                    fill: true,
                    tension: 0.3,
                    yAxisID: "y"
                },
                {
                    label: "🚨 Siren / Alarm",
                    data: hazards,
                    borderColor: "#ef4444",
                    backgroundColor: "rgba(239, 68, 68, 0.4)",
                    fill: true,
                    stepped: true,
                    tension: 0,
                    yAxisID: "y"
                },
                {
                    label: "Energy (dB)",
                    data: energies,
                    borderColor: "#f59e0b",
                    borderDash: [4, 4],
                    tension: 0.3,
                    yAxisID: "y1"
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: { grid: { color: "#1a2333" } },
                y: { min: 0, max: 1.0, title: { display: true, text: "Probability" }, grid: { color: "#1a2333" } },
                y1: { position: "right", title: { display: true, text: "Energy (dB)" }, grid: { drawOnChartArea: false } }
            }
        }
    });
}

function renderDoaChart(timeline) {
    if (!timeline) return;
    const ctxDoa = document.getElementById("doaChart").getContext("2d");

    if (doaChartInst) doaChartInst.destroy();

    doaChartInst = new Chart(ctxDoa, {
        type: "scatter",
        data: {
            datasets: [{
                label: "Estimated Azimuth Angle (deg)",
                data: timeline.map(function(t) { return { x: t.time_ms / 1000, y: t.azimuth }; }),
                backgroundColor: "#38bdf8",
                pointRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: { title: { display: true, text: "Time (seconds)" }, grid: { color: "#1a2333" } },
                y: { min: 0, max: 360, ticks: { stepSize: 45 }, title: { display: true, text: "Azimuth (deg)" }, grid: { color: "#1a2333" } }
            }
        }
    });
}

function renderMfccForSelectedSpeaker() {
    if (!currentPipelineData || !currentPipelineData.mfcc_data) return;
    const selectVal = document.getElementById("mfccSpeakerSelect").value;
    let profile = null;

    if (selectVal === "overall") {
        profile = currentPipelineData.mfcc_data.overall;
        document.getElementById("mfccProfileBadge").innerText = "Clean Separated Speech Timbre";
    } else {
        profile = currentPipelineData.mfcc_data.speakers[selectVal];
        document.getElementById("mfccProfileBadge").innerText = selectVal + " Isolated Timbre";
    }

    if (!profile) return;

    const container = document.getElementById("mfccHeatmapContainer");
    container.innerHTML = profile.heatmap.map(function(row) {
        const cells = row.values.map(function(val) {
            const norm = Math.min(Math.max((val + 20) / 40.0, 0), 1);
            const r = Math.floor(norm * 240);
            const g = Math.floor((1.0 - Math.abs(norm - 0.5) * 2.0) * 180);
            const b = Math.floor((1.0 - norm) * 255);
            return "<div class=\"mfcc-cell\" style=\"background: rgb(" + r + "," + g + "," + b + ");\" title=\"" + row.coeff + ": " + val + "\"></div>";
        }).join("");
        return "<div class=\"mfcc-row\"><span style=\"width: 26px; color: var(--text-secondary);\">" + row.coeff + "</span><div class=\"mfcc-cells\">" + cells + "</div></div>";
    }).join("");

    const ctxBar = document.getElementById("mfccBarChart").getContext("2d");
    const labels = profile.mean_timbre_vector.map(function(_, i) { return "c" + (i + 1); });
    const data = profile.mean_timbre_vector;

    if (mfccBarChartInst) mfccBarChartInst.destroy();

    mfccBarChartInst = new Chart(ctxBar, {
        type: "bar",
        data: {
            labels: labels,
            datasets: [{
                label: "Mean Cepstral Energy",
                data: data,
                backgroundColor: "#a855f7",
                borderRadius: 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: { grid: { color: "#1a2333" } },
                y: { grid: { color: "#1a2333" } }
            }
        }
    });
}

fetch("/api/headset/status")
    .then(res => res.json())
    .then(function(status) {
        document.getElementById("hardwareMode").innerText = status.configured
            ? "Serial port configured · Verify motor supply before use. Analysis follows recording."
            : "Software demo · Load the sample or upload audio. Headset controls require DHAS_PORT.";
        document.querySelectorAll("#btnRecordHeadset, #btnPlayHeadset, [onclick='testHeadsetChime()']")
            .forEach(button => { button.disabled = !status.configured; });
    })
    .catch(() => { document.getElementById("hardwareMode").innerText = "Headset status unavailable"; });

function testHapticVibe() {
    fetch("/api/haptic/manual_test", {method: "POST"})
        .then(function(res) { return res.json(); })
        .then(function(data) { triggerHapticUiAlert(data.details); })
        .catch(function(err) { alert("Haptic error: " + err); });
}

function testHeadsetChime() {
    fetch("/api/headset/chime", {method: "POST"})
        .then(function(res) { return res.json(); })
        .then(function(data) {
            console.log("Headset Chime:", data);
        })
        .catch(function(err) { alert("Chime error: " + err); });
}

drawRadar();
