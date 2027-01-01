/*
 * ==============================================================================
 * DHAS UNIFIED HEADSET FIRMWARE (Production v6.2)
 * ==============================================================================
 * 1. Haptic Vibration Motor: GPIO 7
 * 2. 4-Channel INMP441 Microphones: I2S0 GPIO 16 (Right), I2S1 GPIO 17 (Left), SCK GPIO 14, WS GPIO 15
 * 3. MAX98357A Speaker Amplifier: I2S0 DOUT GPIO 18, SCK GPIO 14, WS GPIO 15
 * 4. High-Speed Serial: 921600 Baud
 * ==============================================================================
 */

#include <Arduino.h>
#include <driver/i2s.h>
#include <driver/gpio.h>
#include <soc/gpio_sig_map.h>
#include <soc/i2s_periph.h>
#include <esp_rom_gpio.h>

#define PIN_HAPTIC      7
#define PIN_SCK        14
#define PIN_WS         15
#define PIN_DOUT       18
#define PIN_MIC_R      16
#define PIN_MIC_L      17

#define SAMPLE_RATE    16000
#define BUFFER_LEN       256

static bool i2s0_installed = false;
static bool i2s1_installed = false;

static void uninstallAllI2S() {
  if (i2s1_installed) {
    i2s_driver_uninstall(I2S_NUM_1);
    i2s1_installed = false;
  }
  if (i2s0_installed) {
    i2s_driver_uninstall(I2S_NUM_0);
    i2s0_installed = false;
  }
}

// Playback buffers (32-bit slot width guaranteed to lock MAX98357A internal PLL)
int32_t tx_buf32[BUFFER_LEN * 2];
int16_t rx_serial_buf[BUFFER_LEN * 2];

// Boot and alert vibration
void triggerHaptic(int intensity, int duration_ms) {
  digitalWrite(PIN_HAPTIC, HIGH);
  delay(duration_ms);
  digitalWrite(PIN_HAPTIC, LOW);
}

// Per-channel DC-blocking high-pass filter (~10 Hz @ 16 kHz) + clean 16-bit PCM scaling
static int32_t dc_est[4] = {0, 0, 0, 0};

static inline int16_t toInt16(int32_t s, int ch) {
  int32_t x = s >> 15;
  dc_est[ch] += (x - dc_est[ch]) >> 8;
  int32_t v = x - dc_est[ch];
  if (v > 32767) return 32767;
  if (v < -32768) return -32768;
  return (int16_t)v;
}

// -------------------------------------------------------------
// I2S Setup: Speakers (Master TX, 32-bit Slot)
// -------------------------------------------------------------
void setupI2SSpeakers() {
  uninstallAllI2S();

  i2s_config_t tx_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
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
  i2s0_installed = true;
}

// -------------------------------------------------------------
// I2S Setup: 4-Channel Microphones (I2S1 Slave RX first, then I2S0 Master RX)
// -------------------------------------------------------------
void setupI2SMics() {
  uninstallAllI2S();

  // 1. Install I2S1 Slave FIRST so I2S0 Master owns and drives PIN_SCK/PIN_WS
  i2s_config_t i2s1_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_SLAVE | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 12,
    .dma_buf_len = BUFFER_LEN,
    .use_apll = false
  };
  i2s_pin_config_t i2s1_pins = {
    .bck_io_num = PIN_SCK,
    .ws_io_num = PIN_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = PIN_MIC_L
  };
  i2s_driver_install(I2S_NUM_1, &i2s1_cfg, 0, NULL);
  i2s_set_pin(I2S_NUM_1, &i2s1_pins);
  i2s1_installed = true;

  // 2. Install I2S0 Master SECOND (generates BCLK on GPIO 14 and WS on GPIO 15)
  i2s_config_t i2s0_cfg = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 12,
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
  i2s0_installed = true;

  // 3. Enable INPUT+OUTPUT loopback on shared clock pins so I2S1 Slave sees I2S0 Master clocks internally
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[PIN_SCK]);
  PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[PIN_WS]);
  esp_rom_gpio_connect_out_signal(PIN_SCK, i2s_periph_signal[0].m_rx_bck_sig, false, false);
  esp_rom_gpio_connect_out_signal(PIN_WS,  i2s_periph_signal[0].m_rx_ws_sig,  false, false);
  esp_rom_gpio_connect_in_signal(PIN_SCK,  i2s_periph_signal[1].s_rx_bck_sig, false);
  esp_rom_gpio_connect_in_signal(PIN_WS,   i2s_periph_signal[1].s_rx_ws_sig,  false);

  // 4. Restart I2S1 DMA cleanly now that I2S0 Master clocks are live
  i2s_stop(I2S_NUM_1);
  i2s_zero_dma_buffer(I2S_NUM_1);
  i2s_start(I2S_NUM_1);
}

