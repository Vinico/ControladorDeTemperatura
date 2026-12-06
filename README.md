# Monitor de Temperatura com ESP32, DS18B20 e TM1637

Vários ESP32 medem a temperatura (DS18B20), mostram no display local (TM1637) e enviam os dados por Wi-Fi para um servidor Python (Flask + SQLite), que exibe tudo em uma página web com status online/offline e gráfico.

```
ESP32 + DS18B20 + TM1637 ──HTTP POST (JSON)──►  Servidor Flask  ◄──►  Navegador
ESP32 + DS18B20 + TM1637 ──────────────────────►  (SQLite)             (dashboard)
        ... N dispositivos
```

## Estrutura

```
monitor-temperatura/
├── README.md
├── docs/
│   ├── ligacoes.md          # pinagem e esquema de ligação
│   └── atividade.md         # texto explicativo do projeto
├── firmware/
│   ├── platformio.ini       # (opcional) para quem usa PlatformIO
│   └── esp32_temperatura/
│       ├── esp32_temperatura.ino
│       └── config.h         # <- edite Wi-Fi, IP do servidor, nome, pinos
└── servidor/
    ├── app.py               # API + página
    ├── templates/index.html
    ├── static/chart.umd.js  # Chart.js local (funciona sem internet)
    ├── simular_esp32.py     # testa o servidor sem o hardware
    ├── iniciar.sh / .bat    # inicia o servidor (Linux/Mac / Windows)
    ├── temperaturas.service # exemplo de serviço systemd
    └── requirements.txt
```

## Passo a passo

### 1. Servidor

Requer Python 3.9+.

- Linux/Mac: `./servidor/iniciar.sh`
- Windows: dê dois cliques em `servidor\iniciar.bat`

Ou manualmente:

```bash
cd servidor
python3 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Abra `http://localhost:5000`. Para trocar a chave de API: `API_KEY=minha-chave python app.py`
(Windows PowerShell: `$env:API_KEY="minha-chave"; python app.py`).

Variáveis opcionais: `PORTA` (5000), `OFFLINE_APOS` (60 s), `DB_PATH`.

### 2. Testar sem hardware

Com o servidor rodando, em outro terminal:

```bash
cd servidor
python simular_esp32.py
```

Três dispositivos simulados aparecem na página.

### 3. Montar o circuito

Veja `docs/ligacoes.md`. Resumo: DS18B20 no GPIO 4 (com resistor 4,7 kΩ entre DATA e 3V3), TM1637 em CLK = GPIO 18 e DIO = GPIO 19.

### 4. Gravar o firmware

**Arduino IDE**
1. Instale o suporte a ESP32 (*esp32 by Espressif*) no Gerenciador de Placas.
2. Instale as bibliotecas: `OneWire`, `DallasTemperature` e `TM1637` (de Avishay Orpaz).
3. Abra `firmware/esp32_temperatura/esp32_temperatura.ino`.
4. Edite `config.h`: Wi-Fi, `SERVER_URL` (IP do computador do servidor), `API_KEY` e `NOME_LOCAL`.
5. Selecione a placa *ESP32 Dev Module* e envie.

**PlatformIO:** abra a pasta `firmware/` e use *Upload*.

Descubra o IP do servidor com `ip a` (Linux), `ipconfig` (Windows) ou `ifconfig` (Mac).

### 5. Mais dispositivos

Grave o mesmo firmware em outros ESP32 mudando só o `NOME_LOCAL`. O ID vem do MAC, e cada dispositivo aparece sozinho na página.

## API

| Método | Rota | Descrição |
|---|---|---|
| POST | `/api/leituras` | Recebe leitura (header `X-API-Key`) |
| GET | `/api/dispositivos` | Última leitura e status de cada dispositivo |
| GET | `/api/dispositivos/<id>/historico?horas=24` | Histórico |
| GET | `/` | Dashboard |

Exemplo de envio:

```bash
curl -X POST http://localhost:5000/api/leituras \
  -H "Content-Type: application/json" -H "X-API-Key: troque-esta-chave" \
  -d '{"id":"teste-01","nome":"Teste","temperatura":23.5}'
```

## Solução de problemas

| Sintoma | Solução |
|---|---|
| `-127 °C` / `Err` no display | Confira o resistor de 4,7 kΩ e a ligação no GPIO 4 |
| `85 °C` constante | Problema de alimentação/fios do DS18B20 |
| `HTTP -1` no Serial | Servidor inacessível: confira IP, porta e firewall |
| `HTTP 401` | `API_KEY` diferente entre firmware e servidor |
| Não conecta ao Wi-Fi | Use rede 2,4 GHz |
| Display apagado/estranho | Confira CLK/DIO; alimente o módulo pelo 5 V (VIN) |

## Segurança

A chave de API trafega sem criptografia em HTTP: use apenas em rede local confiável. Para expor na internet, use um proxy reverso com HTTPS. Troque a chave padrão.

## Ideias futuras

Alertas (e-mail/Telegram), MQTT, OTA, deep sleep com bateria, WiFiManager, buffer offline no ESP32.
