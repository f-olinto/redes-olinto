
WIFI_SSID = "NOME_DO_WIFI_2_4GHZ"
WIFI_SENHA = "SENHA_DO_WIFI"

SONDA_ID = "lab1"
TOKEN = "token-lab1-trocar"

# IP do PC onde roda servidor/servidor_tcp
SERVIDOR_HOST = "192.168.1.50"
SERVIDOR_PORTA = 5000

INTERVALO_SEG = 30  

# Pinos da BitDogLab
PINO_MATRIZ = 7
PINO_LED_R = 13
PINO_LED_G = 11
PINO_LED_B = 12
PINO_BOTAO_A = 5
PINO_BUZZER = 21

MAPA_MATRIZ = list(range(25))

# Minimo: 4 alvos de pelo menos 2 tipos (tcp, dns, http)
ALVOS = [
    {
        "nome": "web_teste",
        "tipo": "http",
        "host": "192.168.1.50",
        "porta": 8080,
        "caminho": "/",
        "codigo_esperado": 200,
    },
    {
        "nome": "tcp_web_teste",
        "tipo": "tcp",
        "host": "192.168.1.50",
        "porta": 8080,
    },
    {
        "nome": "tcp_serv_2",
        "tipo": "tcp",
        "host": "192.168.1.50",
        "porta": 8081,
    },
    {
        "nome": "dns_teste",
        "tipo": "dns",
        "host": "example.com",
    },
]