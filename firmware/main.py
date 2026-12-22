import gc
import json
import network
import socket
import time

import neopixel
from machine import Pin, PWM

import config as cfg

COR_OFF = (0, 0, 0)
COR_VERDE = (0, 18, 0)
COR_VERMELHO = (22, 0, 0)
BRILHO_RGB = 12000  # 0..65535

# Hardware
matriz = neopixel.NeoPixel(Pin(cfg.PINO_MATRIZ), 25)
led_r = PWM(Pin(cfg.PINO_LED_R))
led_g = PWM(Pin(cfg.PINO_LED_G))
led_b = PWM(Pin(cfg.PINO_LED_B))
for ch in (led_r, led_g, led_b):
    ch.freq(1000)
    ch.duty_u16(0)

btn_a = Pin(cfg.PINO_BOTAO_A, Pin.IN, Pin.PULL_UP)

buzzer = PWM(Pin(cfg.PINO_BUZZER))
buzzer.duty_u16(0)

wlan = network.WLAN(network.STA_IF)


def conectar_wifi(timeout_seg=20):
    wlan.active(True)
    if wlan.isconnected():
        return True

    print("Conectando ao Wi-Fi:", cfg.WIFI_SSID)
    wlan.connect(cfg.WIFI_SSID, cfg.WIFI_SENHA)
    inicio = time.ticks_ms()
    while not wlan.isconnected():
        if time.ticks_diff(time.ticks_ms(), inicio) > timeout_seg * 1000:
            print("Falha ao conectar no Wi-Fi (timeout).")
            return False
        time.sleep_ms(300)

    print("Wi-Fi conectado! IP:", wlan.ifconfig()[0])
    return True


def atualizar_matriz(resultados):
    for i in range(25):
        idx_fisico = cfg.MAPA_MATRIZ[i] if i < len(cfg.MAPA_MATRIZ) else i
        if i < len(resultados):
            matriz[idx_fisico] = COR_VERDE if resultados[i]["ok"] else COR_VERMELHO
        else:
            matriz[idx_fisico] = COR_OFF
    matriz.write()


