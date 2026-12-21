Netsonda - Monitoramento de rede com BitDoglab

Aluno: Felipe Pinheiro Medeiros Olinto
Redes de computadores IFRN 2026.2



Protocolos JSON 
    1- Autenticação da (Sonda -> Servidor):
        {"tipo": "hello", "sonda": "lab1", "token": "SEU_TOKEN_AQUI", "versao": "sim-1.0"}

        Resposta:{"tipo": "hello_ok", "sonda": "lab1"}

    2- Medição de Status (Sonda -> Servidor): 
        {
    "tipo": "medicao",
    "sonda": "lab1",
    "alvo": "web_teste",
    "protocolo": "http",
    "destino": "127.0.0.1:8080/",
    "ok": true,
    "latencia_ms": 4.82,
    "detalhe": "HTTP 200",
    "ts_epoch": 1766083200 
        }

        Resposta: {"tipo": "ack", "alvo": "web_teste"}

 
── .env.example              # modelo de variáveis (sem senhas reais)
├── .gitignore                # ignora .env, config_sim.py, config.py, *.db, .venv/
├── requirements.txt          # flask, requests (para API, bot e script)
├── README.md                 # arquitetura, protocolo, execução e aviso de uso de IA
├── simulador/
│   ├── config_sim.example.py # modelo de configuração da sonda
│   ├── config_sim.py         # (FORA do Git) seus alvos e token local
│   └── bitdoglab_sim.py      # placa simulada (pronta abaixo)
├── firmware/                 # depois você porta o simulador para MicroPython aqui
│   ├── config.example.py
│   └── main.py
├── servidor/
│   ├── servidor_teste.py     # servidor mínimo para validar o Passo 2 agora
│   ├── servidor_tcp.py       # servidor TCP concorrente definitivo
│   ├── db.py                 # camada SQLite (sondas, alvos, medicoes, incidentes)
│   └── api.py                # API REST em Flask
├── bot/
│   └── bot.py                # bot Telegram (long polling + cliente da API REST)
└── scripts/
    └── relatorio_24h.py      # script de relatório CSV/HTML pronto para cron