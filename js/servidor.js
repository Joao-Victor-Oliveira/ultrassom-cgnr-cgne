// Servidor de reconstrução de imagens — versão JavaScript (Node.js: http + worker_threads).
//
// Contrato da API em docs/api.yaml (idêntico ao servidor C++). Sem dependências externas.
// Uso: node servidor.js [--porta 8001] [--workers 4] [--politica sjf|fifo] [--latencia-alvo 3]
//                       [--fila-max 0] [--memoria-max 0]
//
// Rotinas de controle de saturação (docs/DECISOES.md, D18–D21):
//   --latencia-alvo S  recusa (503) sinais cuja espera estimada na fila passe de S segundos (0 = desligado)
//   --politica sjf     menor tarefa primeiro (modelo 2 antes do 1), com envelhecimento
//   --fila-max N       limite rígido de tarefas na fila (0 = sem limite)
//   --memoria-max MiB  recusa (503) enquanto o RSS do processo passar do limite (0 = desligado)
//
// Arquitetura: a thread principal (laço de eventos) atende o HTTP e cuida da fila; as reconstruções
// rodam em `workers` threads (worker_threads) que leem H e Hᵀ da mesma memória (SharedArrayBuffer).
// Como só a thread principal mexe na fila, não há travas: o laço de eventos serializa tudo.
"use strict";

const http = require("http");
const path = require("path");
const { Worker } = require("worker_threads");
const { MODELOS, ALGORITMOS, carregarModelo } = require("./reconstrucao");

// custo inicial estimado por modelo (s), medido com 4 workers concorrentes no servidor JS (fase 4); depois aprendido por média móvel
const CUSTO_INICIAL = { 1: 1.8, 2: 0.45 };
const PESO_MEDIA_MOVEL = 0.2;
const ENVELHECIMENTO_PADRAO_S = 5.0;

const monotonico = () => performance.now() / 1e3;
const arred = (x, casas) => Math.round(x * 10 ** casas) / 10 ** casas;
const rssMib = () => process.memoryUsage.rss() / 2 ** 20;

