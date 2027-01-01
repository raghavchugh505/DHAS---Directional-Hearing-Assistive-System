/*
 * ==============================================================================
 * DHAS UNIFIED HEADSET FIRMWARE (Schematic v6)
 * ==============================================================================
 * Controls:
 * 1. Haptic Vibration Motor (GPIO 7) - Emergency Double Pulse & Manual Alerts
 * 2. 4-Channel INMP441 Microphone Capture (I2S0 GPIO16, I2S1 GPIO17)
 * 3. MAX98357A Stereo I2S Audio Playback (GPIO18 DOUT, GPIO14 SCK, GPIO15 WS)
 * 4. High-Speed Serial Bridge to Python (115200 baud)
 * ==============================================================================
 */

#include <Arduino.h>
#include <driver/i2s.h>

// --- PIN DEFINITIONS ---
#define PIN_HAPTIC      7
#define PIN_SCK        14
#define PIN_WS         15
#define PIN_DOUT       18
#define PIN_MIC_R      16
#define PIN_MIC_L      17

#define SAMPLE_RATE    16000
#define BUFFER_LEN       256

// Playback buffer
int16_t tx_buf[BUFFER_LEN * 2];

// Volume scale (35% prevents MAX98357A clipping)
#define VOLUME_PERCENT 35

void triggerHaptic(int intensity, int duration_ms) {
  digitalWrite(PIN_HAPTIC, HIGH);
  delay(duration_ms);
  digitalWrite(PIN_HAPTIC, LOW);
}

// Fast inline clamp to prevent two's complement sign-wraparound (eliminates robotic gibberish/static)
static inline int16_t toInt16(int32_t s) {
  int32_t v = s >> 14; // +12dB clean gain for speech
  if (v > 32767) return 32767;
  if (v < -32768) return -32768;
  return (int16_t)v;
}

// -------------------------------------------------------------
// I2S Setup
// -------------------------------------------------------------
void setupI2SSpeakers() {
  i2s_driver_uninstall(I2S_NUM_0);
  
  i2s_config_t tx_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 4,
    .dma_buf_len = BUFFER_LEN,
    .use_apll = false,
    .tx_desc_auto_clear = true
  };
  i2s_pin_config_t tx_pins = {
    .bck_io_num = PIN_SCK,
    .ws_io_num = PIN_WS,
    .data_out_num = PIN_DOUT,
    .data_in_num = I2S_PIN_NO_CHANGE
  };
  i2s_driver_install(I2S_NUM_0, &tx_cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &tx_pins);
}

void setupI2SMics() {
  // Uninstall both controllers first
  i2s_driver_uninstall(I2S_NUM_0);
  i2s_driver_uninstall(I2S_NUM_1);

  // I2S0 Master (Right cup mics) - Generates bit clock on GPIO 14 and WS on GPIO 15
  i2s_config_t i2s0_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = BUFFER_LEN,
    .use_apll = false
  };
  i2s_pin_config_t i2s0_pins = {
    .bck_io_num = PIN_SCK,
    .ws_io_num = PIN_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = PIN_MIC_R
  };
  i2s_driver_install(I2S_NUM_0, &i2s0_cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &i2s0_pins);

  // I2S1 Slave (Left cup mics) - Receives shared bit clock on GPIO 14 and WS on GPIO 15
  i2s_config_t i2s1_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_SLAVE | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = BUFFER_LEN,
    .use_apll = false
  };
  i2s_pin_config_t i2s1_pins = {
    .bck_io_num = PIN_SCK,    // GPIO 14 (Shared Clock from I2S0 & Mic array)
    .ws_io_num = PIN_WS,      // GPIO 15 (Shared WS from I2S0 & Mic array)
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = PIN_MIC_L  // GPIO 17 (Left Cup Data)
  };
  i2s_driver_install(I2S_NUM_1, &i2s1_cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_1, &i2s1_pins);
}

// Play pleasant confirmation chime
void playChime() {
  setupI2SSpeakers();
  const float notes[] = {523.25, 659.25, 783.99}; // C5, E5, G5
  for (int n = 0; n < 3; n++) {
    float freq = notes[n];
    float phase = 0.0f;
    float phase_inc = 2.0f * PI * freq / SAMPLE_RATE;
    int samples = SAMPLE_RATE * 0.12; // 120ms
    size_t written = 0;
    while (samples > 0) {
      int chunk = min(BUFFER_LEN, samples);
      for (int i = 0; i < chunk; i++) {
        int16_t val = (int16_t)(sin(phase) * 5000.0f);
        phase += phase_inc;
        tx_buf[i * 2] = val;
        tx_buf[i * 2 + 1] = val;
      }
      i2s_write(I2S_NUM_0, tx_buf, chunk * 2 * sizeof(int16_t), &written, portMAX_DELAY);
      samples -= chunk;
    }
  }
}

