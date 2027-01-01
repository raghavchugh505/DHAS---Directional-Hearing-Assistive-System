#include <Arduino.h>
#include <driver/i2s.h>

#define PIN_SCK 14
#define PIN_WS 15
#define PIN_MIC_R 16
#define PIN_MIC_L 17

void setup() {
  Serial.begin(115200);
  delay(1000);
  
  i2s_config_t cfg0 = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = 16000,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 4,
    .dma_buf_len = 64,
    .use_apll = false
  };
  i2s_pin_config_t pins0 = {
    .bck_io_num = PIN_SCK,
    .ws_io_num = PIN_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = PIN_MIC_R
  };
  i2s_driver_install(I2S_NUM_0, &cfg0, 0, NULL);
  i2s_set_pin(I2S_NUM_0, &pins0);
}

void loop() {
  int32_t buf[8];
  size_t bytes = 0;
  i2s_read(I2S_NUM_0, buf, sizeof(buf), &bytes, portMAX_DELAY);
  for (int i = 0; i < 4; i++) {
    Serial.print("SAMP ");
    Serial.print(i);
    Serial.print(": 0x");
    Serial.print((uint32_t)buf[i], HEX);
    Serial.print(" (");
    Serial.print((int32_t)buf[i]);
    Serial.println(")");
  }
  delay(500);
}
