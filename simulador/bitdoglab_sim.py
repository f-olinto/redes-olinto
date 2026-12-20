"""
Simulador da placa BitDogLab para o projeto NetSonda (IFRN).
Usa apenas biblioteca padrão do Python para espelhar a lógica em MicroPython.

Comandos no teclado durante a execução:
  a + Enter -> Botão A (silencia o alarme do buzzer)
  t + Enter -> Força um ciclo de testes imediato
  q + Enter -> Encerra o simulador
"""

import argparse
import json
import os
import socket
import sys
import threading
import time

try:
    import config_sim as cfg
except ImportError:
    print("Erro: crie 'config_sim.py' copiando de 'config_sim.example.py'.")
    sys.exit(1)

if os.name == "nt":
    os.system("")  # habilita cores ANSI no terminal do Windows

VERDE = "\033[92m"
VERMELHO = "\033[91m"
AMARELO = "\033[93m"
CINZA = "\033[90m"
CIANO = "\033[96m"
RESET = "\033[0m"


def testar_tcp(host: str, porta: int, timeout: float = 3.0):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    inicio = time.perf_counter()
    try:
        sock.connect((host, porta))
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        return True, latencia, f"TCP {host}:{porta} aberto"
    except OSError as exc:
        return False, None, f"Falha TCP: {exc}"
    finally:
        sock.close()


def testar_dns(host: str):
    inicio = time.perf_counter()
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET)
        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        ip = infos[0][4][0] if infos else "?"
        return True, latencia, f"Resolvido: {ip}"
    except OSError as exc:
        return False, None, f"Falha DNS: {exc}"


def testar_http(
    host: str,
    porta: int = 80,
    caminho: str = "/",
    codigo_esperado: int = 200,
    timeout: float = 3.0,
):
    if not caminho.startswith("/"):
        caminho = "/" + caminho

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    inicio = time.perf_counter()
    try:
        sock.connect((host, porta))
        req = (
            f"GET {caminho} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            "Connection: close\r\n\r\n"
        )
        sock.sendall(req.encode("utf-8"))

        dados = b""
        while b"\r\n" not in dados and len(dados) < 1024:
            bloco = sock.recv(512)
            if not bloco:
                break
            dados += bloco

        latencia = round((time.perf_counter() - inicio) * 1000.0, 2)
        primeira_linha = dados.split(b"\r\n", 1)[0].decode("latin-1", errors="replace")
        partes = primeira_linha.split()
        if len(partes) >= 2 and partes[0].startswith("HTTP/"):
            codigo = int(partes[1])
            ok = codigo == codigo_esperado
            return ok, latencia, f"HTTP {codigo}"
        return False, latencia, f"Resposta inválida: {primeira_linha[:40]}"
    except (OSError, ValueError) as exc:
        return False, None, f"Falha HTTP: {exc}"
    finally:
        sock.close()


def executar_teste(alvo: dict):
    tipo = alvo["tipo"].lower()
    host = alvo["host"]
    if tipo == "tcp":
        porta = int(alvo["porta"])
        ok, lat, det = testar_tcp(host, porta)
        return ok, lat, det, f"{host}:{porta}"
    if tipo == "dns":
        ok, lat, det = testar_dns(host)
        return ok, lat, det, host
    if tipo == "http":
        porta = int(alvo.get("porta", 80))
        caminho = alvo.get("caminho", "/")
        esperado = int(alvo.get("codigo_esperado", 200))
        ok, lat, det = testar_http(host, porta, caminho, esperado)
        return ok, lat, det, f"{host}:{porta}{caminho}"
    return False, None, f"Tipo desconhecido: {tipo}", host


def tocar_buzzer():
    try:
        if os.name == "nt":
            import winsound
            winsound.Beep(1000, 180)
        else:
            sys.stdout.write("\a")
            sys.stdout.flush()
    except Exception:
        sys.stdout.write("\a")
        sys.stdout.flush()