// -------------------------------------------------------------
// Record 4 Mics and Stream to Python
// -------------------------------------------------------------
void recordAndStream(int duration_ms) {
  setupI2SMics();

  // Flush initial 100ms so microphone power-up transients & DC bias settle
  int32_t flush_buf[128];
  size_t bytes_flushed = 0;
  for (int f = 0; f < 8; f++) {
    i2s_read(I2S_NUM_0, flush_buf, sizeof(flush_buf), &bytes_flushed, 50);
    i2s_read(I2S_NUM_1, flush_buf, sizeof(flush_buf), &bytes_flushed, 50);
  }

  int total_samples = (SAMPLE_RATE * duration_ms) / 1000;
  int32_t raw0[BUFFER_LEN];
  int32_t raw1[BUFFER_LEN];
  int16_t tx_packet[BUFFER_LEN * 2]; // Up to (BUFFER_LEN / 2) frames of 4 channels = BUFFER_LEN * 2 int16

  Serial.printf("REC_START:%d\n", total_samples * 4 * (int)sizeof(int16_t));
  Serial.flush();

  int samples_left = total_samples;
  unsigned long start_rec = millis();
  unsigned long max_duration = (unsigned long)(duration_ms * 3) + 5000;

  while (samples_left > 0 && (millis() - start_rec < max_duration)) {
    // Read an even number of 32-bit samples (stereo frame = 2 samples)
    int chunk = min(BUFFER_LEN, samples_left * 2);
    chunk = (chunk / 2) * 2;
    if (chunk < 2) break;

    size_t b0 = 0, b1 = 0;
    i2s_read(I2S_NUM_0, raw0, chunk * sizeof(int32_t), &b0, 100);
    i2s_read(I2S_NUM_1, raw1, chunk * sizeof(int32_t), &b1, 100);

    int count0 = b0 / sizeof(int32_t);
    int count1 = b1 / sizeof(int32_t);
    int valid = (min(count0, count1) / 2) * 2;

    if (valid < 2) {
      delayMicroseconds(500);
      continue;
    }

    int tx_count = 0;
    for (int i = 0; i < valid; i += 2) {
      tx_packet[tx_count++] = toInt16(raw0[i]);     // Ch 0: Right Cup Front
      tx_packet[tx_count++] = toInt16(raw0[i + 1]); // Ch 1: Right Cup Rear
      tx_packet[tx_count++] = toInt16(raw1[i]);     // Ch 2: Left Cup Front
      tx_packet[tx_count++] = toInt16(raw1[i + 1]); // Ch 3: Left Cup Rear
    }

    // Write whole block at once for maximum USB-CDC throughput with zero buffer overruns
    if (tx_count > 0) {
      Serial.write((uint8_t*)tx_packet, tx_count * sizeof(int16_t));
    }

    samples_left -= (valid / 2);
  }

  Serial.flush();
  Serial.println("\nREC_END");

  // Re-enable speakers after recording
  i2s_driver_uninstall(I2S_NUM_0);
  i2s_driver_uninstall(I2S_NUM_1);
  setupI2SSpeakers();
}

// -------------------------------------------------------------
// Play Audio Sent from Python over Serial
// -------------------------------------------------------------
void receiveAndPlay(int num_bytes) {
  setupI2SSpeakers();
  delay(20);
  Serial.println("PLAY_READY");

  int bytes_remaining = num_bytes;
  size_t written = 0;
  unsigned long last_read = millis();

  while (bytes_remaining > 0) {
    if (Serial.available() > 0) {
      int to_read = min((int)sizeof(tx_buf), bytes_remaining);
      int bytes_read = Serial.readBytes((char*)tx_buf, to_read);
      if (bytes_read > 0) {
        last_read = millis();
        int sample_count = bytes_read / sizeof(int16_t);
        for (int i = 0; i < sample_count; i++) {
          tx_buf[i] = (int16_t)(((int32_t)tx_buf[i] * VOLUME_PERCENT) / 100);
        }
        i2s_write(I2S_NUM_0, tx_buf, bytes_read, &written, portMAX_DELAY);
        bytes_remaining -= bytes_read;
      }
    } else {
      if (millis() - last_read > 2000) {
        // Serial idle timeout: exit to prevent locking up
        break;
      }
      delay(1);
    }
  }
  Serial.println("PLAY_DONE");
}

void setup() {
  Serial.begin(921600);
  delay(500);

  pinMode(PIN_HAPTIC, OUTPUT);
  digitalWrite(PIN_HAPTIC, LOW);

  setupI2SSpeakers();

  // Boot tick
  triggerHaptic(255, 60);

  Serial.println("DHAS_HEADSET_ONLINE");
}

void loop() {
  if (Serial.available() > 0) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.length() == 0) return;

    if (cmd.startsWith("HAPTIC:")) {
      int c1 = cmd.indexOf(':');
      int c2 = cmd.indexOf(':', c1 + 1);
      int c3 = cmd.indexOf(':', c2 + 1);

      int duration = (c2 != -1 && c3 != -1) ? cmd.substring(c2 + 1, c3).toInt() : 350;
      String pattern = (c3 != -1) ? cmd.substring(c3 + 1) : "PULSE";

      if (pattern == "EMERGENCY_DOUBLE_PULSE") {
        triggerHaptic(255, 120);
        delay(60);
        triggerHaptic(255, 180);
      } else {
        triggerHaptic(255, duration);
      }
      Serial.println("HAPTIC_ACK");
    }
    else if (cmd.startsWith("RECORD:")) {
      int duration_ms = cmd.substring(7).toInt();
      if (duration_ms <= 0) duration_ms = 3000;
      recordAndStream(duration_ms);
    }
    else if (cmd.startsWith("PLAY:")) {
      int num_bytes = cmd.substring(5).toInt();
      receiveAndPlay(num_bytes);
    }
    else if (cmd == "CHIME") {
      playChime();
      Serial.println("CHIME_DONE");
    }
    else if (cmd == "PING") {
      Serial.println("PONG");
    }
  }
}
