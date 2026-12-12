"""Executa um cenário completo: sobe um servidor, monitora, dispara os clientes ao mesmo tempo e resume.

Uso: python executar.py --servidor js|cpp [--clientes 3] [--sinais 15] [--semente 42]
                        [--intervalo 0.5 2.0] [--workers 4] [--politica sjf|fifo] [--latencia-alvo 3]
                        [--fila-max 0] [--memoria-max 0] [--consulta servidor|fixa] [--saida <dir>]

Saída em resultados/execucoes/<data>-<servidor>/:
    monitor.csv          amostras a cada 100 ms: CPU e memória do processo servidor, fila, executando...
    cliente-N/           relatório, dados.json e PNGs de cada cliente
    resumo.json          métricas pedidas no relatório comparativo
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil
import requests

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = str(RAIZ / ".venv" / "bin" / "python")
SERVIDORES = {
    "js": (8001, ["node", str(RAIZ / "js" / "servidor.js")]),
    "cpp": (8002, [str(RAIZ / "cpp" / "build" / "servidor")]),
}


def comando_servidor(a) -> list[str]:
    porta, executavel = SERVIDORES[a.servidor]
    return executavel + ["--porta", str(porta), "--workers", str(a.workers), "--politica", a.politica,
                         "--latencia-alvo", str(a.latencia_alvo), "--fila-max", str(a.fila_max),
                         "--memoria-max", str(a.memoria_max)]
PERIODO_MONITOR = 0.1


def esperar_servidor(url: str, proc: subprocess.Popen, prazo: float = 60) -> None:
    limite = time.monotonic() + prazo
    while time.monotonic() < limite:
        if proc.poll() is not None:
            raise RuntimeError("o servidor terminou durante a inicialização")
        try:
            requests.get(f"{url}/status", timeout=1).raise_for_status()
            return
        except requests.RequestException:
            time.sleep(0.25)
    raise TimeoutError("o servidor não respondeu a tempo")


class Monitor(threading.Thread):
    def __init__(self, url: str, pid: int, destino: Path):
        super().__init__(daemon=True)
        self.url, self.proc, self.destino = url, psutil.Process(pid), destino
        self.parar = threading.Event()
        self.amostras: list[dict] = []

    def run(self) -> None:
        sessao = requests.Session()
        self.proc.cpu_percent()
        t0 = time.monotonic()
        while not self.parar.is_set():
            proximo = time.monotonic() + PERIODO_MONITOR
            try:
                st = sessao.get(f"{self.url}/status", timeout=2).json()
                self.amostras.append({
                    "t_s": round(time.monotonic() - t0, 3),
                    "cpu_pct": self.proc.cpu_percent(),  # 100% = 1 núcleo
                    "rss_mib": round(self.proc.memory_info().rss / 2**20, 1),
                    **{k: st[k] for k in ("fila", "executando", "concluidas", "recebidas", "rejeitadas")},
                })
            except (requests.RequestException, psutil.Error):
                pass
            time.sleep(max(0.0, proximo - time.monotonic()))
        with self.destino.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(self.amostras[0]))
            w.writeheader()
            w.writerows(self.amostras)


def resumir(servidor: str, args, amostras: list[dict], saida: Path, duracao_s: float) -> dict:
    imagens, falhas, consultas = [], 0, 0
    for d in sorted(saida.glob("cliente-*/dados.json")):
        dados = json.loads(d.read_text())
        imagens += dados["imagens"]
        falhas += len(dados["falhas"])
        consultas += dados["consultas_estado"]
    # período ativo: do primeiro sinal recebido até a última reconstrução terminar
    ativas = [a for a in amostras if a["recebidas"] > 0 and (a["concluidas"] < a["recebidas"] or a["executando"])]
    filas = [a["fila"] for a in ativas] or [0]
    inicio = min(datetime.fromisoformat(i["recebido_em"]) for i in imagens)
    fim = max(datetime.fromisoformat(i["fim"]) for i in imagens)
    duracoes = [i["duracao_ms"] for i in imagens]
    latencias = sorted(i["latencia_total_ms"] for i in imagens)
    no_servidor = sorted((datetime.fromisoformat(i["fim"]) - datetime.fromisoformat(i["recebido_em"])).total_seconds() * 1e3
                         for i in imagens)
    p95 = lambda v: round(v[min(len(v) - 1, int(0.95 * len(v)))], 1)
    total_s = (fim - inicio).total_seconds()
    return {
        "servidor": servidor,
        "configuracao": {"clientes": args.clientes, "sinais_por_cliente": args.sinais, "semente": args.semente,
                         "intervalo_s": args.intervalo, "workers": args.workers, "politica": args.politica,
                         "latencia_alvo_s": args.latencia_alvo, "fila_max": args.fila_max,
                         "memoria_max_mib": args.memoria_max, "consulta": args.consulta},
        "imagens_reconstruidas": len(imagens),
        "falhas": falhas,
        "tempo_total_execucao_s": round(total_s, 2),
        "vazao_img_s": round(len(imagens) / total_s, 2),
        "tempo_total_cenario_s": round(duracao_s, 2),
        "tempo_medio_reconstrucao_ms": round(statistics.mean(duracoes), 1),
        "tempo_medio_reconstrucao_por_modelo_ms": {
            m: round(statistics.mean(d), 1) for m in (1, 2)
            if (d := [i["duracao_ms"] for i in imagens if i["modelo"] == m])},
        "latencia_media_ms": round(statistics.mean(latencias), 1),
        "latencia_p95_ms": p95(latencias),
        "latencia_max_ms": latencias[-1],
        "latencia_servidor_media_ms": round(statistics.mean(no_servidor), 1),
        "latencia_servidor_p95_ms": p95(no_servidor),
        "consultas_estado": consultas,
        "fila_media": round(statistics.mean(filas), 2),
        "fila_moda": statistics.mode(filas),
        "fila_mediana": statistics.median(filas),
        "fila_maxima": max(filas),
        "rejeicoes_503": sum(i.get("rejeicoes_503", 0) for i in imagens),
        "cpu_medio_pct": round(statistics.mean(a["cpu_pct"] for a in ativas), 1) if ativas else None,
        "cpu_pico_pct": max(a["cpu_pct"] for a in amostras),
        "memoria_media_mib": round(statistics.mean(a["rss_mib"] for a in ativas), 1) if ativas else None,
        "memoria_pico_mib": max(a["rss_mib"] for a in amostras),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--servidor", choices=SERVIDORES, required=True)
    ap.add_argument("--clientes", type=int, default=3)
    ap.add_argument("--sinais", type=int, default=15)
    ap.add_argument("--semente", type=int, default=42)
    ap.add_argument("--intervalo", type=float, nargs=2, default=(0.5, 2.0))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--politica", choices=["fifo", "sjf"], default="sjf")
    ap.add_argument("--latencia-alvo", type=float, default=3)
    ap.add_argument("--fila-max", type=int, default=0)
    ap.add_argument("--memoria-max", type=float, default=0)
    ap.add_argument("--consulta", choices=["servidor", "fixa"], default="servidor")
    ap.add_argument("--saida", type=Path)
    a = ap.parse_args()

    porta = SERVIDORES[a.servidor][0]
    url = f"http://localhost:{porta}"
    saida = a.saida or RAIZ / "resultados" / "execucoes" / f"{datetime.now():%Y%m%d-%H%M%S}-{a.servidor}"
    saida.mkdir(parents=True, exist_ok=True)

    srv = subprocess.Popen(comando_servidor(a), stdout=subprocess.DEVNULL, stderr=open(saida / "servidor.log", "w"),
                           start_new_session=True)
    try:
        esperar_servidor(url, srv)
        monitor = Monitor(url, srv.pid, saida / "monitor.csv")
        monitor.start()
        t0 = time.monotonic()
        clientes = [subprocess.Popen([PYTHON, str(RAIZ / "cliente" / "cliente.py"), "--servidor", url,
                                      "--id", str(i), "--sinais", str(a.sinais), "--semente", str(a.semente),
                                      "--intervalo", *map(str, a.intervalo), "--consulta", a.consulta,
                                      "--saida", str(saida / f"cliente-{i}")])
                    for i in range(1, a.clientes + 1)]
        codigos = [c.wait() for c in clientes]
        duracao = time.monotonic() - t0
        time.sleep(0.3)
        monitor.parar.set()
        monitor.join()
    finally:
        os.killpg(srv.pid, signal.SIGTERM)
        srv.wait()

    if any(codigos):
        sys.exit(f"cliente(s) terminaram com erro: {codigos}")
    resumo = resumir(a.servidor, a, monitor.amostras, saida, duracao)
    (saida / "resumo.json").write_text(json.dumps(resumo, indent=2, ensure_ascii=False))
    print(json.dumps(resumo, indent=2, ensure_ascii=False))
    print(f"resultados em {saida}")


if __name__ == "__main__":
    main()
