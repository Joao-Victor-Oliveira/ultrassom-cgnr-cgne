"""Acrescenta a legenda e os metadados (cliente, sinal, algoritmo, início/término, iterações) aos PNGs de
execuções antigas, gerados antes de o cliente gravá-los na própria imagem. Usa o dados.json de cada cliente.
Imagens já rotuladas (altura maior que a imagem base) são ignoradas, então pode rodar mais de uma vez.

Uso: python ferramentas/rotular_imagens.py [diretório]   (padrão: resultados/)
"""
import json
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cliente"))
from cliente import LADO_PNG, rotular  # noqa: E402

raiz = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "resultados"
rotuladas = ignoradas = ausentes = 0
for dados in sorted(raiz.rglob("dados.json")):
    resumo = json.loads(dados.read_text())
    if "imagens" not in resumo:
        continue
    for meta in resumo["imagens"]:
        png = dados.parent / meta["imagem"]
        if not png.exists():
            ausentes += 1
            continue
        with Image.open(png) as img:
            img.load()
        if img.height != LADO_PNG:
            ignoradas += 1
            continue
        nova, info = rotular(img.convert("L"), {**meta, "servidor": resumo.get("servidor")})
        nova.save(png, pnginfo=info)
        rotuladas += 1
print(f"{rotuladas} imagens rotuladas, {ignoradas} já tinham legenda, {ausentes} ausentes")
