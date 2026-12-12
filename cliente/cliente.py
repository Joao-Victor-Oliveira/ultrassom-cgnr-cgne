"""Cliente de reconstrução: aplica o ganho de sinal, envia sinais ao servidor e gera o relatório.

Uso: python cliente.py --servidor http://localhost:8001 --id 1 [--sinais 15] [--semente 42]
                       [--intervalo 0.5 2.0] [--algoritmo aleatorio] --saida <dir>

Com a mesma --semente e --id, a sequência de sinais, modelos, ganhos, algoritmos e intervalos é
idêntica para qualquer servidor (requisito: mesma sequência para as duas versões).
"""
from __future__ import annotations

import argparse
import html
import json
import random
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

BIN = Path(__file__).resolve().parent.parent / "Dados" / "bin"

# modelo -> (amostras por sensor S, sinais de teste disponíveis)
SINAIS = {
    1: (794, ["G-1", "G-2", "A-60x60-1"]),
    2: (436, ["g-30x30-1", "g-30x30-2", "A-30x30-1"]),
}
FATOR_GANHO = (0.5, 1.5)
TIMEOUT_HTTP = 10
CONSULTA_FIXA_S = 0.25
CONSULTA_MIN_S, CONSULTA_MAX_S = 0.05, 5.0
MAX_TENTATIVAS_REDE = 5
MAX_ESPERA_503_S = 300


def agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def aplicar_ganho(g: np.ndarray, S: int, fator: float) -> np.ndarray:
    """γ_l = fator · (100 + l·√l / 20), l = 1..S, em cada sensor (g agrupado por sensor: g[c·S + l])."""
    l = np.arange(1, S + 1, dtype=np.float64)
    gamma = fator * (100 + (1 / 20) * l * np.sqrt(l))
    return (g.reshape(-1, S) * gamma).ravel()


def planejar(semente: int, cliente: int, n: int, intervalo: tuple[float, float], algoritmo: str) -> list[dict]:
    """Sorteia toda a sequência antes de começar, para ela não depender do tempo de resposta do servidor."""
    rng = random.Random(semente * 1000 + cliente)
    plano = []
    for k in range(1, n + 1):
        modelo = rng.choice(sorted(SINAIS))
        arquivo = rng.choice(SINAIS[modelo][1])
        plano.append({
            "sinal": f"c{cliente}-{k:02d}-{arquivo}",
            "arquivo": arquivo,
            "modelo": modelo,
            "fator_ganho": round(rng.uniform(*FATOR_GANHO), 4),
            "algoritmo": rng.choice(["cgnr", "cgne"]) if algoritmo == "aleatorio" else algoritmo,
            "espera_s": round(rng.uniform(*intervalo), 3),
        })
    return plano


LADO_PNG = 240
CAMPOS_PNG = ["cliente", "sinal", "arquivo", "modelo", "algoritmo", "fator_ganho", "inicio", "fim", "iteracoes",
              "erro_final", "duracao_ms", "servidor"]


def _fonte(tamanho: int) -> ImageFont.ImageFont:
    for nome in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            pass
    return ImageFont.load_default(tamanho)


def rotular(img: Image.Image, meta: dict) -> tuple[Image.Image, PngInfo]:
    """Requisito não funcional: cada imagem contém cliente, sinal, algoritmo, início/término e iterações.
    Os dados vão escritos numa faixa abaixo da imagem (visíveis em qualquer visualizador) e também como
    campos de texto do PNG (tEXt), legíveis por programa."""
    hora = lambda s: str(s).replace("T", " ")[:23]
    linhas = [f"Cliente: {meta['cliente']}",
              f"Sinal: {meta['sinal']}",
              f"Algoritmo: {str(meta['algoritmo']).upper()} · {meta['iteracoes']} iterações",
              f"Início: {hora(meta['inicio'])}",
              f"Término: {hora(meta['fim'])}"]
    fonte, passo, margem = _fonte(12), 16, 6
    rotulada = Image.new("L", (img.width, img.height + 2 * margem + passo * len(linhas)), 255)
    rotulada.paste(img, (0, 0))
    desenho = ImageDraw.Draw(rotulada)
    for k, linha in enumerate(linhas):
        desenho.text((margem, img.height + margem + k * passo), linha, fill=0, font=fonte)
    info = PngInfo()
    for campo in CAMPOS_PNG:
        if meta.get(campo) is not None:
            info.add_itxt(campo, str(meta[campo]))
    return rotulada, info


