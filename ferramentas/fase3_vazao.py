"""Fase 3: vazão (reconstruções/s) do modelo 1 com k processos C++ em paralelo × threads por processo.

Responde: é melhor paralelizar DENTRO de uma reconstrução (OpenMP) ou rodar várias ao mesmo tempo?
Saída: resultados/fase3/vazao.md
"""
import json
import os
import subprocess
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "resultados" / "fase3"
POR_PROCESSO = 6  # reconstruções por processo
NUCLEOS = os.cpu_count()


def medir(k: int, threads: int) -> float:
    env = {**os.environ, "OMP_NUM_THREADS": str(threads), "OPENBLAS_NUM_THREADS": "1"}
    cmd = [str(RAIZ / "cpp/build/reconstruir"), "1", "cgnr", "1", str(SAIDA)] + ["G-1"] * POR_PROCESSO
    procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, env=env) for _ in range(k)]
    tempo_reconstrucao = []
    for p in procs:
        linhas = [json.loads(l) for l in p.stdout][1:]
        p.wait()
        tempo_reconstrucao.append(sum(l["tempo_ms"] for l in linhas) / 1e3)
    # as k cargas de H acontecem juntas; a vazão considera só a fase de reconstrução
    return k * POR_PROCESSO / max(tempo_reconstrucao)


if __name__ == "__main__":
    linhas = ["| Processos × threads | Núcleos usados | Vazão (reconstr./s) | Ganho sobre 1×1 |", "|---|---|---|---|"]
    base = None
    for k, t in [(1, 1), (1, 2), (1, 4), (1, NUCLEOS), (2, 1), (4, 1), (NUCLEOS, 1), (2, NUCLEOS // 2)]:
        v = medir(k, t)
        base = base or v
        linhas.append(f"| {k} × {t} | {k * t} | {v:.2f} | {v / base:.2f}× |")
        print(linhas[-1], flush=True)
    (SAIDA / "vazao.md").write_text("\n".join(linhas) + "\n")
