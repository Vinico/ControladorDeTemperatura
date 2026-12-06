# Ligações

## DS18B20

| DS18B20 | ESP32 |
|---|---|
| VDD (vermelho) | 3V3 |
| GND (preto) | GND |
| DATA (amarelo/branco) | GPIO 4 |

Resistor de **4,7 kΩ entre DATA e 3V3** (obrigatório).

## TM1637

| TM1637 | ESP32 |
|---|---|
| VCC | 3V3 (ou 5V/VIN se instável) |
| GND | GND |
| CLK | GPIO 18 |
| DIO | GPIO 19 |

## Esquema

```
ESP32 3V3 ──┬──────────── DS18B20 VDD
            │
          [4,7k]
            │
ESP32 GPIO4 ┴──────────── DS18B20 DATA
ESP32 GND  ─────────────── DS18B20 GND

ESP32 GPIO18 ──────────── TM1637 CLK
ESP32 GPIO19 ──────────── TM1637 DIO
ESP32 3V3    ──────────── TM1637 VCC
ESP32 GND    ──────────── TM1637 GND
```

Evite os GPIO 0, 2, 12 e 15 (boot) e 34–39 (somente entrada). Se mudar os pinos, ajuste `config.h`.
