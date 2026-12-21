import hashlib
import hmac
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "netsonda.db"

_db_lock = threading.Lock()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _fmt_iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def conectar() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db() -> None:
    with _db_lock:
        conn = conectar()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sondas (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL,
                    versao TEXT,
                    ultimo_contato REAL,
                    criada_em REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alvos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sonda_id TEXT NOT NULL,
                    nome TEXT NOT NULL,
                    protocolo TEXT NOT NULL,
                    destino TEXT NOT NULL,
                    criado_em REAL NOT NULL,
                    UNIQUE(sonda_id, nome),
                    FOREIGN KEY (sonda_id) REFERENCES sondas(id)
                );

                CREATE TABLE IF NOT EXISTS medicoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sonda_id TEXT NOT NULL,
                    alvo_id INTEGER NOT NULL,
                    ok INTEGER NOT NULL,
                    latencia_ms REAL,
                    detalhe TEXT,
                    ts_epoch REAL NOT NULL,
                    FOREIGN KEY (sonda_id) REFERENCES sondas(id),
                    FOREIGN KEY (alvo_id) REFERENCES alvos(id)
                );

                CREATE TABLE IF NOT EXISTS incidentes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sonda_id TEXT NOT NULL,
                    alvo_id INTEGER NOT NULL,
                    inicio REAL NOT NULL,
                    fim REAL,
                    duracao_seg REAL,
                    detalhe_inicio TEXT,
                    FOREIGN KEY (sonda_id) REFERENCES sondas(id),
                    FOREIGN KEY (alvo_id) REFERENCES alvos(id)
                );

                CREATE TABLE IF NOT EXISTS comandos_bot (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL,
                    usuario TEXT,
                    comando TEXT NOT NULL,
                    autorizado INTEGER NOT NULL,
                    ts_epoch REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_medicoes_alvo_ts
                    ON medicoes(alvo_id, ts_epoch DESC);
                CREATE INDEX IF NOT EXISTS idx_incidentes_alvo_inicio
                    ON incidentes(alvo_id, inicio DESC);
                """
            )
            conn.commit()
        finally:
            conn.close()


def sincronizar_sondas(tokens: dict[str, str]) -> None:
    agora = time.time()
    with _db_lock:
        conn = conectar()
        try:
            for sonda_id, token in tokens.items():
                th = _hash_token(token)
                conn.execute(
                    """
                    INSERT INTO sondas (id, token_hash, criada_em)
                    VALUES (?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET token_hash = excluded.token_hash
                    """,
                    (sonda_id, th, agora),
                )
            conn.commit()
        finally:
            conn.close()


def validar_sonda(sonda_id: str, token: str) -> bool:
    conn = conectar()
    try:
        row = conn.execute(
            "SELECT token_hash FROM sondas WHERE id = ?",
            (sonda_id,),
        ).fetchone()
        if row is None:
            return False
        return hmac.compare_digest(row["token_hash"], _hash_token(token))
    finally:
        conn.close()


def marcar_contato(sonda_id: str, versao: str | None = None) -> None:
    agora = time.time()
    with _db_lock:
        conn = conectar()
        try:
            if versao:
                conn.execute(
                    "UPDATE sondas SET ultimo_contato = ?, versao = ? WHERE id = ?",
                    (agora, versao, sonda_id),
                )
            else:
                conn.execute(
                    "UPDATE sondas SET ultimo_contato = ? WHERE id = ?",
                    (agora, sonda_id),
                )
            conn.commit()
        finally:
            conn.close()


def registrar_medicao(
    sonda_id: str,
    alvo_nome: str,
    protocolo: str,
    destino: str,
    ok: bool,
    latencia_ms: float | None,
    detalhe: str,
) -> str | None:
    """Grava a medição e abre/fecha incidente. Retorna 'aberto', 'fechado' ou None."""
    # Usa o relógio do servidor para manter início, fim e último contato consistentes
    ts = time.time()
    evento_incidente = None

    with _db_lock:
        conn = conectar()
        try:
            conn.execute(
                "INSERT OR IGNORE INTO alvos (sonda_id, nome, protocolo, destino, criado_em) VALUES (?, ?, ?, ?, ?)",
                (sonda_id, alvo_nome, protocolo, destino, ts),
            )
            conn.execute(
                "UPDATE alvos SET protocolo = ?, destino = ? WHERE sonda_id = ? AND nome = ?",
                (protocolo, destino, sonda_id, alvo_nome),
            )
            alvo_row = conn.execute(
                "SELECT id FROM alvos WHERE sonda_id = ? AND nome = ?",
                (sonda_id, alvo_nome),
            ).fetchone()
            alvo_id = alvo_row["id"]

            conn.execute(
                "UPDATE sondas SET ultimo_contato = ? WHERE id = ?",
                (ts, sonda_id),
            )
            conn.execute(
                """
                INSERT INTO medicoes (sonda_id, alvo_id, ok, latencia_ms, detalhe, ts_epoch)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (sonda_id, alvo_id, 1 if ok else 0, latencia_ms, detalhe, ts),
            )

            inc_aberto = conn.execute(
                """
                SELECT id, inicio FROM incidentes
                WHERE sonda_id = ? AND alvo_id = ? AND fim IS NULL
                ORDER BY inicio DESC LIMIT 1
                """,
                (sonda_id, alvo_id),
            ).fetchone()

            # Abertura e fechamento de incidentes
            if not ok and inc_aberto is None:
                conn.execute(
                    """
                    INSERT INTO incidentes (sonda_id, alvo_id, inicio, fim, duracao_seg, detalhe_inicio)
                    VALUES (?, ?, ?, NULL, NULL, ?)
                    """,
                    (sonda_id, alvo_id, ts, detalhe),
                )
                evento_incidente = "aberto"
            elif ok and inc_aberto is not None:
                duracao = round(max(0.0, ts - inc_aberto["inicio"]), 2)
                conn.execute(
                    "UPDATE incidentes SET fim = ?, duracao_seg = ? WHERE id = ?",
                    (ts, duracao, inc_aberto["id"]),
                )
                evento_incidente = "fechado"

            conn.commit()
        finally:
            conn.close()

    return evento_incidente


def obter_status(timeout_offline_seg: int = 120) -> dict:
    agora = time.time()
    conn = conectar()
    try:
        sondas_rows = conn.execute(
            "SELECT id, versao, ultimo_contato FROM sondas ORDER BY id"
        ).fetchall()
        sondas = []
        for s in sondas_rows:
            uc = s["ultimo_contato"]
            if uc is None:
                seg_sem = None
                online = False
            else:
                seg_sem = round(max(0.0, agora - uc), 1)
                online = seg_sem <= timeout_offline_seg
            sondas.append(
                {
                    "id": s["id"],
                    "versao": s["versao"],
                    "ultimo_contato": uc,
                    "ultimo_contato_iso": _fmt_iso(uc),
                    "segundos_sem_contato": seg_sem,
                    "online": online,
                }
            )

        alvos_rows = conn.execute(
            "SELECT id, sonda_id, nome, protocolo, destino FROM alvos ORDER BY sonda_id, nome"
        ).fetchall()
        alvos = []
        for a in alvos_rows:
            med = conn.execute(
                """
                SELECT ok, latencia_ms, detalhe, ts_epoch
                FROM medicoes
                WHERE alvo_id = ?
                ORDER BY ts_epoch DESC, id DESC LIMIT 1
                """,
                (a["id"],),
            ).fetchone()
            inc = conn.execute(
                "SELECT id, inicio FROM incidentes WHERE alvo_id = ? AND fim IS NULL LIMIT 1",
                (a["id"],),
            ).fetchone()
            alvos.append(
                {
                    "sonda": a["sonda_id"],
                    "alvo": a["nome"],
                    "protocolo": a["protocolo"],
                    "destino": a["destino"],
                    "ok": bool(med["ok"]) if med else None,
                    "latencia_ms": med["latencia_ms"] if med else None,
                    "detalhe": med["detalhe"] if med else None,
                    "ts_epoch": med["ts_epoch"] if med else None,
                    "ts_iso": _fmt_iso(med["ts_epoch"]) if med else None,
                    "incidente_aberto": inc is not None,
                    "incidente_inicio_iso": _fmt_iso(inc["inicio"]) if inc else None,
                }
            )

        return {"gerado_em": _fmt_iso(agora), "sondas": sondas, "alvos": alvos}
    finally:
        conn.close()


def obter_incidentes(
    alvo: str | None = None,
    sonda: str | None = None,
    apenas_abertos: bool = False,
    desde_epoch: float | None = None,
    limite: int = 50,
) -> list[dict]:
    filtros = []
    params: list = []

    if alvo:
        filtros.append("a.nome = ?")
        params.append(alvo)
    if sonda:
        filtros.append("i.sonda_id = ?")
        params.append(sonda)
    if apenas_abertos:
        filtros.append("i.fim IS NULL")
    if desde_epoch is not None:
        filtros.append("(i.fim IS NULL OR i.fim >= ?)")
        params.append(desde_epoch)

    where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    params.append(max(1, min(int(limite), 500)))

    conn = conectar()
    try:
        rows = conn.execute(
            f"""
            SELECT i.id, i.sonda_id, a.nome AS alvo, a.protocolo, a.destino,
                   i.inicio, i.fim, i.duracao_seg, i.detalhe_inicio
            FROM incidentes i
            JOIN alvos a ON a.id = i.alvo_id
            {where}
            ORDER BY i.inicio DESC, i.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

        return [
            {
                "id": r["id"],
                "sonda": r["sonda_id"],
                "alvo": r["alvo"],
                "protocolo": r["protocolo"],
                "destino": r["destino"],
                "inicio": r["inicio"],
                "inicio_iso": _fmt_iso(r["inicio"]),
                "fim": r["fim"],
                "fim_iso": _fmt_iso(r["fim"]),
                "duracao_seg": r["duracao_seg"],
                "detalhe_inicio": r["detalhe_inicio"],
                "aberto": r["fim"] is None,
            }
            for r in rows
        ]
    finally:
        conn.close()


def calcular_disponibilidade(dias: float = 1.0) -> dict:
    agora = time.time()
    janela_seg = dias * 86400.0
    inicio_janela = agora - janela_seg

    conn = conectar()
    try:
        alvos_rows = conn.execute(
            "SELECT id, sonda_id, nome, protocolo, destino FROM alvos ORDER BY sonda_id, nome"
        ).fetchall()

        resultado = []
        for a in alvos_rows:
            incs = conn.execute(
                """
                SELECT inicio, fim FROM incidentes
                WHERE alvo_id = ? AND (fim IS NULL OR fim > ?)
                """,
                (a["id"], inicio_janela),
            ).fetchall()

            tempo_fora = 0.0
            for inc in incs:
                # Recorta o incidente aos limites [inicio_janela, agora]
                ini_ef = max(inc["inicio"], inicio_janela)
                fim_ef = min(inc["fim"] if inc["fim"] is not None else agora, agora)
                if fim_ef > ini_ef:
                    tempo_fora += fim_ef - ini_ef

            pct = max(0.0, min(100.0, (janela_seg - tempo_fora) / janela_seg * 100.0))
            resultado.append(
                {
                    "sonda": a["sonda_id"],
                    "alvo": a["nome"],
                    "protocolo": a["protocolo"],
                    "destino": a["destino"],
                    "disponibilidade_pct": round(pct, 4),
                    "tempo_fora_seg": round(tempo_fora, 2),
                    "qtd_incidentes": len(incs),
                }
            )

        return {
            "dias": dias,
            "janela_seg": round(janela_seg, 2),
            "inicio_janela_iso": _fmt_iso(inicio_janela),
            "fim_janela_iso": _fmt_iso(agora),
            "alvos": resultado,
        }
    finally:
        conn.close()


def registrar_comando_bot(
    chat_id: str, usuario: str, comando: str, autorizado: bool
) -> None:
    agora = time.time()
    with _db_lock:
        conn = conectar()
        try:
            conn.execute(
                """
                INSERT INTO comandos_bot (chat_id, usuario, comando, autorizado, ts_epoch)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(chat_id), usuario, comando, 1 if autorizado else 0, agora),
            )
            conn.commit()
        finally:
            conn.close()