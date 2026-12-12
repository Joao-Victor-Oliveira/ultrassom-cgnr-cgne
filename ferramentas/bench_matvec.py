"""Compara H*v e Hᵀ*v com H denso (BLAS) e esparso (CSR) para os dois modelos."""
import json
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp

BIN = Path(__file__).resolve().parent.parent / "Dados" / "bin"


def tempo(f, rep=10):
    f()
    t = time.perf_counter()
    for _ in range(rep):
        f()
    return (time.perf_counter() - t) / rep * 1e3


for nome in ("H-2", "H-1"):
    info = json.loads((BIN / f"{nome}.json").read_text())
    H = np.fromfile(BIN / f"{nome}.f64").reshape(info["linhas"], info["colunas"])
    Hs = sp.csr_matrix(H)
    Hst = Hs.T.tocsr()
    x, r = np.random.rand(H.shape[1]), np.random.rand(H.shape[0])
    mb_csr = (Hs.data.nbytes + Hs.indices.nbytes + Hs.indptr.nbytes) / 2**20
    print(f"{nome} {H.shape}: denso {H.nbytes / 2**20:.0f} MiB | CSR {mb_csr:.0f} MiB")
    print(f"  denso : H*v {tempo(lambda: H @ x):6.2f} ms  Hᵀ*v {tempo(lambda: H.T @ r):6.2f} ms")
    print(f"  CSR   : H*v {tempo(lambda: Hs @ x):6.2f} ms  Hᵀ*v {tempo(lambda: Hst @ r):6.2f} ms")
    del H, Hs, Hst
