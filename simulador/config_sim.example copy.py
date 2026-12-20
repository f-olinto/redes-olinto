SONDA_ID = "lab1"
TOKEN = "token-lab1-trocar"

SERVIDOR_HOST = "127.0.0.1"
SERVIDOR_PORTA = 5000

INTERVALO_SEG = 30  # mude para 10 ou 5 durante seus testes rápidos

# Pelo menos 4 alvos e pelo menos 2 tipos diferentes (tcp, dns, http)
ALVOS = [
    {
        "nome": "web_teste",
        "tipo": "http",
        "host": "127.0.0.1",
        "porta": 8080,
        "caminho": "/",
        "codigo_esperado": 200,
    },
    {
        "nome": "tcp_web_teste",
        "tipo": "tcp",
        "host": "127.0.0.1",
        "porta": 8080,
    },
    {
        "nome": "tcp_serv_2",
        "tipo": "tcp",
        "host": "127.0.0.1",
        "porta": 8081,
    },
    {
        "nome": "dns_localhost",
        "tipo": "dns",
        "host": "localhost",
    },
]