// Núcleo de reconstrução de imagens em JavaScript: modelos (H em CSR), ganho de sinal, CGNR e CGNE.
//
// Sem rede: é usado pelo servidor (js/servidor.js), pelos workers de reconstrução e pelos testes da fase 3.
// Não usa bibliotecas externas: o produto esparso H·v é um laço sobre Float64Array (TypedArrays do V8),
// e os vetores de H ficam em SharedArrayBuffer para que todas as threads de worker leiam a mesma cópia.
"use strict";

const fs = require("fs");
const path = require("path");

const BIN = path.join(__dirname, "..", "Dados", "bin");

// modelo -> [arquivo de H, amostras por sensor S, lado da imagem]
const MODELOS = { 1: ["H-1", 794, 60], 2: ["H-2", 436, 30] };

const TOLERANCIA = 1e-4;
const MAX_ITERACOES = 10;

// copia `bytes` do buffer lido para um SharedArrayBuffer novo (alinhado), visto como `Tipo`
function compartilhado(Tipo, buf, inicio, n) {
  const sab = new SharedArrayBuffer(n * Tipo.BYTES_PER_ELEMENT);
  new Uint8Array(sab).set(buf.subarray(inicio, inicio + sab.byteLength));
  return new Tipo(sab);
}

// Lê o formato gerado por ferramentas/gerar_csr.py:
// int64 linhas, colunas, nnz | int64 indptr[linhas+1] | int32 indices[nnz] | float64 valores[nnz]
function lerCsr(caminho) {
  const buf = fs.readFileSync(caminho);
  const linhas = Number(buf.readBigInt64LE(0));
  const colunas = Number(buf.readBigInt64LE(8));
  const nnz = Number(buf.readBigInt64LE(16));
  let pos = 24;
  // indptr cabe em int32 (nnz < 2^31); guardar em Int32Array deixa o laço do produto mais rápido
  const indptr = new Int32Array(new SharedArrayBuffer((linhas + 1) * 4));
  for (let i = 0; i <= linhas; i++, pos += 8) indptr[i] = Number(buf.readBigInt64LE(pos));
  const indices = compartilhado(Int32Array, buf, pos, nnz);
  pos += nnz * 4;
  const valores = compartilhado(Float64Array, buf, pos, nnz);
  return { linhas, colunas, nnz, indptr, indices, valores };
}

// Hᵀ guardada explicitamente: Hᵀ·r vira leitura sequencial de CSR, como H·p (docs/DECISOES.md, D3)
function carregarModelo(numero) {
  const [nome, S, lado] = MODELOS[numero];
  return {
    numero, S, lado,
    H: lerCsr(path.join(BIN, `${nome}.csr`)),
    Ht: lerCsr(path.join(BIN, `${nome}T.csr`)),
  };
}

function carregarSinal(nome) {
  const buf = fs.readFileSync(path.join(BIN, `${nome}.f64`));
  return new Float64Array(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));
}

// γ_l = 100 + l·√l / 20, l = 1..S, aplicado a cada sensor (g agrupado por sensor: g[c·S + l])
function aplicarGanho(g, S) {
  const out = new Float64Array(g.length);
  for (let c = 0; c < g.length / S; c++)
    for (let l = 1; l <= S; l++) out[c * S + l - 1] = g[c * S + l - 1] * (100 + (1 / 20) * l * Math.sqrt(l));
  return out;
}

// y = A·x, A em CSR
function matvec(A, x, y) {
  const { linhas, indptr, indices, valores } = A;
  for (let i = 0; i < linhas; i++) {
    let s = 0;
    for (let k = indptr[i], fim = indptr[i + 1]; k < fim; k++) s += valores[k] * x[indices[k]];
    y[i] = s;
  }
  return y;
}

function dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

function cgnr(H, Ht, g, tol = TOLERANCIA, maxIt = MAX_ITERACOES) {
  const n = H.colunas;
  const f = new Float64Array(n);
  const r = Float64Array.from(g);          // r0 = g − H·f0, com f0 = 0
  const z = matvec(Ht, r, new Float64Array(n));
  const p = Float64Array.from(z);
  const w = new Float64Array(H.linhas);
  let zz = dot(z, z);
  let normaR = Math.sqrt(dot(r, r));
  const erros = [];
  for (let i = 0; i < maxIt; i++) {
    matvec(H, p, w);
    const alfa = zz / dot(w, w);
    for (let j = 0; j < n; j++) f[j] += alfa * p[j];
    for (let j = 0; j < r.length; j++) r[j] -= alfa * w[j];
    matvec(Ht, r, z);
    const zzNovo = dot(z, z);
    const beta = zzNovo / zz;
    for (let j = 0; j < n; j++) p[j] = z[j] + beta * p[j];
    zz = zzNovo;

    const normaRNova = Math.sqrt(dot(r, r));
    const erro = Math.abs(normaRNova - normaR);
    erros.push(erro);
    normaR = normaRNova;
    if (erro < tol) return { f, iteracoes: i + 1, erros };
  }
  return { f, iteracoes: maxIt, erros };
}

function cgne(H, Ht, g, tol = TOLERANCIA, maxIt = MAX_ITERACOES) {
  const n = H.colunas;
  const f = new Float64Array(n);
  const r = Float64Array.from(g);
  const p = matvec(Ht, r, new Float64Array(n));
  const Hp = new Float64Array(H.linhas);
  const Htr = new Float64Array(n);
  let rr = dot(r, r);
  let normaR = Math.sqrt(rr);
  const erros = [];
  for (let i = 0; i < maxIt; i++) {
    const alfa = rr / dot(p, p);
    for (let j = 0; j < n; j++) f[j] += alfa * p[j];
    matvec(H, p, Hp);
    for (let j = 0; j < r.length; j++) r[j] -= alfa * Hp[j];
    const rrNovo = dot(r, r);
    const beta = rrNovo / rr;
    matvec(Ht, r, Htr);
    for (let j = 0; j < n; j++) p[j] = Htr[j] + beta * p[j];
    rr = rrNovo;

    const normaRNova = Math.sqrt(rr);
    const erro = Math.abs(normaRNova - normaR);
    erros.push(erro);
    normaR = normaRNova;
    if (erro < tol) return { f, iteracoes: i + 1, erros };
  }
  return { f, iteracoes: maxIt, erros };
}

const ALGORITMOS = { cgnr, cgne };

module.exports = {
  BIN, MODELOS, TOLERANCIA, MAX_ITERACOES, ALGORITMOS,
  lerCsr, carregarModelo, carregarSinal, aplicarGanho, matvec, dot, cgnr, cgne,
};
