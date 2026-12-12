// Atividade 2: operações básicas MN = M*N, aM = a*M, Ma = M*a em JavaScript (Float64Array, sem bibliotecas).
"use strict";

const fs = require("fs");
const path = require("path");
const { BIN } = require("./reconstrucao");

function carregar(nome) {
  const info = JSON.parse(fs.readFileSync(path.join(BIN, `${nome}.json`)));
  const buf = fs.readFileSync(path.join(BIN, `${nome}.f64`));
  const dados = new Float64Array(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
  return { linhas: info.linhas, colunas: info.colunas, dados };
}

const transpor = (A) => {
  const T = { linhas: A.colunas, colunas: A.linhas, dados: new Float64Array(A.dados.length) };
  for (let i = 0; i < A.linhas; i++) for (let j = 0; j < A.colunas; j++) T.dados[j * A.linhas + i] = A.dados[i * A.colunas + j];
  return T;
};

// C = A·B, row-major
function multiplicar(A, B) {
  if (A.colunas !== B.linhas) throw new Error(`dimensões incompatíveis: ${A.linhas}x${A.colunas} · ${B.linhas}x${B.colunas}`);
  const C = { linhas: A.linhas, colunas: B.colunas, dados: new Float64Array(A.linhas * B.colunas) };
  for (let i = 0; i < A.linhas; i++)
    for (let k = 0; k < A.colunas; k++) {
      const aik = A.dados[i * A.colunas + k];
      for (let j = 0; j < B.colunas; j++) C.dados[i * B.colunas + j] += aik * B.dados[k * B.colunas + j];
    }
  return C;
}

function conferir(rotulo, obtido, esperado) {
  let erro = 0;
  let ok = obtido.dados.length === esperado.dados.length;
  for (let i = 0; ok && i < obtido.dados.length; i++) {
    const d = Math.abs(obtido.dados[i] - esperado.dados[i]);
    erro = Math.max(erro, d);
    ok = d <= 1e-4 * Math.abs(esperado.dados[i]) + 1e-8;
  }
  console.log(`${rotulo}: ${ok ? "OK" : "FALHOU"} (erro máx ${erro.toPrecision(3)})`);
}

const M = carregar("M"), N = carregar("N"), a = carregar("a");
conferir("MN = M * N", multiplicar(M, N), carregar("MN"));
conferir("aM = a * M", multiplicar(a, M), carregar("aM"));
// a é vetor linha 1x10; para M * a ser definido, usa-se a como coluna (10x1)
const Ma = multiplicar(M, transpor(a));
console.log("Ma = M * aᵀ (sem gabarito):", Array.from(Ma.dados, (v) => v.toFixed(4)).join(" "));
