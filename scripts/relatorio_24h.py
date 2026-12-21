import html
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

API_URL = os.getenv("API_URL", "http://127.0.0.1:5001").rstrip("/")


def gerar_html(disp: dict, incidentes: list[dict]) -> str:
    linhas_disp = []
    for a in disp.get("alvos", []):
        linhas_disp.append(
            "<tr>"
            f"<td>{html.escape(str(a['sonda']))}</td>"
            f"<td>{html.escape(str(a['alvo']))}</td>"
            f"<td>{html.escape(str(a['protocolo']))}</td>"
            f"<td>{html.escape(str(a['destino']))}</td>"
            f"<td>{a['disponibilidade_pct']:.2f}%</td>"
            f"<td>{a['tempo_fora_seg']:.1f} s</td>"
            f"<td>{a['qtd_incidentes']}</td>"
            "</tr>"
        )

    linhas_inc = []
    for inc in incidentes:
        fim = inc["fim_iso"] if inc["fim_iso"] else "ABERTO"
        dur = f"{inc['duracao_seg']:.1f} s" if inc["duracao_seg"] is not None else "---"
        linhas_inc.append(
            "<tr>"
            f"<td>{html.escape(str(inc['sonda']))}</td>"
            f"<td>{html.escape(str(inc['alvo']))}</td>"
            f"<td>{html.escape(str(inc['inicio_iso']))}</td>"
            f"<td>{html.escape(str(fim))}</td>"
            f"<td>{html.escape(dur)}</td>"
            f"<td>{html.escape(str(inc['detalhe_inicio'] or ''))}</td>"
            "</tr>"
        )

    tabela_disp = "\n".join(linhas_disp) or '<tr><td colspan="7">Sem alvos registrados.</td></tr>'
    tabela_inc = "\n".join(linhas_inc) or '<tr><td colspan="6">Nenhum incidente nas últimas 24 h.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <title>Relatório NetSonda — Últimas 24 h</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #222; }}
    h1, h2 {{ color: #164e63; }}
    table {{ border-collapse: collapse; width: 100%; margin-bottom: 24px; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }}
    th {{ background: #e2e8f0; }}
  </style>
</head>
<body>
  <h1>Relatório NetSonda — Últimas 24 h</h1>
  <p>Janela: {html.escape(str(disp.get('inicio_janela_iso')))} até {html.escape(str(disp.get('fim_janela_iso')))}</p>

  <h2>Disponibilidade por alvo</h2>
  <table>
    <thead>
      <tr><th>Sonda</th><th>Alvo</th><th>Protocolo</th><th>Destino</th><th>Disponibilidade</th><th>Tempo fora</th><th>Quedas</th></tr>
    </thead>
    <tbody>
      {tabela_disp}
    </tbody>
  </table>

  <h2>Incidentes nas últimas 24 h</h2>
  <table>
    <thead>
      <tr><th>Sonda</th><th>Alvo</th><th>Início</th><th>Fim</th><th>Duração</th><th>Detalhe</th></tr>
    </thead>
    <tbody>
      {tabela_inc}
    </tbody>
  </table>
</body>
</html>
"""


def main() -> None:
    try:
        r_disp = requests.get(f"{API_URL}/api/disponibilidade", params={"dias": 1}, timeout=10)
        r_disp.raise_for_status()
        r_inc = requests.get(f"{API_URL}/api/incidentes", params={"horas": 24, "limite": 500}, timeout=10)
        r_inc.raise_for_status()
    except requests.RequestException as exc:
        print(f"Erro ao consultar API ({API_URL}): {exc}", file=sys.stderr)
        sys.exit(1)

    conteudo = gerar_html(r_disp.json(), r_inc.json().get("incidentes", []))
    nome = f"relatorio_{datetime.fromtimestamp(time.time()).strftime('%Y%m%d')}.html"
    saida = BASE_DIR / nome
    saida.write_text(conteudo, encoding="utf-8")
    print(f"Relatório gerado: {saida}")


if __name__ == "__main__":
    main()