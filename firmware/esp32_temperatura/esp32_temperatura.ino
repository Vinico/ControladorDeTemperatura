/*
  Monitor de Temperatura - ESP32 + DS18B20 + TM1637
  Lê a temperatura, mostra no display e envia ao servidor via HTTP (JSON).
  Configurações em config.h
*/
#include <WiFi.h>
#include <HTTPClient.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <TM1637Display.h>
#include "config.h"

OneWire oneWire(PIN_DS18B20);
DallasTemperature sensor(&oneWire);
TM1637Display display(PIN_CLK, PIN_DIO);

String deviceId;
unsigned long ultimoCiclo = 0;

String gerarId() {
  String mac = WiFi.macAddress();   // AA:BB:CC:DD:EE:FF
  mac.replace(":", "");
  return "esp32-" + mac;
}

void mostrarTemperatura(float t) {
  int valor = (int) round(t * 10.0f);              // 25.3 -> 253
  // 0b00100000 acende o ponto decimal do 3º dígito (ex.: " 25.3")
  display.showNumberDecEx(valor, 0b00100000, false, 4, 0);
}

void mostrarErro() {
  const uint8_t err[] = { 0x79, 0x50, 0x50, 0x00 };  // "Err "
  display.setSegments(err);
}

void conectarWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long inicio = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - inicio < 10000) {
    delay(250);
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("Wi-Fi conectado: " + WiFi.localIP().toString());
  } else {
    Serial.println("Wi-Fi indisponível (display continua funcionando)");
  }
}

bool enviarLeitura(float t) {
  if (WiFi.status() != WL_CONNECTED) return false;

  HTTPClient http;
  http.setTimeout(5000);
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-API-Key", API_KEY);

  String corpo = "{\"id\":\"" + deviceId + "\","
                 "\"nome\":\"" + String(NOME_LOCAL) + "\","
                 "\"temperatura\":" + String(t, 2) + "}";

  int codigo = http.POST(corpo);
  http.end();
  Serial.printf("POST -> HTTP %d\n", codigo);
  return codigo == 201;
}

void setup() {
  Serial.begin(115200);
  display.setBrightness(5);          // 0 a 7
  sensor.begin();

  WiFi.mode(WIFI_STA);
  deviceId = gerarId();
  Serial.println("ID do dispositivo: " + deviceId);

  conectarWiFi();
}

void loop() {
  if (ultimoCiclo != 0 && millis() - ultimoCiclo < INTERVALO_MS) return;
  ultimoCiclo = millis();

  sensor.requestTemperatures();
  float t = sensor.getTempCByIndex(0);

  if (t == DEVICE_DISCONNECTED_C || t < -55 || t > 125) {
    Serial.println("Erro: sensor não encontrado");
    mostrarErro();
    return;
  }

  Serial.printf("Temperatura: %.2f C\n", t);
  mostrarTemperatura(t);             // o display funciona mesmo sem rede

  conectarWiFi();                    // tenta reconectar se necessário
  enviarLeitura(t);
}