// -------------------------------------------------------------
// Play Chime (3-Note C5 -> E5 -> G5)
// -------------------------------------------------------------
void playChime() {
  setupI2SSpeakers();
  const float notes[] = {523.25, 659.25, 783.99};
  int32_t c_buf[BUFFER_LEN * 2];

  for (int n = 0; n < 3; n++) {
    float freq = notes[n];
    float phase = 0.0f;
    float phase_inc = 2.0f * PI * freq / SAMPLE_RATE;
    int samples = SAMPLE_RATE * 0.15;
    size_t written = 0;

    while (samples > 0) {
      int chunk = min(BUFFER_LEN, samples);
      for (int i = 0; i < chunk; i++) {
        int32_t val32 = ((int32_t)(sin(phase) * 26000.0f)) << 16;
        phase += phase_inc;
        if (phase >= 2.0f * PI) phase -= 2.0f * PI;
        c_buf[i * 2]     = val32;
        c_buf[i * 2 + 1] = val32;
      }
      i2s_write(I2S_NUM_0, c_buf, chunk * 2 * sizeof(int32_t), &written, portMAX_DELAY);
      samples -= chunk;
    }
    delay(20);
  }
}

// -------------------------------------------------------------
// Record 4 Mics and Stream to Laptop
// -------------------------------------------------------------
void recordAndStream(int duration_ms) {
  setupI2SMics();
  for (int c = 0; c < 4; c++) dc_est[c] = 0;

  // Flush ~260ms so INMP441 internal power-up transient settles & DC filter converges
  int32_t raw0[BUFFER_LEN];
  int32_t raw1[BUFFER_LEN];
  int16_t tx_packet[BUFFER_LEN * 2];
  size_t b0_f = 0, b1_f = 0;
  for (int f = 0; f < 32; f++) {
    i2s_read(I2S_NUM_0, raw0, sizeof(raw0), &b0_f, 100);
    i2s_read(I2S_NUM_1, raw1, sizeof(raw1), &b1_f, 100);
    int n_f = min((int)(b0_f / sizeof(int32_t)), (int)(b1_f / sizeof(int32_t)));
    for (int i = 0; i + 1 < n_f; i += 2) {
      toInt16(raw0[i], 0);
      toInt16(raw0[i + 1], 1);
      toInt16(raw1[i], 2);
      toInt16(raw1[i + 1], 3);
    }
  }

  int total_samples = (SAMPLE_RATE * duration_ms) / 1000;

  Serial.printf("REC_START:%d\n", total_samples * 4 * (int)sizeof(int16_t));
  Serial.flush();

  int samples_left = total_samples;
  unsigned long start_rec = millis();
  unsigned long max_duration = (unsigned long)(duration_ms * 2) + 5000;

  while (samples_left > 0 && (millis() - start_rec < max_duration)) {
    int chunk = min(BUFFER_LEN, samples_left * 2);
    chunk = (chunk / 2) * 2;
    if (chunk < 2) break;

    size_t b0 = 0, b1 = 0;
    i2s_read(I2S_NUM_0, raw0, chunk * sizeof(int32_t), &b0, 200);
    i2s_read(I2S_NUM_1, raw1, chunk * sizeof(int32_t), &b1, 200);

    int count0 = b0 / sizeof(int32_t);
    int count1 = b1 / sizeof(int32_t);
    int valid = (min(count0, count1) / 2) * 2;

    if (valid < 2) {
      delayMicroseconds(500);
      continue;
    }

    int tx_count = 0;
    for (int i = 0; i < valid; i += 2) {
      tx_packet[tx_count++] = toInt16(raw0[i], 0);     // Ch 0: Right Front
      tx_packet[tx_count++] = toInt16(raw0[i + 1], 1); // Ch 1: Right Rear
      tx_packet[tx_count++] = toInt16(raw1[i], 2);     // Ch 2: Left Front
      tx_packet[tx_count++] = toInt16(raw1[i + 1], 3); // Ch 3: Left Rear
    }

    if (tx_count > 0) {
      Serial.write((uint8_t*)tx_packet, tx_count * sizeof(int16_t));
    }

    samples_left -= (valid / 2);
  }

  Serial.flush();
  Serial.println("\nREC_END");

  setupI2SSpeakers();
}

