"""Fase 3: compara as reconstruções JavaScript × C++ (tempo, CPU, memória, concordância numérica).

Cada configuração roda num processo próprio, que carrega o modelo uma vez e reconstrói os 3 sinais
de teste REPETICOES vezes. Um amostrador psutil (50 ms) mede CPU e memória (RSS) do processo.
Saída: resultados/fase3/benchmark.json e resultados/fase3/benchmark.md
"""
import json
import os
import statistics
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import psutil

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "resultados" / "fase3"
REPETICOES = 5
SINAIS = {1: ["G-1", "G-2", "A-60x60-1"], 2: ["g-30x30-1", "g-30x30-2", "A-30x30-1"]}
NUCLEOS = os.cpu_count()

IMPLEMENTACOES = {
    "JavaScript (Node.js)": (["node", str(RAIZ / "js/reconstruir.js")], {}),
    "C++ 1 thread": ([str(RAIZ / "cpp/build/reconstruir")], {"OMP_NUM_THREADS": "1"}),
    f"C++ {NUCLEOS} threads": ([str(RAIZ / "cpp/build/reconstruir")], {"OMP_NUM_THREADS": str(NUCLEOS)}),
}


def executar(cmd: list[str], env_extra: dict) -> dict:
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", **env_extra}
    inicio = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, env=env)
    ps = psutil.Process(proc.pid)
    cpu, rss = [], []

    def amostrar():
        ps.cpu_percent()
        while proc.poll() is None:
            try:
                cpu.append(ps.cpu_percent())
                rss.append(ps.memory_info().rss / 2**20)
            except psutil.NoSuchProcess:
                break
            time.sleep(0.05)

    th = threading.Thread(target=amostrar)
    th.start()
    linhas = [json.loads(l) for l in proc.stdout]
    proc.wait()
    th.join()
    if proc.returncode:
        raise RuntimeError(f"{cmd} terminou com código {proc.returncode}")
    tempos = [l["tempo_ms"] for l in linhas[1:]]
    return {
        "carga_modelo_ms": linhas[0]["carga_modelo_ms"],
        "memoria_H_MiB": linhas[0]["memoria_H_MiB"],
        "tempo_total_s": round(time.perf_counter() - inicio, 2),
        "reconstrucao_media_ms": round(statistics.mean(tempos), 1),
        "reconstrucao_desvio_ms": round(statistics.stdev(tempos), 1),
        "iteracoes": sorted({l["iteracoes"] for l in linhas[1:]}),
        "cpu_medio_pct": round(statistics.mean(cpu), 0) if cpu else None,
        "rss_pico_MiB": round(max(rss), 0) if rss else None,
    }


def concordancia(modelo: int, alg: str) -> float:
    """Maior diferença relativa entre as imagens f do JavaScript e do C++."""
    pior = 0.0
    for s in SINAIS[modelo]:
        fp = np.fromfile(SAIDA / f"{s}_{alg}_ganho.js.f64")
        fc = np.fromfile(SAIDA / f"{s}_{alg}_ganho.cpp.f64")
        pior = max(pior, np.max(np.abs(fp - fc)) / np.max(np.abs(fp)))
    return float(pior)


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    resultados = []
    for modelo in (2, 1):
        for alg in ("cgnr", "cgne"):
            for nome, (cmd, env) in IMPLEMENTACOES.items():
                args = [str(modelo), alg, "1", str(SAIDA)] + SINAIS[modelo] * REPETICOES
                r = {"modelo": modelo, "algoritmo": alg, "implementacao": nome, **executar(cmd + args, env)}
                print(json.dumps(r, ensure_ascii=False), flush=True)
                resultados.append(r)
            print(f"  concordância JavaScript × C++ (modelo {modelo}, {alg}): {concordancia(modelo, alg):.2e}")
            resultados.append({"modelo": modelo, "algoritmo": alg, "diferenca_relativa_js_cpp": concordancia(modelo, alg)})

    (SAIDA / "benchmark.json").write_text(json.dumps(resultados, indent=2, ensure_ascii=False))

    md = ["| Modelo | Alg. | Implementação | Carga H (ms) | Reconstrução (ms) | Iterações | CPU médio | RSS pico (MiB) |",
          "|---|---|---|---|---|---|---|---|"]
    for r in resultados:
        if "implementacao" in r:
            md.append(f"| {r['modelo']} | {r['algoritmo'].upper()} | {r['implementacao']} | {r['carga_modelo_ms']:.0f} | "
                      f"{r['reconstrucao_media_ms']:.1f} ± {r['reconstrucao_desvio_ms']:.1f} | "
                      f"{', '.join(map(str, r['iteracoes']))} | {r['cpu_medio_pct']:.0f}% | {r['rss_pico_MiB']:.0f} |")
    (SAIDA / "benchmark.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
