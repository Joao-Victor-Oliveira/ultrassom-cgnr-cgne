# Plano de ataque — APS ICSM31

## 1. O que os slides dizem que vale nota

| Fonte | Ponto | Consequência no projeto |
|---|---|---|
| 01 Introdução | Avaliação: requisitos 40%, **adesão aos padrões 40%**, técnicas inovadoras 20% | Usar padrões reconhecidos (REST/HTTP, JSON, OpenAPI) e documentar a arquitetura em componentes + conectores |
| 02 Problema | Alto custo computacional, "gerenciar os recursos disponíveis no servidor", "máximo de eficiência"; ciladas: rede não confiável, centralização, custo de processamento, contingência | Fila + pool de workers, controle de admissão (não saturar), timeouts e reenvio no cliente |
| 03 Cliente-Servidor | Cliente magro × gordo; modelos síncrono/assíncrono; "síncrono em alguma parte: canal de controle" | Cliente faz o ganho de sinal e gera o relatório (gordo o suficiente); o servidor faz a reconstrução. Interação **assíncrona** (submete e consulta depois) + endpoint de status como canal de controle |
| 04 Integração | SOAP × REST; REST: leve, sem estado, fraco acoplamento, JSON | API REST/JSON. Como REST "não tem descrição formal", a **especificação OpenAPI** vira o contrato e serve de diferencial |

## 2. Arquitetura proposta

```
 ┌──────────── Cliente (Python) ────────────┐            ┌──────────── Servidor (2 versões) ─────────────┐
 │ N processos/threads de cliente           │   HTTP     │ API REST ──► Fila ──► Pool de workers          │
 │  - escolhe modelo (1|2) e sinal ao acaso │  JSON/bin  │   │  controle de admissão   │ CGNR / CGNE       │
 │  - aplica ganho γ                        │ ─────────► │   │  (503 + Retry-After)    │ H carregada 1 vez  │
 │  - espera intervalo aleatório            │            │   ▼                         ▼                   │
 │  - consulta resultado / baixa imagem     │ ◄───────── │ /status (fila, CPU, mem)   resultados + PNG    │
 │  - gera relatório (HTML/PDF)             │            │ Monitor: amostra CPU/mem/fila → CSV           │
 └──────────────────────────────────────────┘            └────────────────────────────────────────────────┘
```

Contrato da API (igual nas duas versões do servidor, para o cliente não mudar):

| Método | Rota | Função |
|---|---|---|
| POST | `/reconstrucoes` | envia `{cliente_id, sinal_id, modelo, algoritmo, g}`; responde `202 {id}` ou `503` se saturado |
| GET | `/reconstrucoes/{id}` | status + metadados (início, fim, iterações, algoritmo…) |
| GET | `/reconstrucoes/{id}/imagem` | PNG da imagem reconstruída |
| GET | `/status` | tamanho da fila, workers ocupados, CPU, memória |

Reprodutibilidade: o cliente usa uma **semente fixa**, então a sequência de sinais, ganhos e intervalos é idêntica contra os dois servidores (é requisito).

## 2.1 Descobertas da fase 0 (28/10)

Máquina: 8 núcleos, 7,6 GiB RAM, OpenBLAS 0.3.20 (com `cblas.h`), g++ 11.4, Python 3.10 + NumPy 1.26.

| Modelo | H | Imagem | S × N | Densidade | Denso | CSR |
|---|---|---|---|---|---|---|
| 1 | 50816 × 3600 | 60×60 | 794 × 64 | 15,1% | 1396 MiB | 316 MiB |
| 2 | 27904 × 900 | 30×30 | 436 × 64 | 25,4% | 192 MiB | 73 MiB |

Sinais de teste: modelo 1 → `G-1`, `G-2`, `A-60x60-1`; modelo 2 → `g-30x30-1`, `g-30x30-2`, `A-30x30-1`.

Benchmark `H·v` / `Hᵀ·v` em Python (`ferramentas/bench_matvec.py`):

| | H-2 denso | H-2 CSR | H-1 denso | H-1 CSR |
|---|---|---|---|---|
| `H·v` | 23,6 ms | 10,7 ms | 129,5 ms | 29,7 ms |
| `Hᵀ·v` | 31,3 ms | 6,5 ms | 158,5 ms | 29,8 ms |

**Decisão:** guardar H em CSR (com Hᵀ também em CSR) nas duas versões: ~4× menos memória e ~4–5× mais rápido no modelo 1.
Os CSVs são convertidos uma vez para binário (`ferramentas/converter_csv.py` → `Dados/bin/`), porque ler o CSV de 680 MB leva ~30 s.

## 3. Fases (seguindo as atividades semanais)

**Fase 0: preparação**
- Baixar do Moodle: `Dados.zip`, H e sinais dos modelos 1 e 2, para `dados/`
- Inspecionar dimensões e formato (CSV? separador?) e calcular a memória ocupada por H

**Fase 1: linguagens e BLAS** (atividade 1)
- Interpretada: ~~Python + NumPy (OpenBLAS)~~ → **JavaScript/Node.js 20, sem bibliotecas** (13/11: Python conta como fortemente tipada; D1)
- Compilada: C++17 + OpenBLAS via CBLAS (mesma BLAS do NumPy → comparação justa) — **decidido**
- Entregável: justificativa curta (suporte a BLAS, multithreading, HTTP, medição de recursos)

