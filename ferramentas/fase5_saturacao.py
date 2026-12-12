"""Fase 5: testes de saturação. Roda séries de cenários com executar.py e tabula os resumos.

Uso: python fase5_saturacao.py <experimento> [<experimento> ...]
Experimentos:
    workers   vazão máxima × nº de workers, sob envio contínuo (sem controle)
    carga     2 workers, carga crescente até a sobrecarga (sem controle)
    controle  sobrecarga com e sem as rotinas de controle

Saída: resultados/fase5/<experimento>/<cenário>-<servidor>/ e resultados/fase5/<experimento>.md
"""
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = str(RAIZ / ".venv" / "bin" / "python")
SAIDA = RAIZ / "resultados" / "fase5"

# cenário -> argumentos do executar.py
SEM_CONTROLE = ["--politica", "fifo", "--latencia-alvo", "0"]

EXPERIMENTOS = {
    "workers": {f"w{w}": ["--clientes", "3", "--sinais", "30", "--intervalo", "0", "0.05", "--workers", str(w),
                        "--consulta", "fixa", *SEM_CONTROLE]
                for w in (1, 2, 4, 8)},
    # 4 workers: melhor vazão no experimento "workers"; consulta dirigida (padrão do cliente)
    "carga": {
        "leve (0,5–2 s)": ["--clientes", "3", "--sinais", "30", "--intervalo", "0.5", "2.0", "--workers", "4", *SEM_CONTROLE],
        "média (0,2–0,8 s)": ["--clientes", "3", "--sinais", "30", "--intervalo", "0.2", "0.8", "--workers", "4", *SEM_CONTROLE],
        "alta (0,1–0,4 s)": ["--clientes", "3", "--sinais", "30", "--intervalo", "0.1", "0.4", "--workers", "4", *SEM_CONTROLE],
        "sobrecarga (0–0,1 s)": ["--clientes", "6", "--sinais", "30", "--intervalo", "0", "0.1", "--workers", "4", *SEM_CONTROLE],
    },
    # mesma sobrecarga, ligando as rotinas de controle uma a uma
    "controle": {
        name: ["--clientes", "6", "--sinais", "30", "--intervalo", "0", "0.1", "--workers", "4", *extra]
        for name, extra in {
            "A sem controle": ["--consulta", "fixa", *SEM_CONTROLE],
            "B consulta dirigida": ["--consulta", "servidor", *SEM_CONTROLE],
            "C B + admissão (alvo 3 s)": ["--consulta", "servidor", "--latencia-alvo", "3", "--politica", "fifo"],
            "D C + SJF": ["--consulta", "servidor", "--latencia-alvo", "3", "--politica", "sjf",
                          "--memoria-max", "1500"],
        }.items()
    },
}

COLUNAS = [("vazao_img_s", "Vazão (img/s)"), ("latencia_servidor_media_ms", "Lat. servidor média (ms)"), ("latencia_servidor_p95_ms", "Lat. servidor p95 (ms)"), ("consultas_estado", "Consultas GET"), ("tempo_total_execucao_s", "Tempo total (s)"),
           ("tempo_medio_reconstrucao_ms", "Reconstr. média (ms)"), ("latencia_media_ms", "Latência média (ms)"),
           ("latencia_p95_ms", "Latência p95 (ms)"), ("fila_media", "Fila média"), ("fila_moda", "Fila moda"),
           ("fila_maxima", "Fila máx."), ("rejeicoes_503", "503"), ("cpu_medio_pct", "CPU média (%)"),
           ("memoria_pico_mib", "Memória pico (MiB)"), ("falhas", "Falhas")]


def rodar(experimento: str) -> None:
    linhas = ["| Cenário | Servidor | Imagens | " + " | ".join(r for _, r in COLUNAS) + " |",
              "|---|---|---|" + "---|" * len(COLUNAS)]
    for cenario, args in EXPERIMENTOS[experimento].items():
        for servidor in ("js", "cpp"):
            pasta = SAIDA / experimento / f"{cenario.split()[0]}-{servidor}"
            subprocess.run([PYTHON, str(RAIZ / "ferramentas" / "executar.py"), "--servidor", servidor,
                            "--saida", str(pasta), *args], check=True, stdout=subprocess.DEVNULL)
            r = json.loads((pasta / "resumo.json").read_text())
            linhas.append(f"| {cenario} | {servidor} | {r['imagens_reconstruidas']} | "
                          + " | ".join(str(r[c]) for c, _ in COLUNAS) + " |")
            print(linhas[-1], flush=True)
    (SAIDA / f"{experimento}.md").write_text("\n".join(linhas) + "\n")


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    for e in sys.argv[1:]:
        rodar(e)
