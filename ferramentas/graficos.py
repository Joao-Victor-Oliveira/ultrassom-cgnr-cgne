"""Gráficos de fila, CPU e memória ao longo do tempo, a partir do monitor.csv de cada execução.

Uso: python graficos.py <saida.png> "<título>" <rótulo>=<pasta_js>,<pasta_cpp> [...]
Cada rótulo é uma série (cor fixa por ordem); colunas = servidor JavaScript | C++; linhas = métrica.
"""
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# paleta categórica validada (slots em ordem fixa) e tokens de texto/superfície
CORES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
SUPERFICIE, TEXTO, TEXTO_2, GRADE = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"

METRICAS = [("fila", "Sinais na fila"), ("cpu_pct", "CPU (%, 100 = 1 núcleo)"), ("rss_mib", "Memória RSS (MiB)")]


def ler(pasta: Path) -> dict[str, list[float]]:
    with (pasta / "monitor.csv").open() as f:
        linhas = list(csv.DictReader(f))
    # começa no primeiro sinal recebido, para alinhar execuções com tempos de partida diferentes
    t0 = next((float(l["t_s"]) for l in linhas if int(l["recebidas"]) > 0), 0.0)
    linhas = [l for l in linhas if float(l["t_s"]) >= t0]
    return {"t": [float(l["t_s"]) - t0 for l in linhas], **{m: [float(l[m]) for l in linhas] for m, _ in METRICAS}}


def main() -> None:
    saida, titulo, series = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    plt.rcParams.update({"font.size": 9, "text.color": TEXTO, "axes.labelcolor": TEXTO_2,
                         "xtick.color": TEXTO_2, "ytick.color": TEXTO_2, "axes.edgecolor": GRADE})
    fig, eixos = plt.subplots(len(METRICAS), 2, figsize=(11, 7.5), sharex="col", sharey="row", facecolor=SUPERFICIE)
    for i, serie in enumerate(series):
        rotulo, pastas = serie.split("=", 1)
        for col, pasta in enumerate(pastas.split(",")):
            dados = ler(Path(pasta))
            for lin, (m, _) in enumerate(METRICAS):
                eixos[lin][col].plot(dados["t"], dados[m], color=CORES[i], lw=1.6, label=rotulo)
    for col, nome in enumerate(["Servidor JavaScript", "Servidor C++"]):
        eixos[0][col].set_title(nome, fontsize=10, color=TEXTO, loc="left")
        eixos[-1][col].set_xlabel("Tempo desde o primeiro sinal (s)")
    for lin, (_, nome) in enumerate(METRICAS):
        eixos[lin][0].set_ylabel(nome)
        for ax in eixos[lin]:
            ax.set_facecolor(SUPERFICIE)
            ax.grid(True, color=GRADE, lw=0.6)
            ax.set_axisbelow(True)
            for lado in ("top", "right"):
                ax.spines[lado].set_visible(False)
            ax.set_ylim(bottom=0)
    alcas, rotulos = eixos[0][0].get_legend_handles_labels()
    fig.legend(alcas, rotulos, loc="upper center", ncol=len(rotulos), frameon=False, bbox_to_anchor=(0.5, 0.955))
    fig.suptitle(titulo, x=0.01, ha="left", fontsize=12, color=TEXTO)
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(saida, dpi=130, facecolor=SUPERFICIE)
    print(f"gráfico salvo em {saida}")


if __name__ == "__main__":
    main()
