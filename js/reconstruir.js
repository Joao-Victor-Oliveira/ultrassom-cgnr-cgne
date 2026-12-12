// Fase 3: reconstrói sinais de teste sem rede e mede o tempo (equivalente a cpp/reconstruir.cpp).
//
// Uso: node reconstruir.js <modelo> <cgnr|cgne> <ganho 0|1> <saida_dir> <sinal> [<sinal> ...]
// Imprime uma linha JSON por sinal e grava f em <saida_dir>/<sinal>_<alg>[_ganho].js.f64
"use strict";

const fs = require("fs");
const path = require("path");
const { ALGORITMOS, aplicarGanho, carregarModelo, carregarSinal } = require("./reconstrucao");

const [numero, alg, ganho, saida, ...sinais] = process.argv.slice(2);
const algoritmo = ALGORITMOS[alg];
const ms = (t) => Number(process.hrtime.bigint() - t) / 1e6;

let t = process.hrtime.bigint();
const m = carregarModelo(Number(numero));
const bytesH = [m.H, m.Ht].reduce((s, x) => s + x.valores.byteLength + x.indices.byteLength + x.indptr.byteLength, 0);
console.log(JSON.stringify({ carga_modelo_ms: +ms(t).toFixed(1), memoria_H_MiB: +(bytesH / 2 ** 20).toFixed(1) }));

for (const sinal of sinais) {
  let g = carregarSinal(sinal);
  if (ganho === "1") g = aplicarGanho(g, m.S);
  t = process.hrtime.bigint();
  const r = algoritmo(m.H, m.Ht, g);
  const dt = ms(t);
  console.log(JSON.stringify({ sinal, algoritmo: alg, ganho: ganho === "1", iteracoes: r.iteracoes,
                               tempo_ms: +dt.toFixed(2), erro_final: r.erros.at(-1) }));
  fs.writeFileSync(path.join(saida, `${sinal}_${alg}${ganho === "1" ? "_ganho" : ""}.js.f64`), r.f);
}
