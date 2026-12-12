// Thread de reconstrução do servidor JavaScript (worker_threads).
// Recebe as matrizes H/Hᵀ em SharedArrayBuffer (uma cópia só, compartilhada por todos os workers)
// e executa uma reconstrução por mensagem.
"use strict";

const { parentPort, workerData } = require("worker_threads");
const { ALGORITMOS } = require("./reconstrucao");

const modelos = workerData.modelos;

parentPort.on("message", ({ id, modelo, algoritmo, g }) => {
  const m = modelos[modelo];
  const t0 = process.hrtime.bigint();
  const r = ALGORITMOS[algoritmo](m.H, m.Ht, new Float64Array(g));
  const duracao = Number(process.hrtime.bigint() - t0) / 1e9;
  parentPort.postMessage({ id, f: r.f.buffer, iteracoes: r.iteracoes, erro_final: r.erros.at(-1), duracao },
                         [r.f.buffer]);
});