// -------------------------------------------------------------
// Play Audio Received from Python (Flow-Controlled REQ Chunks)
// -------------------------------------------------------------
void receiveAndPlay(int num_bytes) {
  setupI2SSpeakers();
  delay(30);
  Serial.println("PLAY_READY");

  int bytes_remaining = num_bytes;
  size_t written = 0;
  unsigned long last_read = millis();

  while (bytes_remaining > 0) {
    int chunk_size = min((int)sizeof(rx_serial_buf), bytes_remaining);
    Serial.printf("REQ:%d\n", chunk_size);
    Serial.flush();

    int read_total = 0;
    unsigned long wait_chunk = millis();
    while (read_total < chunk_size && (millis() - wait_chunk < 2500)) {
      if (Serial.available() > 0) {
        int r = Serial.readBytes(((char*)rx_serial_buf) + read_total, chunk_size - read_total);
        if (r > 0) {
          read_total += r;
          wait_chunk = millis();
        }
      } else {
        delayMicroseconds(200);
      }
    }

    if (read_total == 0) break; // timeout

    int samples_count = read_total / sizeof(int16_t);
    for (int i = 0; i < samples_count; i++) {
      tx_buf32[i] = ((int32_t)rx_serial_buf[i]) << 16;
    }

    i2s_write(I2S_NUM_0, tx_buf32, samples_count * sizeof(int32_t), &written, portMAX_DELAY);
    bytes_remaining -= read_total;
  }

  Serial.println("PLAY_DONE");
}

