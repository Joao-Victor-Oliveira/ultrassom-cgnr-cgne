"""Fase 6: coleta final para o relatório comparativo JavaScript × C++.

Roda cada cenário REPETICOES vezes por servidor, com a configuração final (padrões do executar.py:
4 workers, SJF, latência-alvo 3 s, consulta dirigida) e consolida em resultados/fase6/dados.json.

Uso: python fase6_comparativo.py [--so-agregar]
"""
import csv
import json
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = str(RAIZ / ".venv" / "bin" / "python")
SAIDA = RAIZ / "resultados" / "fase6"
REPETICOES = 3
SERVIDORES = ("js", "cpp")
CENARIOS = {
    "oficial": {"descricao": "3 clientes × 15 sinais, intervalos aleatórios de 0,5 a 2 s (requisito do enunciado)",
                "args": ["--clientes", "3", "--sinais", "15", "--intervalo", "0.5", "2.0"]},
    "estresse": {"descricao": "6 clientes × 30 sinais, intervalos de 0 a 0,1 s (acima da capacidade)",
                 "args": ["--clientes", "6", "--sinais", "30", "--intervalo", "0", "0.1"]},
}
METRICAS = ["imagens_reconstruidas", "falhas", "tempo_total_execucao_s", "vazao_img_s", "tempo_medio_reconstrucao_ms",
            "latencia_servidor_media_ms", "latencia_servidor_p95_ms", "latencia_media_ms", "fila_media", "fila_moda",
            "fila_mediana", "fila_maxima", "rejeicoes_503", "consultas_estado", "cpu_medio_pct", "cpu_pico_pct",
            "memoria_media_mib", "memoria_pico_mib"]


def pasta(cenario: str, servidor: str, rep: int) -> Path:
    return SAIDA / cenario / f"{servidor}-r{rep}"


def coletar() -> None:
    for cenario, cfg in CENARIOS.items():
        for rep in range(1, REPETICOES + 1):
            for servidor in SERVIDORES:  # alterna os servidores para diluir variações da máquina
                destino = pasta(cenario, servidor, rep)
                if (destino / "resumo.json").exists():
                    continue
                print(f"{cenario} r{rep} {servidor}", flush=True)
                subprocess.run([PYTHON, str(RAIZ / "ferramentas" / "executar.py"), "--servidor", servidor,
                                "--saida", str(destino), *cfg["args"]], check=True, stdout=subprocess.DEVNULL)


def serie(destino: Path) -> dict:
    with (destino / "monitor.csv").open() as f:
        linhas = list(csv.DictReader(f))
    t0 = next((float(l["t_s"]) for l in linhas if int(l["recebidas"]) > 0), 0.0)
    linhas = [l for l in linhas if float(l["t_s"]) >= t0 - 0.5]
    return {k: [round(float(l[c]) - (t0 if c == "t_s" else 0), 2) for l in linhas]
            for k, c in (("t", "t_s"), ("cpu", "cpu_pct"), ("mem", "rss_mib"), ("fila", "fila"))}


def agregar() -> dict:
    dados = {"repeticoes": REPETICOES, "cenarios": {}}
    for cenario, cfg in CENARIOS.items():
        bloco = {"descricao": cfg["descricao"], "servidores": {}}
        for servidor in SERVIDORES:
            resumos = [json.loads((pasta(cenario, servidor, r) / "resumo.json").read_text())
                       for r in range(1, REPETICOES + 1)]
            metricas = {}
            for m in METRICAS:
                v = [r[m] for r in resumos]
                metricas[m] = {"media": round(statistics.mean(v), 2),
                               "desvio": round(statistics.stdev(v), 2) if len(v) > 1 else 0.0, "valores": v}
            # distribuição da fila (todas as repetições, período ativo) para mostrar média e moda
            hist = Counter()
            for r in range(1, REPETICOES + 1):
                with (pasta(cenario, servidor, r) / "monitor.csv").open() as f:
                    for l in csv.DictReader(f):
                        if int(l["recebidas"]) > 0 and (int(l["concluidas"]) < int(l["recebidas"]) or int(l["executando"])):
                            hist[int(l["fila"])] += 1
            imagens = []
            for d in sorted(pasta(cenario, servidor, 1).glob("cliente-*/dados.json")):
                imagens += json.loads(d.read_text())["imagens"]
            bloco["servidores"][servidor] = {
                "configuracao": resumos[0]["configuracao"],
                "metricas": metricas,
                "serie_r1": serie(pasta(cenario, servidor, 1)),
                "histograma_fila": dict(sorted(hist.items())),
                "por_modelo_ms": {m: round(statistics.mean(r["tempo_medio_reconstrucao_por_modelo_ms"][m] for r in resumos), 1)
                                  for m in ("1", "2")},
                "amostra_imagens": [{k: i[k] for k in ("cliente", "sinal", "algoritmo", "modelo", "fator_ganho", "inicio",
                                                       "fim", "iteracoes", "duracao_ms", "imagem")}
                                    | {"arquivo": str(Path(cenario) / f"{servidor}-r1" / i["cliente"] / i["imagem"])}
                                    for i in sorted(imagens, key=lambda i: i["sinal"])],
            }
        dados["cenarios"][cenario] = bloco
    (SAIDA / "dados.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1))
    return dados


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    if "--so-agregar" not in sys.argv:
        coletar()
    d = agregar()
    for c, b in d["cenarios"].items():
        for s, v in b["servidores"].items():
            m = v["metricas"]
            print(f"{c:9} {s:6} imagens {m['imagens_reconstruidas']['media']:.0f}  "
                  f"tempo {m['tempo_total_execucao_s']['media']:.2f}±{m['tempo_total_execucao_s']['desvio']:.2f} s  "
                  f"reconstr {m['tempo_medio_reconstrucao_ms']['media']:.0f} ms  "
                  f"fila {m['fila_media']['media']:.2f} (moda {m['fila_moda']['media']:.1f})  "
                  f"cpu {m['cpu_medio_pct']['media']:.0f}%  mem {m['memoria_pico_mib']['media']:.0f} MiB")
