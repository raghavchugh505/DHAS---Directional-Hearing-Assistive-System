/*
 * ==============================================================================
 * DHAS Headset Speaker Diagnostic & Hardware Test (MAX98357A I2S Amplifier)
 * ==============================================================================
 * Wiring to ESP32-S3:
 *   MAX98357A VIN     --> ESP32 5V (or 3.3V)
 *   MAX98357A GND     --> ESP32 GND
 *   MAX98357A BCLK    --> GPIO 14 (Bit Clock / SCK)
 *   MAX98357A LRC     --> GPIO 15 (Word Select / WS)
 *   MAX98357A DIN     --> GPIO 18 (Serial Data Out / DOUT)
 *   MAX98357A SD_MODE --> Connect to 3.3V or 5V (CRITICAL: If floating, amp is OFF!)
 *   MAX98357A GAIN    --> GND (or floating for default +9dB)
 *   Speaker +/-       --> 4-Ohm or 8-Ohm Speaker Terminals
 * ==============================================================================
 */

#include <Arduino.h>
#include <driver/i2s.h>

#define I2S_PORT        I2S_NUM_0
#define PIN_BCLK        14
#define PIN_LRC         15
#define PIN_DIN         18

#define SAMPLE_RATE     16000
#define BUFFER_LEN        256

int32_t audio_buffer[BUFFER_LEN * 2]; // Stereo (L + R) 32-bit slot buffer

void setupI2S() {
  i2s_driver_uninstall(I2S_PORT);

  // MAX98357A uses an internal PLL clock multiplier that requires 64 BCLK cycles
  // per sample frame (32-bit slot width = 1.024 MHz at 16kHz) to lock reliably.
  i2s_config_t i2s_config = {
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

  i2s_pin_config_t pin_config = {
    .bck_io_num = PIN_BCLK,
    .ws_io_num = PIN_LRC,
    .data_out_num = PIN_DIN,
    .data_in_num = I2S_PIN_NO_CHANGE
  };

  esp_err_t err = i2s_driver_install(I2S_PORT, &i2s_config, 0, NULL);
  if (err != ESP_OK) {
    Serial.printf("[ERROR] Failed to install I2S driver: %d\n", err);
    return;
  }

  err = i2s_set_pin(I2S_PORT, &pin_config);
  if (err != ESP_OK) {
    Serial.printf("[ERROR] Failed to set I2S pins: %d\n", err);
    return;
  }

  Serial.println("[OK] I2S Driver installed and configured on GPIO 14, 15, 18.");
}

// Generates a pure sine tone for duration_ms milliseconds
void playTone(float freq_hz, int duration_ms, float amplitude = 0.85f) {
  float phase = 0.0f;
  float phase_increment = 2.0f * PI * freq_hz / SAMPLE_RATE;
  int total_samples = (SAMPLE_RATE * duration_ms) / 1000;
  int samples_remaining = total_samples;
  size_t bytes_written = 0;

  // Maximum 16-bit signed scale: 32767. Shifted to upper 16 bits of 32-bit I2S slot:
  int32_t peak_val = (int32_t)(32767.0f * amplitude);

  while (samples_remaining > 0) {
    int chunk = min(BUFFER_LEN, samples_remaining);

    for (int i = 0; i < chunk; i++) {
      int32_t sample16 = (int32_t)(sin(phase) * peak_val);
      phase += phase_increment;
      if (phase >= 2.0f * PI) phase -= 2.0f * PI;

      // Shift left by 16 bits so MSB aligns with I2S 32-bit slot
      int32_t sample32 = sample16 << 16;

      audio_buffer[i * 2]     = sample32; // Left Channel
      audio_buffer[i * 2 + 1] = sample32; // Right Channel
    }

    i2s_write(I2S_PORT, audio_buffer, chunk * 2 * sizeof(int32_t), &bytes_written, portMAX_DELAY);
    samples_remaining -= chunk;
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);

  Serial.println("\n=======================================================");
  Serial.println("  DHAS Headset Speaker Diagnostic Test (MAX98357A)     ");
  Serial.println("=======================================================");
  Serial.printf("  BCLK (SCK) : GPIO %d\n", PIN_BCLK);
  Serial.printf("  LRC  (WS)  : GPIO %d\n", PIN_LRC);
  Serial.printf("  DIN  (DOUT): GPIO %d\n", PIN_DIN);
  Serial.println("-------------------------------------------------------");
  Serial.println("  CHECKLIST IF NO SOUND IS HEARD:");
  Serial.println("  1. MAX98357A 'SD_MODE' pin MUST be connected to 3.3V or 5V.");
  Serial.println("     (If SD_MODE is disconnected/floating, the amp is in SHUTDOWN).");
  Serial.println("  2. VIN must receive 5V (or 3.3V), and GND must connect to ESP32 GND.");
  Serial.println("  3. Speaker wires (+ / -) must be tightly secured in terminal block.");
  Serial.println("=======================================================\n");

  setupI2S();
}

void loop() {
  Serial.println(">> Playing 3-Note Confirmation Melody (C5 -> E5 -> G5)...");
  playTone(523.25, 250); // C5
  delay(40);
  playTone(659.25, 250); // E5
  delay(40);
  playTone(783.99, 450); // G5
  delay(600);

  Serial.println(">> Playing High Siren Tone (1000 Hz)...");
  playTone(1000.0, 500);
  delay(300);

  Serial.println(">> Playing Low Warning Tone (440 Hz)...");
  playTone(440.0, 500);
  delay(1500);
}
