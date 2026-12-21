import os
import sys
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
API_URL = os.getenv("API_URL", "http://127.0.0.1:5001").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
CHAT_IDS = {
    cid.strip()
    for cid in os.getenv("TELEGRAM_CHAT_IDS", "").split(",")
    if cid.strip()
}

TG_BASE = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
HEADERS_API = {"X-API-Key": API_KEY} if API_KEY else {}


def enviar_msg(chat_id: str, texto: str) -> bool:
    try:
        r = requests.post(
            f"{TG_BASE}/sendMessage",
            json={"chat_id": chat_id, "text": texto},
            timeout=15,
        )
        return r.ok
    except requests.RequestException as exc:
        print(f"[ERRO TG sendMessage] {exc}", flush=True)
        return False


def enviar_para_todos(texto: str) -> bool:
    algum_ok = False
    for cid in CHAT_IDS:
        if enviar_msg(cid, texto):
            algum_ok = True
    return algum_ok


def registrar_comando(chat_id: str, usuario: str, comando: str, autorizado: bool) -> None:
    try:
        requests.post(
            f"{API_URL}/api/comandos",
            json={
                "chat_id": chat_id,
                "usuario": usuario,
                "comando": comando,
                "autorizado": autorizado,
            },
            headers=HEADERS_API,
            timeout=5,
        )
    except requests.RequestException as exc:
        print(f"[ERRO API /comandos] {exc}", flush=True)


def cmd_status() -> str:
    r = requests.get(f"{API_URL}/api/status", timeout=8)
    r.raise_for_status()
    dados = r.json()
    alvos = dados.get("alvos", [])
    if not alvos:
        return "Nenhum alvo registrado ainda."

    linhas = ["Status atual do NetSonda:"]
    for a in alvos:
        icone = "🟢" if a["ok"] else ("🔴" if a["ok"] is False else "⚪")
        lat = f"{a['latencia_ms']:.1f} ms" if a["latencia_ms"] is not None else "---"
        linhas.append(f"{icone} {a['alvo']} ({a['sonda']}) — {lat}")
    return "\n".join(linhas)


def cmd_sondas() -> str:
    r = requests.get(f"{API_URL}/api/status", timeout=8)
    r.raise_for_status()
    sondas = r.json().get("sondas", [])
    if not sondas:
        return "Nenhuma sonda cadastrada."

    linhas = ["Sondas:"]
    for s in sondas:
        icone = "✅" if s["online"] else "⚠️"
        uc = s["ultimo_contato_iso"] or "nunca"
        linhas.append(f"{icone} {s['id']} — último contato: {uc}")
    return "\n".join(linhas)


def cmd_historico(alvo: str | None) -> str:
    params: dict = {"limite": 10}
    if alvo:
        params["alvo"] = alvo
    r = requests.get(f"{API_URL}/api/incidentes", params=params, timeout=8)
    r.raise_for_status()
    incs = r.json().get("incidentes", [])
    if not incs:
        return f"Nenhum incidente encontrado{f' para {alvo}' if alvo else ''}."

    titulo = f"Histórico ({alvo}):" if alvo else "Últimos incidentes:"
    linhas = [titulo]
    for inc in incs:
        if inc["aberto"]:
            linhas.append(f"🔴 {inc['alvo']} ({inc['sonda']}): desde {inc['inicio_iso']} [ABERTO]")
        else:
            dur_min = round((inc["duracao_seg"] or 0) / 60.0, 1)
            linhas.append(
                f"⚪ {inc['alvo']} ({inc['sonda']}): {inc['inicio_iso']} → "
                f"{inc['fim_iso']} ({dur_min} min)"
            )
    return "\n".join(linhas)


def cmd_disponibilidade(dias: float) -> str:
    r = requests.get(f"{API_URL}/api/disponibilidade", params={"dias": dias}, timeout=8)
    if r.status_code == 400:
        return "Informe um número de dias válido (entre 1 e 365)."
    r.raise_for_status()
    alvos = r.json().get("alvos", [])
    if not alvos:
        return "Nenhum alvo para calcular disponibilidade."

    linhas = [f"Disponibilidade (últimos {dias:g} dia(s)):"]
    for a in alvos:
        linhas.append(
            f"• {a['alvo']} ({a['sonda']}): {a['disponibilidade_pct']:.2f}% "
            f"({a['qtd_incidentes']} queda(s))"
        )
    return "\n".join(linhas)