**Fase 2: operações básicas** (atividade 2)
- `M*N`, `a*M`, `M*a` nas duas linguagens, conferidas contra os resultados esperados do `Dados.zip` — **feito**: `python/operacoes_basicas.py` e `cpp/operacoes_basicas.cpp` conferem com o gabarito
- Primeiro benchmark: tempo de `H*v` e `Hᵀ*v`, que dominam o custo do CGNR

**Fase 3: CGNR (e CGNE) sem rede** (atividade 3)
- Implementar como biblioteca pura: `reconstruir(H, g, alg) -> (f, iteracoes)`
- Validar com os sinais de teste (as imagens precisam "fazer sentido") e comparar Python × C++ numericamente
- Medir tempo, memória e CPU por reconstrução
- **Feito (28/10):** `python/reconstrucao.py` e `cpp/reconstrucao.{hpp,cpp}`; Python e C++ concordam até 1e-14; ~140 ms (modelo 2) e ~610 ms (modelo 1) por reconstrução com 1 núcleo; gargalo é banda de memória (vazão máx. ~2,7 reconstruções/s com 2 núcleos). Detalhes em `docs/DECISOES.md`.

**Fase 4: servidor + cliente**
- Pool com ~2 workers de reconstrução e H compartilhada (D10 em `docs/DECISOES.md`)
- **Feito (28/10):** `python/servidor.py`, `cpp/servidor.cpp`, `cliente/cliente.py`, `ferramentas/executar.py`, contrato em `docs/api.yaml`. Cenário 3×15: 45/45 imagens nas duas versões, ~21 s, servidor subutilizado (fila ≤ 1); 503 + reenvio testado. Detalhes em `docs/DECISOES.md` (D11–D17, §3.6).
- Servidor Python (FastAPI ou Flask) e servidor C++ (cpp-httplib/Crow), com a mesma API
- Cliente com ≥3 instâncias simultâneas, ≥15 sinais cada
- Monitor amostrando CPU/memória/fila a cada ~100 ms, gravando em CSV

**Fase 5: saturação e controle** (atividade 4)
- **Feito (28/10):** capacidade ~4,9 img/s com 4 workers. O que satura é a fila/latência, não CPU nem memória. Implementados nos dois servidores: consulta dirigida, admissão por latência-alvo (3 s), SJF com envelhecimento e teto de memória. Na sobrecarga, a latência no servidor cai de ~18–21 s para ~2,2 s, sem perder vazão. Detalhes em `docs/DECISOES.md` (D18–D22, §3.7).
- Teste de carga: aumentar clientes/taxa até saturar (memória e CPU)
- Projetar o controle: nº de workers ≈ nº de núcleos, threads de BLAS por worker ajustadas, limite de fila e de memória → `503 + Retry-After`, cliente com backoff
- Medir antes e depois do controle

**Fase 6: relatórios**
- **Feito (28/10):** `resultados/fase6/relatorio_comparativo.html`; relatório por cliente em cada `cliente-N/relatorio.html`. Números em `docs/DECISOES.md` §3.8.
- Cliente: relatório com todas as imagens e metadados
- Comparativo: total de imagens, tempo total, gráficos de CPU e memória, média e moda da fila, tempo médio de reconstrução

## 4. Otimizações que contam como "técnica inovadora"
- Carregar H uma única vez e compartilhar entre workers (memória compartilhada / mmap), sem recarregar por requisição
- Pré-computar `c = ||HᵀH||₂` por modelo na inicialização
- Opção float32 (metade da memória, BLAS mais rápido), comparando o erro com float64
- Envio de `g` em binário (`application/octet-stream`) em vez de JSON (menos CPU para parse)
- Agendamento: priorizar o modelo 2 (menor) quando a fila cresce, ou agrupar sinais do mesmo modelo

## 5. Dúvidas para levar ao professor
1. **ε**: a fórmula `||r_{i+1}||₂ − ||r_i||₂` é quase sempre negativa. Usar o valor absoluto? O limiar "1e10-4" é `1e-4`?
2. **c e λ** estão definidos, mas não aparecem no CGNR/CGNE dados. Devem ser usados (normalização de H, regularização)? Onde?
3. ~~**"Não fortemente tipada"**: Python é dinâmica, mas fortemente tipada. Aceita, ou ele quer JavaScript/Node?~~ **Respondido (13/11):** não aceita; servidor refeito em JavaScript.
4. "Modelo da imagem definido aleatoriamente" = sortear entre modelo 1 (60×60) e modelo 2 (30×30)?
5. As duas versões precisam ter CGNR **e** CGNE, ou CGNE é opcional?

## 13/11/2026 — troca do servidor interpretado
Servidor interpretado refeito em JavaScript (`js/`: núcleo, worker, servidor, operações básicas, CLI da fase 3); fases 3–6 medidas de novo. As notas de 28/10 acima citam `python/`, que está no histórico do git (`0832ca5`). Resultados atuais em `docs/DECISOES.md` §3.