class ClienteTCP:
    def __init__(self, host: str, porta: int, sonda_id: str, token: str):
        self.host = host
        self.porta = porta
        self.sonda_id = sonda_id
        self.token = token
        self.sock = None
        self.arquivo = None

    def conectado(self) -> bool:
        return self.sock is not None

    def fechar(self):
        if self.arquivo is not None:
            try:
                self.arquivo.close()
            except OSError:
                pass
            self.arquivo = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def conectar(self) -> tuple[bool, str]:
        self.fechar()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3.0)
        try:
            sock.connect((self.host, self.porta))
            arquivo = sock.makefile("r", encoding="utf-8", errors="replace")

            hello = {
                "tipo": "hello",
                "sonda": self.sonda_id,
                "token": self.token,
                "versao": "sim-1.0",
            }
            sock.sendall((json.dumps(hello) + "\n").encode("utf-8"))

            resposta_raw = arquivo.readline()
            if not resposta_raw:
                raise OSError("servidor fechou a conexão no handshake")

            resposta = json.loads(resposta_raw)
            if resposta.get("tipo") == "erro":
                msg = resposta.get("mensagem", "autenticação recusada")
                sock.close()
                arquivo.close()
                return False, f"RECUSADO ({msg})"

            self.sock = sock
            self.arquivo = arquivo
            return True, "CONECTADO"
        except (OSError, json.JSONDecodeError) as exc:
            try:
                sock.close()
            except OSError:
                pass
            return False, f"RECONECTANDO ({exc})"

    def enviar_json(self, payload: dict) -> tuple[bool, str]:
        if not self.conectado():
            ok, status = self.conectar()
            if not ok:
                return False, status

        try:
            linha = (json.dumps(payload) + "\n").encode("utf-8")
            self.sock.sendall(linha)
            # Lê ACK opcional do servidor sem travar o ciclo
            ack_raw = self.arquivo.readline()
            if not ack_raw:
                raise OSError("conexão encerrada pelo servidor")
            return True, "ENVIADO"
        except OSError as exc:
            self.fechar()
            return False, f"DESCONECTADO ({exc})"


def desenhar_matriz_5x5(resultados: list[dict]) -> list[str]:
    linhas = []
    for r in range(5):
        celulas = []
        for c in range(5):
            idx = r * 5 + c
            if idx < len(resultados):
                cor = VERDE if resultados[idx]["ok"] else VERMELHO
                celulas.append(f"{cor}●{RESET}")
            else:
                celulas.append(f"{CINZA}·{RESET}")
        linhas.append("  " + "  ".join(celulas))
    return linhas


def cor_rgb_geral(resultados: list[dict]) -> str:
    if not resultados:
        return f"{CINZA}DESLIGADO{RESET}"
    oks = sum(1 for r in resultados if r["ok"])
    if oks == len(resultados):
        return f"{VERDE}● VERDE (todos OK){RESET}"
    if oks == 0:
        return f"{VERMELHO}● VERMELHO (falha total){RESET}"
    return f"{AMARELO}● AMARELO (falha parcial: {oks}/{len(resultados)} OK){RESET}"


def imprimir_painel(
    sonda_id: str,
    intervalo: int,
    status_tcp: str,
    resultados: list[dict],
    alarme_ativo: bool,
    alarme_silenciado: bool,
):
    hora = time.strftime("%H:%M:%S")
    print(f"\n{CIANO}══════════════════════════════════════════════════════════════{RESET}")
    print(f" BitDogLab Simulada [{sonda_id}] | {hora} | intervalo: {intervalo}s")
    print(f" TCP: {status_tcp}")
    print(f" LED RGB: {cor_rgb_geral(resultados)}")

    if alarme_ativo and not alarme_silenciado:
        print(f" BUZZER: {VERMELHO}TOCANDO! (digite 'a' + Enter = Botão A){RESET}")
    elif alarme_ativo and alarme_silenciado:
        print(f" BUZZER: {AMARELO}SILENCIADO pelo Botão A{RESET}")
    else:
        print(f" BUZZER: {CINZA}inativo{RESET}")

    print("\n Matriz 5x5 (1 LED por alvo):")
    for linha in desenhar_matriz_5x5(resultados):
        print(linha)

    print("\n Alvos:")
    for i, r in enumerate(resultados):
        tag = f"{VERDE}OK   {RESET}" if r["ok"] else f"{VERMELHO}FALHA{RESET}"
        lat = f"{r['latencia_ms']:.2f} ms" if r["latencia_ms"] is not None else "---"
        print(f"  [{i}] {tag} | {r['alvo']:<14} ({r['protocolo']:<4}) | {lat:>10} | {r['detalhe']}")

    print(f"{CINZA} Comandos: [a] Botão A (silenciar) | [t] testar agora | [q] sair{RESET}")