def loop_alertas() -> None:
    abertos_alertados: set[int] = set()
    fechados_alertados: set[int] = set()
    sondas_offline_alertadas: set[str] = set()
    primeira_execucao = True

    while True:
        try:
            r_inc = requests.get(f"{API_URL}/api/incidentes", params={"limite": 50}, timeout=8)
            r_inc.raise_for_status()
            incidentes = r_inc.json().get("incidentes", [])

            r_st = requests.get(f"{API_URL}/api/status", timeout=8)
            r_st.raise_for_status()
            sondas = r_st.json().get("sondas", [])

            for inc in incidentes:
                inc_id = inc["id"]
                if inc["aberto"]:
                    if inc_id not in abertos_alertados:
                        hora = inc["inicio_iso"][11:16]
                        msg = (
                            f"🔴 {inc['alvo']} {inc['destino']} fora do ar "
                            f"desde {hora} (sonda {inc['sonda']})\n"
                            f"Detalhe: {inc['detalhe_inicio']}"
                        )
                        if enviar_para_todos(msg):
                            abertos_alertados.add(inc_id)
                else:
                    if inc_id in abertos_alertados and inc_id not in fechados_alertados:
                        hora_fim = inc["fim_iso"][11:16]
                        dur_min = round((inc["duracao_seg"] or 0) / 60.0, 1)
                        msg = (
                            f"🟢 {inc['alvo']} {inc['destino']} voltou às {hora_fim}, "
                            f"{dur_min} min fora (sonda {inc['sonda']})"
                        )
                        if enviar_para_todos(msg):
                            abertos_alertados.discard(inc_id)
                            fechados_alertados.add(inc_id)
                    elif primeira_execucao:
                        fechados_alertados.add(inc_id)

            for s in sondas:
                sid = s["id"]
                if not s["online"] and sid not in sondas_offline_alertadas:
                    if s["segundos_sem_contato"] is None:
                        continue  # nunca conectou ainda
                    mins = int(s["segundos_sem_contato"] // 60)
                    msg = f"⚠️ Sonda {sid} sem contato há {mins} min"
                    if enviar_para_todos(msg):
                        sondas_offline_alertadas.add(sid)
                elif s["online"] and sid in sondas_offline_alertadas:
                    msg = f"✅ Sonda {sid} voltou a enviar dados"
                    if enviar_para_todos(msg):
                        sondas_offline_alertadas.discard(sid)

            primeira_execucao = False
        except requests.RequestException as exc:
            print(f"[ALERTAS] aguardando API: {exc}", flush=True)

        time.sleep(8)


def tratar_comando(chat_id: str, texto: str) -> None:
    partes = texto.split(maxsplit=1)
    cmd = partes[0].split("@")[0].lower()
    arg = partes[1].strip() if len(partes) > 1 else None

    try:
        if cmd in ("/start", "/ajuda", "/help"):
            resposta = (
                "Comandos NetSonda:\n"
                "/status — estado atual dos alvos\n"
                "/historico [alvo] — histórico de quedas\n"
                "/disponibilidade [dias] — percentual no ar\n"
                "/sondas — último contato das sondas"
            )
        elif cmd == "/status":
            resposta = cmd_status()
        elif cmd == "/sondas":
            resposta = cmd_sondas()
        elif cmd == "/historico":
            resposta = cmd_historico(arg)
        elif cmd == "/disponibilidade":
            dias = float(arg) if arg else 7.0
            resposta = cmd_disponibilidade(dias)
        else:
            resposta = "Comando não reconhecido. Use /ajuda."
    except ValueError:
        resposta = "Parâmetro inválido."
    except requests.RequestException as exc:
        resposta = f"Erro ao consultar a API REST: {exc}"

    enviar_msg(chat_id, resposta)


def main() -> None:
    if not TELEGRAM_TOKEN or not CHAT_IDS:
        print("Erro: preencha TELEGRAM_TOKEN e TELEGRAM_CHAT_IDS no arquivo .env.")
        sys.exit(1)

    t_alertas = threading.Thread(target=loop_alertas, daemon=True)
    t_alertas.start()

    print(f"Bot NetSonda iniciado (long polling). API: {API_URL}", flush=True)
    offset = None

    while True:
        try:
            params: dict = {"timeout": 30}
            if offset is not None:
                params["offset"] = offset

            r = requests.get(f"{TG_BASE}/getUpdates", params=params, timeout=40)
            r.raise_for_status()
            updates = r.json().get("result", [])

            for upd in updates:
                offset = upd["update_id"] + 1
                msg = upd.get("message")
                if not msg or "text" not in msg:
                    continue

                chat_id = str(msg["chat"]["id"])
                usuario = msg.get("from", {}).get("username") or msg.get("from", {}).get("first_name", "desconhecido")
                texto = msg["text"].strip()

                autorizado = chat_id in CHAT_IDS
                registrar_comando(chat_id, usuario, texto, autorizado)

                if not autorizado:
                    print(f"[BLOQUEADO] chat_id={chat_id} usuario={usuario} texto={texto!r}", flush=True)
                    continue

                print(f"[CMD] {usuario} ({chat_id}): {texto}", flush=True)
                tratar_comando(chat_id, texto)
        except requests.RequestException as exc:
            print(f"[ERRO POLLING] {exc}", flush=True)
            time.sleep(5)
        except KeyboardInterrupt:
            print("\nEncerrando bot...")
            break


if __name__ == "__main__":
    main()