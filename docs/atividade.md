# Monitoramento de Temperatura com ESP32

**O problema.** Em ambientes como salas de servidores, laboratórios, câmaras frias ou estufas, a temperatura precisa ficar dentro de uma faixa segura. Medir isso manualmente, com um termômetro comum, é trabalhoso e não deixa histórico. Além disso, ninguém percebe quando a temperatura sai do normal, e um problema pode passar despercebido por horas. Falta uma forma barata e automática de acompanhar a temperatura de vários locais ao mesmo tempo.

**Quem resolverá o problema.** O projeto será desenvolvido pelo grupo formado por [nome 1], [nome 2], [nome 3] e [nome 4]. As tarefas serão divididas entre montagem do circuito, programação do ESP32 e desenvolvimento do servidor e da página web.

**Como será resolvido.** Cada ponto de medição terá um ESP32 ligado a um sensor DS18B20, que mede a temperatura, e a um display TM1637, que mostra o valor no próprio local. A cada 10 segundos, o ESP32 lê o sensor, atualiza o display e envia a leitura pela rede Wi-Fi a um servidor feito em Python. O servidor guarda as leituras em um banco de dados e identifica cada ESP32 por um código único. Assim, vários dispositivos podem ser conectados sem alterar o servidor. Uma página web mostra a temperatura atual de cada dispositivo, se ele está online ou offline e um gráfico com o histórico.

**Recursos necessários.** ESP32; sensor DS18B20 com resistor de 4,7 kΩ; display TM1637; protoboard e jumpers; fonte ou cabo USB de 5 V; rede Wi-Fi; um computador ou Raspberry Pi para o servidor. No software: Arduino IDE (C++) com as bibliotecas OneWire, DallasTemperature e TM1637, e Python com Flask e SQLite.

**Quem utilizará o recurso desenvolvido.** Técnicos de TI, responsáveis por laboratórios, produtores rurais, comércios que armazenam produtos refrigerados e qualquer pessoa que precise acompanhar a temperatura de um ambiente. Quem está no local vê o valor no display, e quem está longe acompanha pela página web.