def main():
    parser = argparse.ArgumentParser(description="Simulador BitDogLab - NetSonda")
    parser.add_argument("--sonda", default=cfg.SONDA_ID, help="ID da sonda")
    parser.add_argument("--token", default=cfg.TOKEN, help="Token da sonda")
    parser.add_argument("--host", default=cfg.SERVIDOR_HOST, help="IP/host do servidor TCP")
    parser.add_argument("--porta", type=int, default=cfg.SERVIDOR_PORTA, help="Porta do servidor TCP")
    parser.add_argument("--intervalo", type=int, default=cfg.INTERVALO_SEG, help="Intervalo em segundos")
    args = parser.parse_args()

    cliente = ClienteTCP(args.host, args.porta, args.sonda, args.token)

    lock = threading.Lock()
    estado_anterior: dict[str, bool] = {}
    alarme_ativo = False
    alarme_silenciado = False
    parar = False
    evento_ciclo = threading.Event()

    def ler_teclado():
        nonlocal alarme_silenciado, parar
        while True:
            linha = sys.stdin.readline()
            if not linha:
                break
            cmd = linha.strip().lower()
            if cmd == "a":
                with lock:
                    alarme_silenciado = True
                print(f"{AMARELO}[Botão A] Alarme silenciado.{RESET}")
            elif cmd == "t":
                print(f"{CIANO}[Manual] Disparando ciclo de testes...{RESET}")
                evento_ciclo.set()
            elif cmd == "q":
                with lock:
                    parar = True
                evento_ciclo.set()
                break

    thread_kb = threading.Thread(target=ler_teclado, daemon=True)
    thread_kb.start()

    print(f"Iniciando BitDogLab Simulada ({args.sonda}) -> {args.host}:{args.porta}")
    try:
        while True:
            with lock:
                if parar:
                    break

            resultados = []
            nova_queda = False
            ts_agora = int(time.time())
            status_tcp = "CONECTADO"

            for alvo in cfg.ALVOS[:25]:
                nome = alvo["nome"]
                ok, latencia, detalhe, destino = executar_teste(alvo)
                msg = {
                    "tipo": "medicao",
                    "sonda": args.sonda,
                    "alvo": nome,
                    "protocolo": alvo["tipo"].lower(),
                    "destino": destino,
                    "ok": ok,
                    "latencia_ms": latencia,
                    "detalhe": detalhe,
                    "ts_epoch": ts_agora,
                }
                resultados.append(msg)

                prev = estado_anterior.get(nome)
                if prev is True and ok is False:
                    nova_queda = True
                estado_anterior[nome] = ok

                enviado, st = cliente.enviar_json(msg)
                status_tcp = "CONECTADO" if enviado else st

            with lock:
                todos_ok = all(r["ok"] for r in resultados)
                if nova_queda:
                    alarme_ativo = True
                    alarme_silenciado = False
                elif todos_ok:
                    alarme_ativo = False
                    alarme_silenciado = False
                tocar = alarme_ativo and not alarme_silenciado
                ativo_snap = alarme_ativo
                sil_snap = alarme_silenciado

            imprimir_painel(args.sonda, args.intervalo, status_tcp, resultados, ativo_snap, sil_snap)
            if tocar:
                tocar_buzzer()

            evento_ciclo.wait(timeout=args.intervalo)
            evento_ciclo.clear()
    except KeyboardInterrupt:
        print("\nEncerrando simulador...")
    finally:
        cliente.fechar()


if __name__ == "__main__":
    main()