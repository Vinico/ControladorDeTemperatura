#pragma once

// ====== EDITE AQUI ======
// Wi-Fi (o ESP32 só funciona em redes 2,4 GHz)
#define WIFI_SSID   "SUA_REDE"
#define WIFI_PASS   "SUA_SENHA"

// Endereço do servidor Python (IP do computador onde o servidor roda)
#define SERVER_URL  "http://192.168.0.10:5000/api/leituras"

// Deve ser igual à API_KEY do servidor
#define API_KEY     "troque-esta-chave"

// Nome que aparece na página para este dispositivo
#define NOME_LOCAL  "Sala de servidores"

// Intervalo entre leituras/envios (milissegundos)
#define INTERVALO_MS 10000

// Pinos
#define PIN_DS18B20 4
#define PIN_CLK     18
#define PIN_DIO     19