void setup() {
  Serial.begin(2000000); // 2 Mbps high-speed serial (128 KB/s 4-ch audio needs >1.3 Mbps)
  delay(500);

  pinMode(PIN_HAPTIC, OUTPUT);
  digitalWrite(PIN_HAPTIC, LOW);

  setupI2SSpeakers();

  // Quick tactile boot pulse (60ms) to confirm board is online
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
    else if (cmd == "STOP") {
      digitalWrite(PIN_HAPTIC, LOW);
    }
    else if (cmd == "MIC_DIAG") {
      int32_t dbuf0[256], dbuf1[256];
      size_t db0 = 0, db1 = 0;

      // Test 1: I2S0 alone (wait 80ms for INMP441 wakeup)
      uninstallAllI2S();
      i2s_config_t cfg0 = {
        .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
        .sample_rate = SAMPLE_RATE,
        .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
        .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count = 4,
        .dma_buf_len = 256,
        .use_apll = false
      };
      i2s_pin_config_t pin0 = { .bck_io_num = PIN_SCK, .ws_io_num = PIN_WS, .data_out_num = I2S_PIN_NO_CHANGE, .data_in_num = PIN_MIC_R };
      i2s_driver_install(I2S_NUM_0, &cfg0, 0, NULL);
      i2s_set_pin(I2S_NUM_0, &pin0);
      i2s0_installed = true;
      for (int f = 0; f < 6; f++) i2s_read(I2S_NUM_0, dbuf0, sizeof(dbuf0), &db0, 100);
      Serial.printf("T1_I2S0_R: b0=%d s0=%ld s1=%ld s2=%ld s3=%ld\n", (int)db0, (long)dbuf0[0], (long)dbuf0[1], (long)dbuf0[2], (long)dbuf0[3]);

      // Test 2: I2S1 alone as Master (wait 80ms)
      uninstallAllI2S();
      i2s_pin_config_t pin1m = { .bck_io_num = PIN_SCK, .ws_io_num = PIN_WS, .data_out_num = I2S_PIN_NO_CHANGE, .data_in_num = PIN_MIC_L };
      i2s_driver_install(I2S_NUM_1, &cfg0, 0, NULL);
      i2s_set_pin(I2S_NUM_1, &pin1m);
      i2s1_installed = true;
      for (int f = 0; f < 6; f++) i2s_read(I2S_NUM_1, dbuf1, sizeof(dbuf1), &db1, 100);
      Serial.printf("T2_I2S1_L: b1=%d s0=%ld s1=%ld s2=%ld s3=%ld\n", (int)db1, (long)dbuf1[0], (long)dbuf1[1], (long)dbuf1[2], (long)dbuf1[3]);

      // Test 3: Dual with i2s_periph_signal routing + PIN_INPUT_ENABLE + start order
      uninstallAllI2S();
      i2s_config_t s1_cfg = cfg0;
      s1_cfg.mode = (i2s_mode_t)(I2S_MODE_SLAVE | I2S_MODE_RX);
      i2s_driver_install(I2S_NUM_1, &s1_cfg, 0, NULL);
      i2s_set_pin(I2S_NUM_1, &pin1m);
      i2s1_installed = true;

      i2s_driver_install(I2S_NUM_0, &cfg0, 0, NULL);
      i2s_set_pin(I2S_NUM_0, &pin0);
      i2s0_installed = true;

      PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[PIN_SCK]);
      PIN_INPUT_ENABLE(GPIO_PIN_MUX_REG[PIN_WS]);
      esp_rom_gpio_connect_out_signal(PIN_SCK, i2s_periph_signal[0].m_rx_bck_sig, false, false);
      esp_rom_gpio_connect_out_signal(PIN_WS,  i2s_periph_signal[0].m_rx_ws_sig,  false, false);
      esp_rom_gpio_connect_in_signal(PIN_SCK,  i2s_periph_signal[1].s_rx_bck_sig, false);
      esp_rom_gpio_connect_in_signal(PIN_WS,   i2s_periph_signal[1].s_rx_ws_sig,  false);

      i2s_stop(I2S_NUM_1);
      i2s_zero_dma_buffer(I2S_NUM_1);
      i2s_start(I2S_NUM_1);

      for (int f = 0; f < 6; f++) {
        i2s_read(I2S_NUM_0, dbuf0, sizeof(dbuf0), &db0, 100);
        i2s_read(I2S_NUM_1, dbuf1, sizeof(dbuf1), &db1, 100);
      }
      Serial.printf("T3_DUAL: b0=%d r0=%ld,%ld b1=%d l0=%ld,%ld sigs=(%d,%d->%d,%d)\n",
        (int)db0, (long)dbuf0[0], (long)dbuf0[1],
        (int)db1, (long)dbuf1[0], (long)dbuf1[1],
        (int)i2s_periph_signal[0].m_rx_bck_sig, (int)i2s_periph_signal[0].m_rx_ws_sig,
        (int)i2s_periph_signal[1].s_rx_bck_sig, (int)i2s_periph_signal[1].s_rx_ws_sig);

      setupI2SSpeakers();
      Serial.println("DIAG_END");
    }
    else if (cmd == "PING") {
      Serial.println("PONG");
    }
  }
}
