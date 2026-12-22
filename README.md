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

 Segurança e Configuração
 
 Nenhuma senha, token do Telegram ou chave de sonda é versionada no repositório. Os arquivos .env, simulador/config_sim.py, firmware/config.py e *.db estão listados no .gitignore.

    É necessário criar o .env a partir do exemplo e preencher tambem os dados do bot do telegram. Bem como criar a partir do exemplo da 'config_sim.example.py' e 'config.example.py' com os alvos, token, wifi e ip de servidor.


    Subindo serviços

    1 - Em dois terminais separados subir:
    python -m http.server 8080
    python -m http.server 8081

    2 - Iniciar o Servidor TCP
    python servidor/servidor_teste.py

    3 - Iniciar o simulador da placa

    python simulador/bitdoglab_sim.py --intervalo 10

    Extra
        Teste de concorrencia com uma segunda sonda: python simulador/bitdoglab_sim.py --sonda lab2 --token token-lab2-trocar --intervalo 12