/*
 * Smart Hearing Assistive System - High-Speed Haptic Headset Driver
 * Microcontroller: Arduino Nano / ESP32 / Teensy
 * Driver IC: DRV2605L (I2C) or direct high-frequency MOSFET PWM (pin 9/10) to ERM/LRA motors
 *
 * Protocol from Python over Serial (115200 baud):
 * Format: "HAPTIC:<intensity>:<duration_ms>:<pattern>\n"
 * Example: "HAPTIC:255:350:PULSE_RAPID\n"
 */

#define HAPTIC_MOTOR_PIN 9   // PWM capable pin for vibration motor MOSFET gate
#define LED_INDICATOR_PIN 13

void setup() {
  Serial.begin(115200);
  pinMode(HAPTIC_MOTOR_PIN, OUTPUT);
  pinMode(LED_INDICATOR_PIN, OUTPUT);
  analogWrite(HAPTIC_MOTOR_PIN, 0);
  digitalWrite(LED_INDICATOR_PIN, LOW);
  
  // Power-on test buzz
  triggerRapidHaptic(200, 100);
}

void loop() {
  if (Serial.available() > 0) {
    String command = Serial.readStringUntil('\n');
    command.trim();

    if (command.startsWith("HAPTIC:")) {
      // Parse parameters
      int firstColon = command.indexOf(':');
      int secondColon = command.indexOf(':', firstColon + 1);
      int thirdColon = command.indexOf(':', secondColon + 1);

      int intensity = command.substring(firstColon + 1, secondColon).toInt();
      int duration = command.substring(secondColon + 1, thirdColon).toInt();
      String pattern = (thirdColon != -1) ? command.substring(thirdColon + 1) : "PULSE";

      if (pattern == "EMERGENCY_DOUBLE_PULSE") {
        // High speed double blast for sirens / car horns
        triggerRapidHaptic(255, 120);
        delay(60);
        triggerRapidHaptic(255, 180);
      } else {
        triggerRapidHaptic(intensity, duration);
      }
    }
  }
}

void triggerRapidHaptic(int intensity, int duration_ms) {
  digitalWrite(LED_INDICATOR_PIN, HIGH);
  analogWrite(HAPTIC_MOTOR_PIN, constrain(intensity, 0, 255));
  delay(duration_ms);
  analogWrite(HAPTIC_MOTOR_PIN, 0);
  digitalWrite(LED_INDICATOR_PIN, LOW);
}
