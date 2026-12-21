import json
import os
import socket
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv

import db

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

HOST = os.getenv("TCP_HOST", "0.0.0.0")
PORTA = int(os.getenv("TCP_PORTA", "5000"))

print_lock = threading.Lock()
conexoes_lock = threading.Lock()
conexoes_ativas = 0


def log(msg: str) -> None:
    with print_lock:
        print(msg, flush=True)


def carregar_tokens() -> dict[str, str]:
    raw = os.getenv("TOKENS_SONDAS", "")
    tokens = {}
    for par in raw.split(","):
        par = par.strip()
        if not par or ":" not in par:
            continue
        sonda_id, token = par.split(":", 1)
        sonda_id, token = sonda_id.strip(), token.strip()
        if sonda_id and token:
            tokens[sonda_id] = token
    return tokens


def atender_sonda(conn: socket.socket, addr) -> None:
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

        cand_id = str(hello.get("sonda", "")).strip()
        cand_token = str(hello.get("token", ""))
        if not db.validar_sonda(cand_id, cand_token):
            conn.sendall(b'{"tipo":"erro","mensagem":"token invalido"}\n')
            log(f"[RECUSADO] {addr} tentou autenticar como '{cand_id}'")
            return

        sonda_id = cand_id
        db.marcar_contato(sonda_id, versao=str(hello.get("versao", "")))

        with conexoes_lock:
            conexoes_ativas += 1
            total = conexoes_ativas

        conn.sendall((json.dumps({"tipo": "hello_ok", "sonda": sonda_id}) + "\n").encode("utf-8"))
        log(f"[CONECTADO] sonda='{sonda_id}' de {addr} | ativas={total}")

        for linha in arquivo:
            linha = linha.strip()
            if not linha:
                continue
            try:
                msg = json.loads(linha)
            except json.JSONDecodeError:
                conn.sendall(b'{"tipo":"erro","mensagem":"json invalido"}\n')
                continue

            if msg.get("tipo") == "medicao":
                alvo = str(msg.get("alvo", "")).strip()
                protocolo = str(msg.get("protocolo", "")).strip()
                destino = str(msg.get("destino", "")).strip()
                ok = bool(msg.get("ok"))
                latencia = msg.get("latencia_ms")
                detalhe = str(msg.get("detalhe", ""))

                if not alvo or not protocolo:
                    conn.sendall(b'{"tipo":"erro","mensagem":"campos obrigatorios ausentes"}\n')
                    continue

                evento = db.registrar_medicao(
                    sonda_id=sonda_id,
                    alvo_nome=alvo,
                    protocolo=protocolo,
                    destino=destino,
                    ok=ok,
                    latencia_ms=float(latencia) if latencia is not None else None,
                    detalhe=detalhe,
                )

                st = "OK" if ok else "FALHA"
                sufixo = f" | [INCIDENTE {evento.upper()}]" if evento else ""
                log(f"  [{sonda_id}] {alvo} ({protocolo}) -> {st} | {latencia} ms{sufixo}")
                conn.sendall((json.dumps({"tipo": "ack", "alvo": alvo}) + "\n").encode("utf-8"))
            else:
                conn.sendall(b'{"tipo":"erro","mensagem":"tipo desconhecido"}\n')
    except (OSError, ValueError) as exc:
        log(f"[ERRO] sonda='{sonda_id or addr}': {exc}")
    finally:
        arquivo.close()
        conn.close()
        if sonda_id is not None:
            with conexoes_lock:
                conexoes_ativas -= 1
                total = conexoes_ativas
            log(f"[DESCONECTADO] sonda='{sonda_id}' | ativas={total}")


def main() -> None:
    tokens = carregar_tokens()
    if not tokens:
        log("Erro: defina TOKENS_SONDAS no arquivo .env antes de iniciar.")
        sys.exit(1)

    db.init_db()
    db.sincronizar_sondas(tokens)

    servidor = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    servidor.bind((HOST, PORTA))
    servidor.listen(10)
    servidor.settimeout(1.0)
    log(f"Servidor TCP NetSonda ouvindo em {HOST}:{PORTA} | banco: {db.DB_PATH}")

    try:
        while True:
            try:
                conn, addr = servidor.accept()
            except socket.timeout:
                continue
            t = threading.Thread(target=atender_sonda, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        log("\nEncerrando servidor TCP...")
    finally:
        servidor.close()


if __name__ == "__main__":
    main()