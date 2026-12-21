import hmac
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request

import db

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORTA = int(os.getenv("API_PORTA", "5001"))
API_KEY = os.getenv("API_KEY", "")

app = Flask(__name__)


@app.get("/api/status")
def rota_status():
    return jsonify(db.obter_status(timeout_offline_seg=120))


@app.get("/api/incidentes")
def rota_incidentes():
    alvo = request.args.get("alvo") or None
    sonda = request.args.get("sonda") or None
    apenas_abertos = request.args.get("abertos") in ("1", "true", "True")
    limite = request.args.get("limite", default=50, type=int) or 50

    horas = request.args.get("horas", type=float)
    desde_epoch = (time.time() - horas * 3600.0) if (horas and horas > 0) else None

    incidentes = db.obter_incidentes(
        alvo=alvo,
        sonda=sonda,
        apenas_abertos=apenas_abertos,
        desde_epoch=desde_epoch,
        limite=limite,
    )
    return jsonify({"total": len(incidentes), "incidentes": incidentes})


@app.get("/api/disponibilidade")
def rota_disponibilidade():
    dias = request.args.get("dias", default=1.0, type=float)
    if dias is None or dias <= 0 or dias > 365:
        return jsonify({"erro": "parametro 'dias' deve ser entre 0 e 365"}), 400
    return jsonify(db.calcular_disponibilidade(dias=dias))


@app.post("/api/comandos")
def rota_registrar_comando():
    if API_KEY:
        chave = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(chave, API_KEY):
            return jsonify({"erro": "nao autorizado"}), 401

    dados = request.get_json(silent=True) or {}
    chat_id = str(dados.get("chat_id", "")).strip()
    comando = str(dados.get("comando", "")).strip()
    usuario = str(dados.get("usuario", "")).strip() or "desconhecido"
    autorizado = bool(dados.get("autorizado", False))

    if not chat_id or not comando:
        return jsonify({"erro": "chat_id e comando sao obrigatorios"}), 400

    db.registrar_comando_bot(chat_id, usuario, comando, autorizado)
    return jsonify({"ok": True}), 201


if __name__ == "__main__":
    db.init_db()
    app.run(host=API_HOST, port=API_PORTA, debug=False)