def salvar_png(f: np.ndarray, lado: int, destino: Path, meta: dict) -> None:
    img = np.abs(f.reshape(lado, lado, order="F"))  # f em ordem de coluna (docs/DECISOES.md, D5)
    img = 255 * img / img.max() if img.max() > 0 else img
    base = Image.fromarray(img.astype(np.uint8)).resize((LADO_PNG, LADO_PNG), Image.NEAREST)
    rotulada, info = rotular(base, meta)
    rotulada.save(destino, pnginfo=info)


class Cliente:
    def __init__(self, servidor: str, cliente_id: int, plano: list[dict], saida: Path, consulta: str = "servidor"):
        self.url = servidor.rstrip("/")
        self.consulta = consulta
        self.consultas = 0
        self.id = f"cliente-{cliente_id}"
        self.plano = plano
        self.saida = saida
        self.http = requests.Session()
        self.pendentes: dict[int, dict] = {}
        self.concluidas: list[dict] = []
        self.falhas: list[dict] = []
        self.trava = threading.Lock()
        self.envio_terminou = threading.Event()

    def _post(self, item: dict, g: np.ndarray) -> dict | None:
        params = {"cliente": self.id, "sinal": item["sinal"], "modelo": item["modelo"], "algoritmo": item["algoritmo"]}
        espera_rede = 0.5
        tentativas_rede = rejeicoes = 0
        desiste_em = time.monotonic() + MAX_ESPERA_503_S
        while True:
            try:
                r = self.http.post(f"{self.url}/reconstrucoes", params=params, data=g.astype("<f8").tobytes(),
                                   headers={"Content-Type": "application/octet-stream"}, timeout=TIMEOUT_HTTP)
            except requests.RequestException as e:
                tentativas_rede += 1
                if tentativas_rede >= MAX_TENTATIVAS_REDE:
                    self.falhas.append({**item, "erro": f"rede: {e}"})
                    return None
                time.sleep(espera_rede)
                espera_rede = min(espera_rede * 2, 8)
                continue
            if r.status_code == 503:  # servidor saturado: respeita o Retry-After
                rejeicoes += 1
                if time.monotonic() >= desiste_em:
                    self.falhas.append({**item, "erro": f"servidor saturado após {rejeicoes} tentativas"})
                    return None
                time.sleep(float(r.headers.get("Retry-After", 1)))
                continue
            if r.status_code != 202:
                self.falhas.append({**item, "erro": f"HTTP {r.status_code}: {r.text}"})
                return None
            return {**item, **r.json(), "rejeicoes_503": rejeicoes}

    def enviar(self) -> None:
        for item in self.plano:
            time.sleep(item["espera_s"])
            S = SINAIS[item["modelo"]][0]
            g = aplicar_ganho(np.fromfile(BIN / f"{item['arquivo']}.f64"), S, item["fator_ganho"])
            enviado = agora()
            t0 = time.perf_counter()
            resp = self._post(item, g)
            if resp:
                with self.trava:
                    self.pendentes[resp["id"]] = {**resp, "enviado_em": enviado, "_t0": t0}
        self.envio_terminou.set()

    def coletar(self, prazo_s: float) -> None:
        """Consulta as tarefas pendentes. No modo "servidor", cada tarefa só é consultada de novo no
        instante sugerido pelo servidor (proxima_consulta_s); no modo "fixa", a cada CONSULTA_FIXA_S."""
        limite = time.monotonic() + prazo_s
        proxima: dict[int, float] = {}
        while time.monotonic() < limite:
            with self.trava:
                ids = list(self.pendentes)
            if not ids and self.envio_terminou.is_set():
                return
            agora_m = time.monotonic()
            for id in ids:
                if proxima.get(id, 0) > agora_m:
                    continue
                try:
                    meta = self.http.get(f"{self.url}/reconstrucoes/{id}", timeout=TIMEOUT_HTTP).json()
                    self.consultas += 1
                    if meta["estado"] != "concluida":
                        espera = meta.get("proxima_consulta_s") if self.consulta == "servidor" else None
                        espera = CONSULTA_FIXA_S if espera is None else min(max(espera, CONSULTA_MIN_S), CONSULTA_MAX_S)
                        proxima[id] = time.monotonic() + espera
                        continue
                    f = np.frombuffer(self.http.get(f"{self.url}/reconstrucoes/{id}/imagem", timeout=TIMEOUT_HTTP).content, "<f8")
                except requests.RequestException:
                    continue
                proxima.pop(id, None)
                with self.trava:
                    item = self.pendentes.pop(id)
                png = f"{item['sinal']}.png"
                latencia = round((time.perf_counter() - item.pop("_t0")) * 1e3, 1)
                meta.pop("proxima_consulta_s", None)
                registro = {**item, **meta, "imagem": png, "latencia_total_ms": latencia}
                salvar_png(f, meta["lado"], self.saida / png, {**registro, "servidor": self.url})
                self.concluidas.append(registro)
            espera = min(proxima.values(), default=agora_m + CONSULTA_FIXA_S) - time.monotonic()
            time.sleep(min(max(espera, 0.02), CONSULTA_FIXA_S))
        with self.trava:
            self.falhas.extend({**p, "erro": "prazo esgotado"} for p in self.pendentes.values())

    def executar(self, prazo_s: float = 900) -> None:
        self.saida.mkdir(parents=True, exist_ok=True)
        inicio = agora()
        coletor = threading.Thread(target=self.coletar, args=(prazo_s,))
        coletor.start()
        self.enviar()
        coletor.join()
        self.concluidas.sort(key=lambda c: c["sinal"])
        resumo = {"cliente": self.id, "servidor": self.url, "inicio": inicio, "fim": agora(),
                  "enviados": len(self.plano), "reconstruidas": len(self.concluidas), "falhas": self.falhas,
                  "modo_consulta": self.consulta, "consultas_estado": self.consultas,
                  "imagens": self.concluidas}
        for f in self.falhas:
            f.pop("_t0", None)
        (self.saida / "dados.json").write_text(json.dumps(resumo, indent=2, ensure_ascii=False))
        (self.saida / "relatorio.html").write_text(relatorio_html(resumo))
        print(f"{self.id}: {len(self.concluidas)}/{len(self.plano)} imagens reconstruídas, {len(self.falhas)} falhas")


