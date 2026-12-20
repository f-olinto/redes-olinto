"""
Servidor TCP concorrente mínimo (Passo 2) para validar o simulador e o protocolo.
No Passo 3 você adiciona a gravação no SQLite aqui.
"""

import json
import os
import socket
import threading

HOST = "0.0.0.0"
PORTA = 5000

# Provisório para teste local — na versão final leia de .env ou tabela sondas!
TOKENS_VALIDOS = {
    "lab1": os.getenv("TOKEN_LAB1", "token-lab1-trocar"),
    "lab2": os.getenv("TOKEN_LAB2", "token-lab2-trocar"),
}

print_lock = threading.Lock()
conexoes_lock = threading.Lock()
conexoes_ativas = 0


def log(msg: str):
    with print_lock:
        print(msg, flush=True)


def atender_sonda(conn: socket.socket, addr):
    global conexoes_ativas
    sonda_id = None
    arquivo = conn.makefile("r", encoding="utf-8", errors="replace")

    try:
        conn.settimeout(120.0)
        primeira_linha = arquivo.readline()
        if not primeira_linha:
            return

        hello = json.loads(primeira_linha)
        if hello.get("tipo") != "hello":
            conn.sendall(b'{"tipo":"erro","mensagem":"esperado hello primeiro"}\n')
            return

        cand_id = str(hello.get("sonda", ""))
        cand_token = str(hello.get("token", ""))
        if TOKENS_VALIDOS.get(cand_id) != cand_token:
            conn.sendall(b'{"tipo":"erro","mensagem":"token invalido"}\n')
            log(f"[RECUSADO] {addr} tentou autenticar como '{cand_id}'")
            return

        sonda_id = cand_id
        with conexoes_lock:
            conexoes_ativas += 1
            total = conexoes_ativas

        conn.sendall((json.dumps({"tipo": "hello_ok", "sonda": sonda_id}) + "\n").encode("utf-8"))
        log(f"[CONECTADO] sonda='{sonda_id}' de {addr} | ativas={total}")

        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            msg = json.loads(linha)
            if msg.get("tipo") == "medicao":
                st = "OK" if msg.get("ok") else "FALHA"
                log(
                    f"  [{sonda_id}] {msg['alvo']} ({msg['protocolo']}) -> {st} "
                    f"| {msg.get('latencia_ms')} ms | {msg.get('detalhe')}"
                )
                conn.sendall((json.dumps({"tipo": "ack", "alvo": msg["alvo"]}) + "\n").encode("utf-8"))
            else:
                conn.sendall(b'{"tipo":"erro","mensagem":"tipo desconhecido"}\n')
    except (OSError, json.JSONDecodeError) as exc:
        log(f"[ERRO] sonda='{sonda_id or addr}': {exc}")
    finally:
        arquivo.close()
        conn.close()
        if sonda_id is not None:
            with conexoes_lock:
                conexoes_ativas -= 1
                total = conexoes_ativas
            log(f"[DESCONECTADO] sonda='{sonda_id}' | ativas={total}")


def main():
    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    servidor.bind((HOST, PORTA))
    servidor.listen(10)
    servidor.settimeout(1.0)  # permite Ctrl+C funcionar bem no Windows
    log(f"Servidor TCP NetSonda ouvindo em {HOST}:{PORTA}...")

    try:
        while True:
            try:
                conn, addr = servidor.accept()
            except socket.timeout:
                continue
            t = threading.Thread(target=atender_sonda, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        log("\nEncerrando servidor...")
    finally:
        servidor.close()


if __name__ == "__main__":
    main()