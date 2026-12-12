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
unsigned long ultimoEnvio = 0;
float ultimaEnviada = -1000;
const unsigned long TEMPO_CONVERSAO_MS = 190;
const unsigned long INTERVALO_MIN_ENVIO_MS = 500;

String gerarId() {
  String mac = WiFi.macAddress();   // AA:BB:CC:DD:EE:FF
  mac.replace(":", "");
  return "esp32-" + mac;
}

void mostrarTemperatura(float t) {
  int valor = (int) round(t);          // 25.7 -> 26
  valor = constrain(valor, -9, 99);    // só há 2 dígitos para o número

  const uint8_t grauC[] = {
    SEG_A | SEG_B | SEG_F | SEG_G,     // º
    SEG_A | SEG_D | SEG_E | SEG_F      // C
  };

  display.showNumberDec(valor, false, 2, 0);  // número nos dígitos 1 e 2
  display.setSegments(grauC, 2, 2);           // "ºC" nos dígitos 3 e 4
}

void mostrarErro() {
  const uint8_t err[] = { 0x79, 0x50, 0x50, 0x00 };  // "Err "
  display.setSegments(err);
}

void manterWiFi() {
  static unsigned long ultimaTentativa = 0;
  if (WiFi.status() == WL_CONNECTED) return;
  if (millis() - ultimaTentativa < 10000) return;
  ultimaTentativa = millis();
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASS);   // não espera conectar
}

bool enviarLeitura(float t) {
  if (WiFi.status() != WL_CONNECTED) return false;

  HTTPClient http;
  http.setConnectTimeout(1000);
  http.setTimeout(1500);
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
  sensor.setResolution(10);          // passos de 0,25 C, ~190 ms por leitura
  sensor.setWaitForConversion(false);
  sensor.requestTemperatures();

  WiFi.mode(WIFI_STA);
  deviceId = gerarId();
  Serial.println("ID do dispositivo: " + deviceId);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

void loop() {
  manterWiFi();

  if (millis() - ultimoCiclo < TEMPO_CONVERSAO_MS) return;
  float t = sensor.getTempCByIndex(0);
  sensor.requestTemperatures();      // já inicia a próxima leitura
  ultimoCiclo = millis();

  if (t == DEVICE_DISCONNECTED_C || t < -55 || t > 125) {
    Serial.println("Erro: sensor não encontrado");
    mostrarErro();
    return;
  }

  mostrarTemperatura(t);             // o display funciona mesmo sem rede

  // envia quando a temperatura muda; sem mudança, a cada INTERVALO_MS
  unsigned long desdeEnvio = millis() - ultimoEnvio;
  bool mudou = fabs(t - ultimaEnviada) >= 0.2f;
  if (WiFi.status() == WL_CONNECTED &&
      ((mudou && desdeEnvio >= INTERVALO_MIN_ENVIO_MS) || desdeEnvio >= INTERVALO_MS)) {
    Serial.printf("Temperatura: %.2f C\n", t);
    enviarLeitura(t);
    ultimaEnviada = t;
    ultimoEnvio = millis();
  }
}
