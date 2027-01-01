#define MOTOR_PIN 7

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("=== Vibration Motor Test on GPIO 7 ===");
  
  pinMode(MOTOR_PIN, OUTPUT);
}

void loop() {
  Serial.println(">>> MOTOR ON (Vibrating) <<<");
  digitalWrite(MOTOR_PIN, HIGH);
  delay(1000);  // Buzz for 1 second

  Serial.println("--- MOTOR OFF ---");
  digitalWrite(MOTOR_PIN, LOW);
  delay(1000);  // Pause for 1 second
}