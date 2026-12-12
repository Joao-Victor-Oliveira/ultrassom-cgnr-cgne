"""Converte os CSVs de dados para binário float64 (row-major) + metadados.

Uso: python3 converter_csv.py <csv> [<csv> ...]
Gera <nome>.f64 e <nome>.json (linhas, colunas) na pasta Dados/bin.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SAIDA = Path(__file__).resolve().parent.parent / "Dados" / "bin"


def converter(caminho: Path) -> None:
    sep = ";" if ";" in caminho.open().readline() else ","
    m = pd.read_csv(caminho, sep=sep, header=None, dtype=np.float64, engine="c").to_numpy()
    m = np.ascontiguousarray(m)
    SAIDA.mkdir(parents=True, exist_ok=True)
    m.tofile(SAIDA / f"{caminho.stem}.f64")
    info = {"linhas": m.shape[0], "colunas": m.shape[1],
            "nao_zeros": int(np.count_nonzero(m))}
    (SAIDA / f"{caminho.stem}.json").write_text(json.dumps(info))
    dens = info["nao_zeros"] / m.size
    print(f"{caminho.name}: {m.shape}, densidade {dens:.2%}, {m.nbytes / 2**20:.1f} MiB")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        converter(Path(arg))