// 2026-11-13T17:05:01.123-03:00 (mesmo formato dos outros servidores)
function agora() {
  const d = new Date();
  const p = (n, k = 2) => String(n).padStart(k, "0");
  const fuso = -d.getTimezoneOffset();
  const sinal = fuso >= 0 ? "+" : "-";
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:` +
         `${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}${sinal}${p(Math.floor(Math.abs(fuso) / 60))}:${p(Math.abs(fuso) % 60)}`;
}

class Servidor {
  constructor({ workers, politica, latenciaAlvo, filaMax, memoriaMax }) {
    Object.assign(this, { workers, politica, latenciaAlvo, filaMax, memoriaMax });
    this.modelos = {};
    for (const n of Object.keys(MODELOS)) this.modelos[n] = carregarModelo(Number(n));
    this.envelhecimento = latenciaAlvo || ENVELHECIMENTO_PADRAO_S;
    this.custo = { ...CUSTO_INICIAL };
    this.tarefas = new Map();
    this.fila = [];
    this.emExecucao = new Set();
    this.proximoId = 1;
    this.concluidas = this.rejeitadas = 0;
    this.livres = [];
    const dados = {};
    for (const [n, m] of Object.entries(this.modelos)) dados[n] = { H: m.H, Ht: m.Ht };
    for (let i = 0; i < workers; i++) {
      const w = new Worker(path.join(__dirname, "worker.js"), { workerData: { modelos: dados }, name: `worker-${i}` });
      w.on("message", (msg) => this._concluir(w, msg));
      w.on("error", (e) => { console.error(e); process.exit(1); });
      this.livres.push(w);
    }
  }

  // --- estimativas ---

  // segundos de trabalho à frente: restante das tarefas em execução + fila (até `ate`, exclusive)
  _trabalhoPendente(ate = null) {
    const t = monotonico();
    let total = 0;
    for (const e of this.emExecucao) total += Math.max(0, this.custo[e.modelo] - (t - e.tInicio));
    for (const f of this._ordemDaFila()) {
      if (f === ate) break;
      total += this.custo[f.modelo];
    }
    return total;
  }

  _chaveSjf(a, b) {
    return this.custo[a.modelo] - this.custo[b.modelo] || a.chegada - b.chegada;
  }

  _ordemDaFila() {
    return this.politica === "fifo" ? this.fila : [...this.fila].sort((a, b) => this._chaveSjf(a, b));
  }

  esperaEstimada(modelo) {
    return (this._trabalhoPendente() + this.custo[modelo]) / this.workers;
  }

  // --- API interna ---

  // devolve [tarefa, 0] se aceita ou [null, retry_after_s] se recusada
  submeter(cliente, sinal, modelo, algoritmo, g) {
    let retry = 0;
    if (this.memoriaMax && rssMib() > this.memoriaMax) retry = 2;
    else if (this.filaMax && this.fila.length >= this.filaMax) retry = 1;
    else if (this.latenciaAlvo) {
      const espera = this.esperaEstimada(modelo);
      if (espera > this.latenciaAlvo) retry = Math.max(1, Math.ceil(espera - this.latenciaAlvo));
    }
    if (retry) {
      this.rejeitadas++;
      return [null, retry];
    }
    const t = {
      id: this.proximoId++, cliente, sinal, modelo, algoritmo, g, estado: "na_fila",
      chegada: monotonico(), recebido_em: agora(), tInicio: null, inicio: null, fim: null,
      iteracoes: null, erro_final: null, duracao_ms: null, f: null,
    };
    this.tarefas.set(t.id, t);
    this.fila.push(t);
    this._despachar();
    return [t, 0];
  }

  // quando vale a pena o cliente consultar de novo esta tarefa (s)
  proximaConsulta(t) {
    if (t.estado === "na_fila") return (this._trabalhoPendente(t) + this.custo[t.modelo]) / this.workers;
    if (t.estado === "executando") return Math.max(0.05, this.custo[t.modelo] - (monotonico() - t.tInicio));
    return 0;
  }

  _retirar() {
    if (this.politica === "sjf" && monotonico() - this.fila[0].chegada < this.envelhecimento) {
      let escolhida = this.fila[0];
      for (const t of this.fila) if (this._chaveSjf(t, escolhida) < 0) escolhida = t;
      this.fila.splice(this.fila.indexOf(escolhida), 1);
      return escolhida;
    }
    return this.fila.shift();
  }

  // entrega tarefas da fila aos workers livres
  _despachar() {
    while (this.livres.length && this.fila.length) {
      const w = this.livres.pop();
      const t = this._retirar();
      this.emExecucao.add(t);
      t.estado = "executando";
      t.inicio = agora();
      t.tInicio = monotonico();
      w.tarefa = t;
      const g = t.g.buffer;
      t.g = null;
      w.postMessage({ id: t.id, modelo: t.modelo, algoritmo: t.algoritmo, g }, [g]);
    }
  }

  _concluir(w, { f, iteracoes, erro_final, duracao }) {
    const t = w.tarefa;
    w.tarefa = null;
    Object.assign(t, { f: new Float64Array(f), iteracoes, erro_final, duracao_ms: arred(duracao * 1e3, 2) });
    t.estado = "concluida";
    t.fim = agora();
    this.emExecucao.delete(t);
    this.concluidas++;
    this.custo[t.modelo] += PESO_MEDIA_MOVEL * (duracao - this.custo[t.modelo]);
    this.livres.push(w);
    this._despachar();
  }

  json(t) {
    return {
      id: t.id, cliente: t.cliente, sinal: t.sinal, modelo: t.modelo, algoritmo: t.algoritmo, estado: t.estado,
      lado: MODELOS[t.modelo][2], recebido_em: t.recebido_em, inicio: t.inicio, fim: t.fim,
      iteracoes: t.iteracoes, erro_final: t.erro_final, duracao_ms: t.duracao_ms,
      proxima_consulta_s: arred(this.proximaConsulta(t), 3),
    };
  }

  status() {
    const custo = {};
    for (const [k, v] of Object.entries(this.custo)) custo[k] = arred(v, 3);
    return {
      servidor: "js", workers: this.workers, politica: this.politica, latencia_alvo: this.latenciaAlvo,
      fila_max: this.filaMax, memoria_max: this.memoriaMax, fila: this.fila.length, executando: this.emExecucao.size,
      concluidas: this.concluidas, recebidas: this.tarefas.size, rejeitadas: this.rejeitadas,
      memoria_mib: arred(rssMib(), 1), custo_estimado_s: custo,
    };
  }
}

// --- HTTP ---

function responder(res, codigo, corpo, cabecalhos = {}) {
  const texto = JSON.stringify(corpo);
  res.writeHead(codigo, { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(texto), ...cabecalhos });
  res.end(texto);
}

const erro = (res, codigo, msg) => responder(res, codigo, { detail: msg });

function criarApp(srv) {
  return http.createServer((req, res) => {
    const url = new URL(req.url, "http://localhost");
    const partes = url.pathname.split("/").filter(Boolean);

    if (req.method === "POST" && url.pathname === "/reconstrucoes") {
      const q = url.searchParams;
      for (const p of ["cliente", "sinal", "modelo"])
        if (!q.has(p)) return erro(res, 400, `parâmetro obrigatório: ${p}`);
      const modelo = Number(q.get("modelo"));
      const algoritmo = q.get("algoritmo") ?? "cgnr";
      if (!(modelo in MODELOS)) return erro(res, 400, `modelo inválido: ${q.get("modelo")}`);
      if (!(algoritmo in ALGORITMOS)) return erro(res, 400, `algoritmo inválido: ${algoritmo}`);
      const pedacos = [];
      req.on("data", (c) => pedacos.push(c));
      req.on("end", () => {
        const corpo = Buffer.concat(pedacos);
        const esperado = srv.modelos[modelo].H.linhas;
        if (corpo.length !== esperado * 8)
          return erro(res, 400, `sinal deve ter ${esperado} float64 (${esperado * 8} bytes), recebido ${corpo.length} bytes`);
        // cópia alinhada (o Buffer pode começar em deslocamento não múltiplo de 8); float64 little-endian
        const g = new Float64Array(esperado);
        new Uint8Array(g.buffer).set(corpo);
        const [t, retry] = srv.submeter(q.get("cliente"), q.get("sinal"), modelo, algoritmo, g);
        if (!t) return responder(res, 503, { erro: "servidor saturado", retry_after_s: retry }, { "Retry-After": String(retry) });
        responder(res, 202, { id: t.id, estado: t.estado });
      });
      return;
    }

    if (req.method === "GET" && partes[0] === "reconstrucoes" && (partes.length === 2 || (partes.length === 3 && partes[2] === "imagem"))) {
      const t = srv.tarefas.get(Number(partes[1]));
      if (!t) return erro(res, 404, "reconstrução inexistente");
      if (partes.length === 2) return responder(res, 200, srv.json(t));
      if (!t.f) return erro(res, 409, "reconstrução ainda não concluída");
      res.writeHead(200, { "Content-Type": "application/octet-stream", "Content-Length": t.f.byteLength });
      return res.end(Buffer.from(t.f.buffer, t.f.byteOffset, t.f.byteLength));
    }

    if (req.method === "GET" && url.pathname === "/status") return responder(res, 200, srv.status());

    erro(res, 404, "rota inexistente");
  });
}

// --- linha de comando ---

function argumentos(argv) {
  const a = { porta: 8001, workers: 4, politica: "sjf", latenciaAlvo: 3, filaMax: 0, memoriaMax: 0 };
  const nomes = { "--porta": "porta", "--workers": "workers", "--politica": "politica",
                  "--latencia-alvo": "latenciaAlvo", "--fila-max": "filaMax", "--memoria-max": "memoriaMax" };
  for (let i = 0; i < argv.length; i += 2) {
    if (argv[i] === "--help" || !(argv[i] in nomes)) {
      console.log("uso: node servidor.js [--porta 8001] [--workers 4] [--politica sjf|fifo] " +
                  "[--latencia-alvo 3] [--fila-max 0] [--memoria-max 0]");
      process.exit(argv[i] === "--help" ? 0 : 2);
    }
    const k = nomes[argv[i]];
    a[k] = k === "politica" ? argv[i + 1] : Number(argv[i + 1]);
  }
  if (!["fifo", "sjf"].includes(a.politica)) throw new Error(`política inválida: ${a.politica}`);
  return a;
}

if (require.main === module) {
  const a = argumentos(process.argv.slice(2));
  const srv = new Servidor(a);
  const app = criarApp(srv);
  app.keepAliveTimeout = 30_000;
  app.listen(a.porta, "0.0.0.0");
  for (const s of ["SIGTERM", "SIGINT"]) process.on(s, () => process.exit(0));
}

module.exports = { Servidor, criarApp };