def atualizar_rgb(resultados):
    if not resultados:
        led_r.duty_u16(0)
        led_g.duty_u16(0)
        led_b.duty_u16(0)
        return

    oks = sum(1 for r in resultados if r["ok"])
    if oks == len(resultados):
        led_r.duty_u16(0)
        led_g.duty_u16(BRILHO_RGB)
        led_b.duty_u16(0)
    elif oks == 0:
        led_r.duty_u16(BRILHO_RGB)
        led_g.duty_u16(0)
        led_b.duty_u16(0)
    else:
        # Amarelo (falha parcial)
        led_r.duty_u16(BRILHO_RGB)
        led_g.duty_u16(BRILHO_RGB // 2)
        led_b.duty_u16(0)


def bipe_curto():
    buzzer.freq(1000)
    buzzer.duty_u16(15000)
    time.sleep_ms(180)
    buzzer.duty_u16(0)


def parar_buzzer():
    buzzer.duty_u16(0)


def testar_tcp(host, porta, timeout=3.0):
    sock = None
    try:
        addr = socket.getaddrinfo(host, int(porta))[0][-1]
        sock = socket.socket()
        sock.settimeout(timeout)
        inicio = time.ticks_ms()
        sock.connect(addr)
        lat = float(time.ticks_diff(time.ticks_ms(), inicio))
        return True, lat, "TCP %s:%d aberto" % (host, porta)
    except OSError as exc:
        return False, None, "Falha TCP: %s" % exc
    finally:
        if sock is not None:
            sock.close()


def testar_dns(host):
    try:
        inicio = time.ticks_ms()
        # Porta 80 em vez de None para compatibilidade com MicroPython do Pico W
        infos = socket.getaddrinfo(host, 80)
        lat = float(time.ticks_diff(time.ticks_ms(), inicio))
        ip = infos[0][-1][0] if infos else "?"
        return True, lat, "Resolvido: %s" % ip
    except OSError as exc:
        return False, None, "Falha DNS: %s" % exc


def _enviar_tudo(sock, dados):
    while dados:
        enviados = sock.send(dados)
        if not enviados:
            raise OSError("conexao encerrada durante envio")
        dados = dados[enviados:]


def testar_http(host, porta=80, caminho="/", codigo_esperado=200, timeout=3.0):
    if not caminho.startswith("/"):
        caminho = "/" + caminho

    sock = None
    try:
        addr = socket.getaddrinfo(host, int(porta))[0][-1]
        sock = socket.socket()
        sock.settimeout(timeout)
        inicio = time.ticks_ms()
        sock.connect(addr)
        req = "GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % (caminho, host)
        _enviar_tudo(sock, req.encode("utf-8"))

        dados = b""
        while b"\r\n" not in dados and len(dados) < 1024:
            bloco = sock.recv(256)
            if not bloco:
                break
            dados += bloco

        lat = float(time.ticks_diff(time.ticks_ms(), inicio))
        primeira = dados.split(b"\r\n", 1)[0].decode("utf-8", "ignore")
        partes = primeira.split()
        if len(partes) >= 2 and partes[0].startswith("HTTP/"):
            codigo = int(partes[1])
            return (codigo == int(codigo_esperado)), lat, "HTTP %d" % codigo
        return False, lat, "Resposta invalida: %s" % primeira[:40]
    except (OSError, ValueError) as exc:
        return False, None, "Falha HTTP: %s" % exc
    finally:
        if sock is not None:
            sock.close()


def executar_teste(alvo):
    tipo = alvo["tipo"].lower()
    host = alvo["host"]
    if tipo == "tcp":
        porta = int(alvo["porta"])
        ok, lat, det = testar_tcp(host, porta)
        return ok, lat, det, "%s:%d" % (host, porta)
    if tipo == "dns":
        ok, lat, det = testar_dns(host)
        return ok, lat, det, host
    if tipo == "http":
        porta = int(alvo.get("porta", 80))
        caminho = alvo.get("caminho", "/")
        esperado = int(alvo.get("codigo_esperado", 200))
        ok, lat, det = testar_http(host, porta, caminho, esperado)
        return ok, lat, det, "%s:%d%s" % (host, porta, caminho)
    return False, None, "Tipo desconhecido: %s" % tipo, host


class ClienteTCP:
    def __init__(self, host, porta, sonda_id, token):
        self.host = host
        self.porta = int(porta)
        self.sonda_id = sonda_id
        self.token = token
        self.sock = None
        self._buf = b""

    def fechar(self):
        self._buf = b""
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _ler_linha(self):
        while b"\n" not in self._buf:
            bloco = self.sock.recv(256)
            if not bloco:
                return b""
            self._buf += bloco
            if len(self._buf) > 4096:
                return b""
        linha, self._buf = self._buf.split(b"\n", 1)
        return linha

    def conectar(self):
        self.fechar()
        try:
            addr = socket.getaddrinfo(self.host, self.porta)[0][-1]
            sock = socket.socket()
            sock.settimeout(4.0)
            sock.connect(addr)
            self.sock = sock

            hello = {
                "tipo": "hello",
                "sonda": self.sonda_id,
                "token": self.token,
                "versao": "bitdoglab-1.0",
            }
            _enviar_tudo(self.sock, (json.dumps(hello) + "\n").encode("utf-8"))

            resp_raw = self._ler_linha()
            if not resp_raw:
                raise OSError("servidor fechou no handshake")
            resp = json.loads(resp_raw.decode("utf-8", "ignore"))
            if resp.get("tipo") == "erro":
                print("TCP recusado:", resp.get("mensagem"))
                self.fechar()
                return False

            print("TCP conectado a %s:%d" % (self.host, self.porta))
            return True
        except (OSError, ValueError) as exc:
            print("Falha ao conectar TCP:", exc)
            self.fechar()
            return False

    def enviar_json(self, payload):
        if self.sock is None and not self.conectar():
            return False
        try:
            _enviar_tudo(self.sock, (json.dumps(payload) + "\n").encode("utf-8"))
            ack_raw = self._ler_linha()
            if not ack_raw:
                raise OSError("conexao perdida")
            return True
        except OSError as exc:
            print("Erro no envio TCP:", exc)
            self.fechar()
            return False


def main():
    cliente = ClienteTCP(cfg.SERVIDOR_HOST, cfg.SERVIDOR_PORTA, cfg.SONDA_ID, cfg.TOKEN)
    estado_anterior = {}
    alarme_ativo = False
    alarme_silenciado = False

    print("Iniciando NetSonda na BitDogLab (%s)..." % cfg.SONDA_ID)
    conectar_wifi()

    while True:
        if not wlan.isconnected():
            conectar_wifi()

        resultados = []
        nova_queda = False

        for alvo in cfg.ALVOS[:25]:
            nome = alvo["nome"]
            ok, lat, det, dest = executar_teste(alvo)
            msg = {
                "tipo": "medicao",
                "sonda": cfg.SONDA_ID,
                "alvo": nome,
                "protocolo": alvo["tipo"].lower(),
                "destino": dest,
                "ok": ok,
                "latencia_ms": lat,
                "detalhe": det,
                "ts_epoch": 0,
            }
            resultados.append(msg)

            if estado_anterior.get(nome) is True and not ok:
                nova_queda = True
            estado_anterior[nome] = ok

            enviado = cliente.enviar_json(msg)
            st = "OK" if ok else "FALHA"
            print("[%s] %s -> %s | %s ms | TCP=%s" % (cfg.SONDA_ID, nome, st, lat, enviado))

        atualizar_matriz(resultados)
        atualizar_rgb(resultados)

        todos_ok = all(r["ok"] for r in resultados)
        if nova_queda:
            alarme_ativo = True
            alarme_silenciado = False
        elif todos_ok:
            alarme_ativo = False
            alarme_silenciado = False

        if not alarme_ativo or alarme_silenciado:
            parar_buzzer()

        gc.collect()

        # Espera o intervalo pulando de 50 em 50 ms para o Botao A responder rapido
        inicio_espera = time.ticks_ms()
        ultimo_bipe = time.ticks_add(inicio_espera, -2000)
        while time.ticks_diff(time.ticks_ms(), inicio_espera) < cfg.INTERVALO_SEG * 1000:
            if btn_a.value() == 0 and alarme_ativo and not alarme_silenciado:
                alarme_silenciado = True
                parar_buzzer()
                print("[Botao A] Alarme silenciado.")

            if alarme_ativo and not alarme_silenciado:
                if time.ticks_diff(time.ticks_ms(), ultimo_bipe) >= 2000:
                    bipe_curto()
                    ultimo_bipe = time.ticks_ms()

            time.sleep_ms(50)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        parar_buzzer()
        print("Parado pelo usuario.")