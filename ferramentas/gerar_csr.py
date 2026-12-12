"""Gera H e Hᵀ em formato CSR binário a partir de Dados/bin/H-*.f64.

Formato do arquivo .csr (little-endian), lido igual em Python e C++:
    int64 linhas, int64 colunas, int64 nnz
    int64 indptr[linhas + 1]
    int32 indices[nnz]
    float64 valores[nnz]

Uso: python gerar_csr.py H-1 H-2
"""
import json
import sys
from pathlib import Path

import numpy as np
import scipy.sparse as sp

BIN = Path(__file__).resolve().parent.parent / "Dados" / "bin"


def salvar(m: sp.csr_matrix, destino: Path) -> None:
    with destino.open("wb") as f:
        np.array([m.shape[0], m.shape[1], m.nnz], dtype=np.int64).tofile(f)
        m.indptr.astype(np.int64).tofile(f)
        m.indices.astype(np.int32).tofile(f)
        m.data.astype(np.float64).tofile(f)


if __name__ == "__main__":
    for nome in sys.argv[1:]:
        info = json.loads((BIN / f"{nome}.json").read_text())
        H = sp.csr_matrix(np.fromfile(BIN / f"{nome}.f64").reshape(info["linhas"], info["colunas"]))
        salvar(H, BIN / f"{nome}.csr")
        salvar(H.T.tocsr(), BIN / f"{nome}T.csr")
        print(f"{nome}: {H.shape}, nnz {H.nnz}, {(BIN / f'{nome}.csr').stat().st_size / 2**20:.0f} MiB por arquivo")