COLUNAS = [("sinal", "Sinal"), ("algoritmo", "Algoritmo"), ("modelo", "Modelo"), ("fator_ganho", "Fator de ganho"),
           ("inicio", "Início da reconstrução"), ("fim", "Término da reconstrução"), ("iteracoes", "Iterações"),
           ("duracao_ms", "Reconstrução (ms)"), ("latencia_total_ms", "Latência total (ms)"),
           ("rejeicoes_503", "Rejeições 503")]


def relatorio_html(r: dict) -> str:
    e = lambda v: html.escape(str(v))
    cards = []
    for img in r["imagens"]:
        linhas = "".join(f"<tr><th>{rot}</th><td>{e(img.get(k))}</td></tr>" for k, rot in COLUNAS)
        cards.append(f'<figure><img src="{e(img["imagem"])}" alt="{e(img["sinal"])}">'
                     f'<table><tr><th>Cliente</th><td>{e(img["cliente"])}</td></tr>{linhas}</table></figure>')
    falhas = "".join(f"<li>{e(f['sinal'])}: {e(f['erro'])}</li>" for f in r["falhas"]) or "<li>nenhuma</li>"
    return f"""<!doctype html><html lang="pt-br"><meta charset="utf-8">
<title>Relatório {e(r['cliente'])}</title>
<style>
body{{font:14px system-ui,sans-serif;margin:24px;background:#fafafa;color:#222}}
.grade{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}}
figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px}}
img{{width:240px;height:auto;image-rendering:pixelated;display:block;margin:auto;background:#000}}
table{{width:100%;font-size:12px;border-collapse:collapse;margin-top:8px}}
th{{text-align:left;color:#666;font-weight:normal;padding-right:8px}}
</style>
<h1>Relatório — {e(r['cliente'])}</h1>
<p>Servidor: {e(r['servidor'])} · Início: {e(r['inicio'])} · Fim: {e(r['fim'])} ·
Reconstruídas: {r['reconstruidas']}/{r['enviados']}</p>
<h2>Falhas</h2><ul>{falhas}</ul>
<h2>Imagens</h2><div class="grade">{''.join(cards)}</div>
</html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--servidor", required=True)
    ap.add_argument("--id", type=int, required=True)
    ap.add_argument("--sinais", type=int, default=15)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--intervalo", type=float, nargs=2, default=(0.5, 2.0), metavar=("MIN", "MAX"))
    ap.add_argument("--algoritmo", choices=["cgnr", "cgne", "aleatorio"], default="aleatorio")
    ap.add_argument("--consulta", choices=["servidor", "fixa"], default="servidor",
                    help="servidor: consulta no instante sugerido pelo servidor; fixa: a cada 250 ms")
    ap.add_argument("--saida", type=Path, required=True)
    a = ap.parse_args()
    plano = planejar(a.semente, a.id, a.sinais, tuple(a.intervalo), a.algoritmo)
    Cliente(a.servidor, a.id, plano, a.saida, a.consulta).executar()
