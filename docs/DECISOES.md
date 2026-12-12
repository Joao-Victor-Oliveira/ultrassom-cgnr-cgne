# Registro de decisões e comparações

Projeto APS — ICSM31 Desenvolvimento Integrado de Sistemas (UTFPR). Este documento registra **o que foi decidido, por quê, e com quais medições**, para servir de base ao relatório comparativo final.

Última atualização: 13/11/2026 (servidor interpretado trocado de Python para JavaScript, D1; fases 3 a 6 medidas de novo).

---

## 1. Ambiente de medição

Todas as medições abaixo foram feitas nesta máquina; os números só são comparáveis entre si.

| Item | Valor |
|---|---|
| CPU | Intel Core i5-1135G7 (4 núcleos / 8 threads, 2,4 GHz, L3 8 MiB) |
| RAM | 7,6 GiB (+ 8 GiB swap) |
| SO | Linux 6.8 (Ubuntu 22.04) |
| Node.js | 20.20.1 (V8), sem pacotes npm — servidor interpretado |
| Python | 3.10.12, NumPy 2.2.6, SciPy 1.15.3 (venv em `.venv/`) — cliente e ferramentas |
| C++ | g++ 11.4, C++17, `-O3 -march=native`, OpenMP |
| BLAS | OpenBLAS (0.3.29 embutido no NumPy; 0.3.20 do sistema no C++) |

---

## 2. Decisões

### D1 — Linguagens: JavaScript/Node.js (interpretada, não fortemente tipada) e C++ (compilada, fortemente tipada)
- **Decisão (revista em 13/11/2026):** servidor interpretado em **JavaScript (Node.js 20)**, sem bibliotecas externas; servidor compilado em **C++17 + OpenBLAS** (CBLAS) e OpenMP.
- **Histórico:** até 13/11 a versão interpretada era Python + NumPy/SciPy. Python tem tipagem dinâmica, mas **forte** (`"1" + 1` é `TypeError`), e em 13/11 ficou definido que ele conta como fortemente tipada, portanto não atende o requisito. O JavaScript tem tipagem dinâmica e **fraca** (`"1" + 1 === "11"`, `"2" * 3 === 6`, coerções implícitas), e o Node é interpretado pelo V8 (com JIT). O código Python continua no histórico do git (commit `0832ca5`).
- **Consequência para a comparação:** com Python, o produto esparso rodava dentro do SciPy (C compilado), e as duas versões empatavam no núcleo. Em JavaScript não há BLAS esparso maduro, então o produto `H·v` é um laço em `Float64Array` compilado pelo JIT. **Agora a comparação mede de fato a linguagem**, também no núcleo numérico.
- **Por que sem bibliotecas no JS:** o produto CSR é um laço de 5 linhas, e o Node já traz HTTP (`http`) e threads com memória compartilhada (`worker_threads` + `SharedArrayBuffer`). Assim não é preciso `npm install`, e o servidor roda em qualquer máquina com Node.

### D2 — Converter os CSVs para binário uma única vez
- **Decisão:** `ferramentas/converter_csv.py` converte cada CSV para `Dados/bin/<nome>.f64` (float64, row-major) + `<nome>.json` (dimensões).
- **Motivo:** ler o `H-1.csv` (680 MB de texto) leva **~30 s e usa ~4,5 GB de pico**. Em binário a carga leva entre 0,2 e 0,3 s. Um servidor que lesse CSV a cada partida seria inviável.

### D3 — Guardar H como matriz esparsa (CSR), com Hᵀ explícita
- **Evidência:** H tem poucos valores não nulos.

  | Modelo | H | Imagem | S × N | Não-zeros | Densidade | Denso | CSR |
  |---|---|---|---|---|---|---|---|
  | 1 | 50816 × 3600 | 60×60 | 794 × 64 | 27,6 M | 15,1% | 1396 MiB | 316 MiB |
  | 2 | 27904 × 900 | 30×30 | 436 × 64 | 6,4 M | 25,4% | 192 MiB | 73 MiB |

- **Benchmark** `H·v` / `Hᵀ·v` em Python (`ferramentas/bench_matvec.py`, média de 10):

  | | H-2 denso | H-2 CSR | H-1 denso | H-1 CSR |
  |---|---|---|---|---|
  | `H·v` | 23,6 ms | 10,7 ms | 129,5 ms | **29,7 ms** |
  | `Hᵀ·v` | 31,3 ms | 6,5 ms | 158,5 ms | **29,8 ms** |

- **Decisão:** CSR nas duas versões. `ferramentas/gerar_csr.py` grava `H-n.csr` e `H-nT.csr` num formato binário simples (cabeçalho + `indptr` int64 + `indices` int32 + `valores` float64), lido diretamente pelo JavaScript, pelo C++ e pelas ferramentas Python.
- **Por que guardar Hᵀ separada:** `Hᵀ·r` sobre a CSR de H vira um *scatter* (escrita em posições aleatórias) e não paraleliza bem. Com Hᵀ em CSR, os dois produtos são leituras sequenciais. O custo é o dobro da memória (633 MiB no modelo 1), ainda menos da metade do H denso.
- **Ganho:** ~4,4× menos memória e ~4–5× mais rápido no modelo 1. O livro de referência da disciplina (Saad, *Iterative Methods for Sparse Linear Systems*) trata exatamente esse cenário.

### D4 — Ordem dos elementos de g: agrupado por sensor
- **Decisão:** `g[c·S + l]`, ou seja, as S amostras do sensor 0, depois as do sensor 1, e assim por diante.
- **Evidência:** reorganizando `G-1` como 64 blocos de 794 amostras, cada bloco começa com ~96 zeros e o sinal decai ao longo do bloco, o perfil de eco do slide 02 (pulso → ecos atenuados com a profundidade). A hipótese intercalada não mostra esse padrão.
- **Consequência:** o ganho γ_l é aplicado por amostra *dentro* de cada bloco de sensor, como no pseudocódigo (`for c … for l …`).

### D5 — Ordem da imagem: coluna (convenção MATLAB)
- **Decisão:** `f` (3600 ou 900 elementos) é reorganizado em `lado × lado` em ordem de coluna (`order="F"`).
- **Evidência:** as imagens resultantes mostram alvos pontuais organizados em linhas por profundidade (ver §3.5).

### D6 — Critério de parada
- **Decisão (provisória):** parar quando `|‖r_{i+1}‖₂ − ‖r_i‖₂| < 1e-4` ou após 10 iterações.
- **Motivo:** o enunciado define `ε = ‖r_{i+1}‖₂ − ‖r_i‖₂`, que é negativo sempre que o resíduo diminui. Sem o valor absoluto, o critério pararia na 1ª iteração. "1e10-4" foi lido como `1e-4`.
- **Observação:** o ε é **absoluto**, então depende da escala do sinal. Os sinais `G-*` brutos têm amplitude ~1e-6 e "convergem" em 2 iterações sem terem convergido de fato (imagem borrada, §3.5). Com o ganho aplicado, chegam ao limite de 10. Os sinais `A-*` têm amplitude ~1e2–1e4 e nunca atingem 1e-4. Um critério relativo (`ε / ‖g‖`) seria mais robusto, mas não é o que o enunciado pede.

### D7 — Ganho de sinal sempre aplicado (no cliente)
- O enunciado exige o ganho no cliente. Os testes confirmam que ele também é necessário para a qualidade: compensa a atenuação com a profundidade e evita a parada prematura da D6.
- Na fase 3, o ganho é aplicado pelo próprio programa de teste, para simular o que o cliente fará.

### D8 — CGNR como algoritmo principal; CGNE mantido para comparação
- **Evidência:** nos sinais `A-30x30-1` e `A-60x60-1` (dados reais, com ruído), o ε do **CGNE cresce** ao longo das iterações (de 1e7 para 3,6e7, por exemplo), enquanto o do CGNR cai (de 5e5 para 1,2e3).
- **Explicação:** H é sobredeterminada (50816 equações × 3600 incógnitas) e o sinal com ruído torna o sistema inconsistente. O CGNE resolve `H·Hᵀ·y = g` e supõe que existe solução exata. O CGNR minimiza `‖g − H·f‖₂` (mínimos quadrados), que é a formulação adequada a esse caso.
- Nos sinais sintéticos (`G-*`, `g-30x30-*`) os dois produzem imagens equivalentes.

### D9 — Ambiente Python isolado (venv)
- O SciPy do sistema (1.8, via apt) é incompatível com o NumPy do usuário (1.26) e emite aviso. Por isso foi criado o `.venv/` com NumPy 2.2.6, SciPy 1.15.3, pandas, Pillow, psutil e matplotlib.
- Depois da D1 revista, o Python ficou só no **cliente e nas ferramentas** (conversão de dados, orquestração, gráficos, relatórios), que o enunciado não restringe.

### D10 — Paralelismo: o gargalo é a banda de memória, não a CPU
- **Evidência:** ver §3.4. A vazão do modelo 1 satura em **~2,7 reconstruções/s com 2 núcleos**, seja com 2 threads numa reconstrução, seja com 2 reconstruções de 1 thread. Com 8 núcleos ela **cai** (2,2–2,4/s).
- **Explicação:** cada iteração do CGNR lê H e Hᵀ inteiras (2 × 316 MiB). Dez iterações movem ~6,3 GB da RAM por reconstrução: ~10 GB/s com 1 núcleo e ~17 GB/s no pico, que é praticamente o limite de banda deste notebook.
- **Decisões para as fases 4 e 5:**
  - O servidor terá **~2 workers de reconstrução**. Mais workers só gastam CPU e pioram a vazão.
  - O controle de saturação deve limitar a concorrência de reconstruções, não apenas medir CPU.
  - H é carregada **uma vez** e compartilhada entre os workers. Se cada worker carregasse sua cópia, 4 workers ocupariam ~2,5 GiB à toa.
  - Otimização candidata: valores de H em float32 (12 → 8 bytes por não-zero, ~1,5× menos tráfego de memória). Precisa validar o impacto na imagem.

### D11 — Arquitetura cliente-servidor: API REST única, especificada em OpenAPI
- **Decisão:** os dois servidores implementam o **mesmo contrato**, descrito em `docs/api.yaml` (OpenAPI 3.0). Assim o cliente é um só e a comparação mede apenas o servidor.
- **Motivo (slide 04):** REST é leve, sem estado e com fraco acoplamento, mas "não existe descrição formal do serviço". O OpenAPI preenche essa lacuna e atende o critério de **adesão a padrões** (40% da nota).
- **Endpoints:** `POST /reconstrucoes`, `GET /reconstrucoes/{id}`, `GET /reconstrucoes/{id}/imagem`, `GET /status`.
- **Bibliotecas:** JavaScript com o módulo `http` nativo do Node; C++ com cpp-httplib v0.18.3 (um único header em `cpp/third_party/`, sem dependências). (Até 13/11 a versão interpretada usava FastAPI + Uvicorn.)

### D12 — Interação assíncrona com consulta periódica (polling)
- **Decisão:** o `POST` responde **202 Accepted** com um `id` assim que o sinal entra na fila. O cliente consulta `GET /reconstrucoes/{id}` a cada 250 ms e baixa a imagem quando o estado é `concluida`.
- **Motivo (slide 03):** a reconstrução leva de 0,1 a 1 s, mais o tempo de fila. Uma requisição síncrona prenderia uma conexão HTTP durante todo esse tempo e um timeout de rede derrubaria trabalho já feito. No modelo assíncrono, o cliente distingue "servidor ocupado" de "servidor caiu" (o `/status` responde).
- `/status` é o "canal de controle síncrono em alguma parte" do slide 03: o orquestrador o usa para medir a fila, e o controle de saturação da fase 5 vai usá-lo.

### D13 — Sinal e imagem trafegam em binário, não em JSON
- **Decisão:** `g` vai no corpo do `POST` como `application/octet-stream` (float64 little-endian), e os metadados vão na query string. A imagem `f` volta do mesmo jeito.
- **Motivo:** o sinal do modelo 1 tem 50816 números: 397 KiB em binário contra ~1 MiB em JSON, além do custo de converter texto↔número nas duas pontas. O formato está descrito no `api.yaml`, então continua sendo um contrato padronizado.

### D14 — Cliente "gordo" na medida certa
- **Ficam no cliente:** o ganho de sinal (exigência do enunciado), o sorteio da sequência, a conversão de `f` para PNG e o relatório.
- **Ficam no servidor:** só a reconstrução, que é a parte cara.
- **Motivo (slide 03):** gerar o PNG no cliente mantém os dois servidores idênticos e enxutos (o C++ não precisa de biblioteca de imagem) e tira trabalho do servidor, que é o gargalo.

### D15 — Sequência reproduzível e "ganho aleatório"
- **Decisão:** antes de enviar qualquer coisa, cada cliente sorteia o plano inteiro com `random.Random(semente·1000 + id)`: para cada sinal, o modelo (1 ou 2), o arquivo de teste daquele modelo, o **fator de ganho** em [0,5; 1,5] (multiplica γ_l), o algoritmo (CGNR/CGNE, se `aleatorio`) e o intervalo de espera.
- **Motivo:** com a mesma semente, a sequência é **idêntica** para os dois servidores (requisito) e não depende do tempo de resposta. "Ganho definido aleatoriamente" foi interpretado como um fator aleatório sobre a fórmula de γ. Pergunta pendente (§5).

### D16 — Pool de workers com fila e controle de admissão
- **JavaScript:** a thread principal (laço de eventos) atende o HTTP e é dona da fila; as reconstruções rodam em `worker_threads`. H e Hᵀ ficam em `SharedArrayBuffer`, então os workers leem **a mesma cópia**, sem duplicar os 779 MiB. O sinal vai para o worker e a imagem volta por transferência de `ArrayBuffer` (sem cópia). Como só a thread principal mexe na fila, não há mutex: o laço de eventos serializa tudo. (A versão Python usava `ThreadPoolExecutor`; o SciPy libera o GIL no produto esparso.)
- **C++:** 2 `std::thread` consumindo uma `std::deque` protegida por mutex + `condition_variable`; OpenMP com 1 thread por worker (`omp_set_num_threads`).
- **Nos dois:** o BLAS fica fixo em 1 thread, os dois modelos são carregados uma vez na inicialização, e o parâmetro `--fila-max` recusa novos sinais com **503 + `Retry-After: 1`** quando a fila está cheia. O cliente respeita o `Retry-After` e reenvia. Em falha de rede, tenta de novo com espera exponencial (0,5 → 8 s, até 5 tentativas). A calibração do limite fica para a fase 5.
- **Atualizado na fase 5:** o padrão passou a **4 workers** (D18), e as duas versões ganharam uma fila própria (lista + condição) no lugar do `ThreadPoolExecutor`, para permitir o escalonamento SJF (D20). Depois de 5 min recebendo 503, o cliente desiste e registra o sinal como falha.

### D17 — Medição externa e igual para os dois servidores
- `ferramentas/executar.py` sobe o servidor, dispara os clientes **simultaneamente** (processos separados) e, a cada 100 ms, registra em `monitor.csv` a CPU e a memória (RSS) do processo servidor, via psutil, e a fila, via `/status`.
- Fila média e moda são calculadas sobre amostras em intervalos fixos, ou seja, são **ponderadas pelo tempo**, restritas ao período ativo (do 1º sinal recebido à última reconstrução).
- **Ressalva sobre a moda:** quando a fila só sobe e desce (um surto seguido de drenagem), cada valor aparece poucas vezes e a moda vira ruído. Por isso o resumo também traz a **mediana**.

### D18 — 4 workers por servidor (revisão da D10)
- **Evidência (§3.7.1):** com mistura de modelos 1 e 2 e envio contínuo, a vazão máxima do C++ foi de 2,6 img/s com 1 worker, 4,4 com 2, **4,9 com 4** e 4,2 com 8. No JS: 0,9, 1,9, **2,65** e 2,6. (A rodada original com Python deu 2,7 / 3,7 / 4,3 / 3,8.)
- A D10 previa 2 workers a partir de um teste só com o modelo 1. Com o modelo 2 na mistura (H de 146 MiB, que aproveita melhor o cache), 4 workers ainda rendem ~10% a mais. Com 8 eles voltam a disputar a banda de memória.
- **Custo:** 4 workers usam ~400% de CPU contra ~200% com 2. Como o objetivo do enunciado é "o maior número de imagens no menor tempo", foi escolhido 4. Num cenário de eficiência energética (ver *Green Software* nas referências), 2 workers entregariam ~85–90% da vazão com metade da CPU.

### D19 — O que satura e o que não satura (diagnóstico da fase 5)
Medido em §3.7.2 e §3.7.3:
- **CPU e memória não saturam:** o pool fixo limita a CPU a ~400%, e a memória fica estável (800–930 MiB), porque um sinal na fila ocupa só 400 KB e H é compartilhada.
- **A fila e a latência saturam:** a capacidade é de **~4,9 img/s no C++ e ~2,7 img/s no JS**. Acima disso a fila cresce sem limite (até 172 sinais) e a latência no servidor chega a 18–20 s em média no C++ e 34–35 s no JS (p95 de 34–36 s e 66 s).
- **O polling fixo vira carga:** com 170 tarefas pendentes, os clientes faziam ~13 mil consultas (≈ 360/s). No servidor Python (versão anterior à D1 revista), essas consultas disputavam o GIL com os workers: a CPU subia para ~450% e a vazão caía.
- Logo, controlar a saturação significa **limitar a fila pelo tempo de espera e reduzir o trabalho inútil**. Pôr mais recursos não resolve.

### D20 — Rotinas de controle implementadas (nos dois servidores, com a mesma lógica)
1. **Consulta dirigida pelo servidor.** O `GET /reconstrucoes/{id}` devolve `proxima_consulta_s`: a estimativa de quando a tarefa termina (trabalho à frente na fila ÷ workers + custo próprio). O cliente agenda a próxima consulta para esse instante (limitado entre 0,05 e 5 s), em vez de consultar a cada 250 ms.
2. **Admissão por latência-alvo** (`--latencia-alvo`, padrão 3 s). Ao receber um sinal, o servidor estima a espera: (restante das tarefas em execução + custo das tarefas na fila + custo do novo sinal) ÷ workers. Se passar do alvo, responde **503** com `Retry-After = ⌈espera − alvo⌉`. O custo por modelo é **aprendido** por média móvel exponencial (peso 0,2) a partir das durações reais, com valor inicial de 1,2 s (modelo 1) e 0,3 s (modelo 2) no C++ e de 1,8 s e 0,45 s no JavaScript, medidos com 4 workers concorrentes em cada versão. Um limite baseado em tempo, e não em número de sinais, acompanha a diferença de 4× entre os modelos.
3. **Escalonamento SJF com envelhecimento** (`--politica sjf`). O worker escolhe a tarefa de menor custo estimado (modelo 2 antes do 1; FIFO em caso de empate), exceto quando a mais antiga já espera há mais que a latência-alvo: aí ela passa na frente, para não ficar esperando para sempre. Concluir as tarefas curtas primeiro reduz a latência média, que é o critério "mais imagens no menor tempo".
4. **Proteção de memória** (`--memoria-max`). Enquanto o RSS do processo (lido de `/proc/self/statm`) passar do teto, o servidor recusa novos sinais com 503 + `Retry-After: 2`. No cenário medido ela não dispara (o RSS fica estável), mas protege contra cargas com sinais maiores ou mais modelos. Foi testada à parte, com teto abaixo do RSS base: os dois servidores recusaram corretamente.
- **Configuração padrão final:** 4 workers, SJF, latência-alvo de 3 s, fila sem limite rígido, sem teto de memória, consulta dirigida.

### D21 — O que o controle faz e o que ele não faz
- O controle **não aumenta a capacidade**. A vazão fica em ~4,3–5,0 img/s no C++ e ~2,5–2,8 img/s no JS em todos os cenários, e o tempo total para processar os 180 sinais quase não muda (36–42 s no C++, 63–71 s no JS).
- O que ele faz: **mantém a latência no servidor perto do alvo** (média de 2,3–3,1 s e p95 de 3,7–5,0 s, contra 18–35 s e 34–66 s sem controle), **mantém a fila curta** (média de 4–10 em vez de 83–85) e **devolve a pressão ao cliente**. Com o 503, o cliente segura o próximo envio (backpressure), em vez de despejar sinais numa fila que só cresce.
- A latência ponta a ponta medida no cliente inclui as esperas por 503 (3,6–5,1 s em média). Ela cai em relação ao cenário sem controle porque cada cliente, bloqueado no reenvio, não manda os sinais seguintes antes da hora.

### D22 — Bug encontrado pelo monitoramento: pool HTTP do C++ esgotado
- **Sintoma:** no primeiro gráfico da fase 5, as séries do C++ tinham trechos de até 20 s sem amostras. O `/status` não respondia.
- **Causa:** o cpp-httplib dedica uma thread a cada conexão keep-alive (até 5 s ociosa), e o pool padrão tem `max(8, núcleos − 1) = 8` threads. Com 6 clientes × 2 sessões HTTP + o monitor (13 conexões), as conexões excedentes esperavam na fila do pool. O servidor interpretado (Uvicorn antes, `http` do Node agora) é assíncrono e não tem esse limite.
- **Efeito colateral enganoso:** os clientes do C++ ficavam presos nos envios. Isso funcionava como um controle de admissão acidental e fazia o C++ parecer bem melhor na sobrecarga (latência média de 11 s contra 21 s). **Os números foram descartados** e os experimentos `carga` e `controle` foram refeitos.
- **Correção:** opção `--threads-http`, com padrão 64 (threads de I/O ociosas custam quase nada). O experimento `workers` usa 3 clientes (7 conexões) e não foi afetado.

### D23 — Metadados gravados na própria imagem
- **Requisito:** "cada imagem deve conter" cliente, sinal, algoritmo, início e término da reconstrução e nº de iterações. Até 28/10 esses dados ficavam só no `relatorio.html` e no `dados.json`; o PNG era a imagem pura.
- **Decisão (11/11):** o cliente grava os metadados de duas formas no PNG: (1) uma **legenda visível** numa faixa abaixo da imagem (240×240 → 240×332), que aparece em qualquer visualizador; (2) **campos de texto do PNG** (iTXt: `cliente`, `sinal`, `algoritmo`, `inicio`, `fim`, `iteracoes`, `modelo`, `fator_ganho`, `erro_final`, `duracao_ms`, `servidor`), legíveis por programa.
- Fica no cliente (D14): o servidor continua sem biblioteca de imagem.
- As 4 590 imagens das execuções anteriores foram rotuladas a partir dos `dados.json` com `ferramentas/rotular_imagens.py`, sem refazer as medições.

---

## 3. Comparações e medições

### 3.1 Operações básicas (atividade 2)
`js/operacoes_basicas.js` e `cpp/operacoes_basicas.cpp`, com os dados do `Dados.zip` (`M`, `N` 10×10; `a` 1×10):

| Operação | JavaScript | C++ | Observação |
|---|---|---|---|
| `MN = M·N` | OK (erro 0) | OK (erro 0) | |
| `aM = a·M` | OK (erro 0,0047) | OK (erro 0,0047) | o gabarito está arredondado em 2 casas |
| `Ma = M·aᵀ` | idêntico ao C++ | idêntico ao JavaScript | sem gabarito; `a` é vetor linha, então usa-se `aᵀ` |

### 3.2 Concordância numérica JavaScript × C++ (fase 3)
Maior diferença relativa entre as imagens `f` dos dois programas, nos 3 sinais de cada modelo, com ganho:

| | CGNR | CGNE |
|---|---|---|
| Modelo 1 | 1,2e-14 | 2,8e-13 |
| Modelo 2 | 8,6e-16 | 2,4e-14 |

As duas implementações são **numericamente idênticas** (erro de arredondamento de double; a ordem das somas difere um pouco entre o laço do JS e o OpenMP/BLAS do C++). A versão Python anterior também concordava com as duas (< 3e-13).

### 3.3 Desempenho por reconstrução (fase 3)
`ferramentas/fase3_benchmark.py`: um processo por configuração, que carrega o modelo uma vez e reconstrói 3 sinais × 5 repetições. CPU e memória foram amostradas com psutil a cada 50 ms. Todos os casos rodaram 10 iterações.

| Modelo | Alg. | Implementação | Carga H (ms) | Reconstrução (ms) | CPU médio | RSS pico (MiB) |
|---|---|---|---|---|---|---|
| 2 | CGNR | JavaScript | 116 | 313,0 ± 26,4 | 100% | 221 |
| 2 | CGNR | C++ 1 thread | 95 | 146,0 ± 6,7 | 97% | 153 |
| 2 | CGNR | C++ 8 threads | 76 | 99,4 ± 9,8 | 688% | 153 |
| 2 | CGNE | JavaScript | 108 | 325,4 ± 33,3 | 100% | 263 |
| 2 | CGNE | C++ 1 thread | 78 | 145,2 ± 7,9 | 97% | 153 |
| 2 | CGNE | C++ 8 threads | 71 | 100,5 ± 9,8 | 689% | 153 |
| 1 | CGNR | JavaScript | 530 | 1308,8 ± 43,5 | 100% | 1024 |
| 1 | CGNR | C++ 1 thread | 321 | 649,0 ± 39,3 | 99% | 641 |
| 1 | CGNR | C++ 8 threads | 294 | 428,8 ± 59,5 | 706% | 641 |
| 1 | CGNE | JavaScript | 445 | 1430,0 ± 109,3 | 100% | 1024 |
| 1 | CGNE | C++ 1 thread | 310 | 628,4 ± 13,6 | 99% | 641 |
| 1 | CGNE | C++ 8 threads | 309 | 389,3 ± 17,7 | 716% | 641 |

**Leitura:**
- **Com 1 thread, o C++ é ~2,1× mais rápido que o JavaScript** nos dois modelos e nos dois algoritmos. Quase todo o tempo está no produto esparso. No C++ ele é código compilado com `-O3 -march=native` (vetorizado); no JS é o mesmo laço, compilado em tempo de execução pelo JIT do V8, que não vetoriza e paga as verificações de limites dos `TypedArray`.
- Na versão Python anterior, as duas linguagens empatavam (~608 ms no modelo 1), porque o produto rodava dentro do SciPy, em C. **O JavaScript sem bibliotecas expõe a diferença de linguagem que o Python escondia.**
- O pico de RSS do JS no modelo 1 (1 024 MiB) inclui o arquivo lido inteiro antes de ser copiado para os `SharedArrayBuffer`. Depois da carga, a ocupação cai (ver §3.6).
- **C++ com 8 threads** é ~1,5× mais rápido por reconstrução, mas usa ~7× mais CPU (ver D10).
- O modelo 1 custa ~4,2–4,4× o modelo 2, proporcional ao número de não-zeros (27,6 M × 6,4 M).

### 3.4 Vazão com reconstruções em paralelo (modelo 1, CGNR, C++)
`ferramentas/fase3_vazao.py`: k processos simultâneos × t threads OpenMP cada, 6 reconstruções por processo.

| Processos × threads | Núcleos usados | Vazão (reconstr./s) | Ganho sobre 1×1 |
|---|---|---|---|
| 1 × 1 | 1 | 1,65 | 1,00× |
| 1 × 2 | 2 | 2,70 | 1,64× |
| 1 × 4 | 4 | 2,74 | 1,66× |
| 1 × 8 | 8 | 2,44 | 1,48× |
| 2 × 1 | 2 | 2,70 | 1,64× |
| 4 × 1 | 4 | 2,66 | 1,62× |
| 8 × 1 | 8 | 2,21 | 1,34× |
| 2 × 4 | 8 | 2,49 | 1,51× |

O teto é ~2,7 reconstruções/s, atingido com apenas 2 núcleos (D10).

### 3.5 Qualidade das imagens
![Comparativo de reconstruções](../resultados/fase3/comparativo_imagens.png)

`resultados/fase3/comparativo_imagens.png`. Colunas: CGNR sem ganho | CGNR com ganho | CGNE com ganho.

| Sinal | Sem ganho | Com ganho |
|---|---|---|
| `G-1`, `G-2` (60×60) | 2–3 iterações, pontos borrados horizontalmente | 10 iterações, pontos nítidos, alvos profundos visíveis |
| `g-30x30-1/2` (30×30) | 2 iterações, pontos espalhados | 10 iterações, pontos nítidos |
| `A-60x60-1`, `A-30x30-1` | ruidoso | CGNR mostra os alvos; CGNE fica dominado por ruído (diverge, D8) |

Tempos de referência de uma passagem (Python, inclui a 1ª chamada): modelo 2 ≈ 40 ms com 2 iterações e ≈ 160 ms com 10; modelo 1 ≈ 170–290 ms com 2–3 iterações e ≈ 800 ms com 10.

### 3.6 Fase 4: cenário oficial, servidor JavaScript × C++
`ferramentas/executar.py --servidor {js,cpp}`: 3 clientes simultâneos × 15 sinais, semente 42, intervalos de 0,5 a 2 s, configuração padrão (4 workers, SJF, latência-alvo 3 s). Dados brutos em `resultados/execucoes/fase4-{js,cpp}/`.

| Métrica | JavaScript | C++ |
|---|---|---|
| Imagens reconstruídas | 45 / 45 | 45 / 45 |
| Falhas | 0 | 0 |
| Tempo total de execução (1º recebido → último fim) | 22,52 s | 21,27 s |
| Tempo médio de reconstrução | 1 393 ms (modelo 1: 1 992; modelo 2: 495) | 505 ms (modelo 1: 726; modelo 2: 173) |
| Latência média (envio → imagem no cliente) | 1 523 ms | 660 ms |
| Fila média / moda / máxima | 0,13 / 0 / 1 | 0 / 0 / 0 |
| CPU média / pico (100% = 1 núcleo) | 294% / 431% | 149% / 309% |
| Memória média / pico | 895 / 907 MiB | 799 / 801 MiB |

**Leitura:**
- As sequências enviadas foram idênticas, e os dois servidores produziram as mesmas iterações e erros por sinal.
- Com esse ritmo (~1,7 sinal/s no total), **as duas versões dão conta da carga**, e o tempo total é ditado pelos clientes. O JS termina ~1,2 s depois só porque a última imagem leva mais para ficar pronta.
- **Onde a linguagem aparece:** cada imagem leva ~2,8× mais no JS (1,4 s × 0,5 s), e o JS usa o dobro da CPU para fazer o mesmo trabalho. Também usa ~95 MiB a mais (V8 e os isolados dos 4 workers).
- Na rodada original (28/10, servidor Python × C++, 2 workers) as duas versões empataram em tudo menos memória: o Python delegava o produto esparso ao SciPy.

### 3.7 Fase 5: testes de saturação e controle
`ferramentas/fase5_saturacao.py {workers,carga,controle}`. Tabelas completas em `resultados/fase5/*.md`, dados brutos em `resultados/fase5/<experimento>/`.

#### 3.7.1 Vazão máxima × nº de workers
3 clientes × 30 sinais, envio contínuo (0–50 ms), sem controle, FIFO, polling fixo.

| Workers | Vazão JS | Vazão C++ | Latência média JS / C++ | CPU média JS / C++ |
|---|---|---|---|---|
| 1 | 0,93 img/s | 2,59 img/s | 51,5 / 17,8 s | 103% / 101% |
| 2 | 1,90 | 4,39 | 24,7 / 10,4 s | 203% / 199% |
| **4** | **2,65** | **4,89** | 17,5 / 9,3 s | 400% / 394% |
| 8 | 2,62 | 4,16 | 18,0 / 11,4 s | 729% / 716% |

- **4 workers continua sendo o melhor nas duas versões** (D18).
- **As duas escalam de jeitos diferentes.** O JS dobra de 1 para 2 workers (0,93 → 1,90, ×2,0) e ganha mais 40% com 4: cada worker é limitado pela CPU (o laço do JIT é lento demais para esgotar a banda de memória). O C++ já é limitado pela banda de memória com 2 workers (×1,7, depois só +11%) e piora com 8 (D10).
- Com 4 workers, o C++ entrega **1,85× a vazão** do JS.

#### 3.7.2 Carga crescente, sem controle (4 workers, FIFO, consulta dirigida)

| Carga (intervalo entre envios) | Servidor | Vazão (img/s) | Latência no servidor: média / p95 | Fila: média / máx. | CPU média | Memória pico |
|---|---|---|---|---|---|---|
| leve, 3 × 30 (0,5–2 s) | JS | 1,98 | 1,5 / 3,1 s | 0,5 / 4 | 280% | 937 MiB |
| | C++ | 2,03 | 0,43 / 0,82 s | 0 / 0 | 142% | 803 MiB |
| média, 3 × 30 (0,2–0,8 s) | JS | 3,47 | 5,8 / 9,8 s | 16,4 / 34 | 391% | 961 MiB |
| | C++ | 4,88 | 1,8 / 3,3 s | 4,9 / 13 | 369% | 809 MiB |
| alta, 3 × 30 (0,1–0,4 s) | JS | 2,66 | 13,3 / 24,0 s | 31,4 / 62 | 394% | 958 MiB |
| | C++ | 5,13 | 5,5 / 9,0 s | 24,4 / 48 | 394% | 820 MiB |
| sobrecarga, 6 × 30 (0–0,1 s) | JS | 2,66 | 33,7 / 63,1 s | 85,7 / 172 | 398% | 1 032 MiB |
| | C++ | 4,46 | 19,7 / 36,8 s | 83,9 / 170 | 397% | 857 MiB |

- **O JS satura antes.** Com carga leve as duas versões dão conta (vazão = ritmo de chegada, ~2 img/s), mas o JS já usa o dobro da CPU e cada imagem espera ~3,5× mais. Na carga média (~6 sinais/s chegando), o JS chega ao teto de ~2,7 img/s e a fila cresce; o C++ ainda acompanha (4,9 img/s).
- Acima da saturação, CPU e vazão ficam no teto nas duas versões, e só a fila e a latência crescem. O teto do JS (~2,7 img/s) é ~55% do teto do C++ (~4,9–5,1 img/s).
- O JS usa **~130–175 MiB a mais** (V8 com 4 isolados de worker, e o heap da thread principal guarda os sinais da fila).
- A vazão "média" do JS (3,47 img/s) passa do teto de ~2,7 por causa do **turbo do processador**. O i5-1135G7 mantém clock alto por ~28 s (limite de potência PL2) e depois cai para o clock sustentado (PL1). A rodada "média-js" começou logo após uma rodada leve, com o orçamento de turbo cheio: o modelo 1 levou 1,75 s por imagem e subiu para 1,9 s ao longo da rodada. Já "alta-js" e "w4-js" começaram logo após rodadas pesadas, e a sobrecarga (70 s) se estabiliza em ~2,4 s. Como o JS é limitado pela CPU, ele é mais sensível ao clock que o C++, que é limitado pela banda de memória. **O teto sustentado do JS é ~2,7 img/s.**

![Carga crescente](../resultados/fase5/carga.png)

#### 3.7.3 Sobrecarga com as rotinas de controle ligadas uma a uma
6 clientes × 30 sinais, envios a cada 0–0,1 s, 4 workers.

| Cenário | Servidor | Vazão (img/s) | Tempo total | Latência no servidor: média / p95 | Latência no cliente: média | Fila: média / máx. | 503 | Consultas GET | CPU média |
|---|---|---|---|---|---|---|---|---|---|
| A sem controle (polling fixo, FIFO) | JS | 2,55 | 70,6 s | 34,1 / 66,1 s | 34,2 s | 82,9 / 171 | 0 | 23 457 | 403% |
| | C++ | 4,55 | 39,5 s | 19,6 / 35,9 s | 19,9 s | 85,2 / 169 | 0 | 4 494 | 401% |
| B + consulta dirigida | JS | 2,53 | 71,1 s | 35,2 / 66,4 s | 35,4 s | 85,1 / 172 | 0 | 1 792 | 398% |
| | C++ | 4,84 | 37,2 s | 18,1 / 33,6 s | 18,3 s | 83,5 / 167 | 0 | 1 082 | 400% |
| C + admissão (alvo 3 s) | JS | 2,71 | 66,4 s | **3,1 / 4,3 s** | 5,1 s | 4,5 / 12 | 326 | 608 | 399% |
| | C++ | 4,92 | 36,6 s | **2,9 / 3,7 s** | 4,0 s | 10,2 / 21 | 156 | 538 | 400% |
| D + SJF (+ teto de memória) | JS | 2,84 | 63,4 s | **2,7** / 5,0 s | 4,5 s | 3,7 / 10 | 320 | 701 | 396% |
| | C++ | 4,28 | 42,0 s | **2,3** / 4,6 s | 3,6 s | 5,9 / 14 | 199 | 617 | 399% |

As rodadas de 17:06–17:20 de 13/11 coincidiram com outro processo pesado na máquina e foram descartadas e refeitas. O cenário D foi refeito mais uma vez, isolado. A vazão do C++ em D (4,28) ficou abaixo da de C (4,92), dentro da variação entre rodadas desta máquina (turbo, ver §3.7.2); na fase 6, com a mesma configuração e 3 repetições, o C++ fez 5,00 ± 0,17 img/s.

**Leitura:**
- **Consulta dirigida (A → B):** −92% de consultas no JS (23 457 → 1 792) e −76% no C++. No JS a vazão não muda: as consultas são atendidas pela thread principal, separada dos workers, e não disputam CPU com a reconstrução de forma relevante. (No Python, que disputava o GIL, esse passo deu +11% de vazão.)
- **Admissão (B → C):** a latência média no servidor cai de 35 s para **3,1 s** no JS e de 18 s para **2,9 s** no C++, perto do alvo de 3 s, sem perder vazão. O JS recusa o dobro de envios (326 × 156), porque tem metade da capacidade: o controle devolve a pressão ao cliente na proporção certa.
- **SJF (C → D):** a latência média no servidor cai mais 13–20% (JS 3,1 → 2,7 s; C++ 2,9 → 2,3 s). O p95 sobe um pouco (o modelo 1 cede a vez, limitado pelo envelhecimento).
- **O controle não aproxima as duas versões em vazão:** ele mantém a espera previsível nas duas, mas o teto continua sendo ~2,7 img/s no JS e ~5 img/s no C++.

![Rotinas de controle](../resultados/fase5/controle.png)

#### 3.7.4 Cenário oficial com a configuração final
3 × 15 sinais, intervalos de 0,5–2 s, 4 workers, SJF, alvo de 3 s, consulta dirigida (`resultados/fase5/oficial-controlado-*`).

| | JavaScript | C++ |
|---|---|---|
| Imagens / falhas | 45 / 0 | 45 / 0 |
| Tempo total | 22,30 s | 21,27 s |
| Reconstrução média | 1 467 ms | 502 ms |
| Latência no servidor: média / p95 | 1,65 / 3,36 s | 0,50 / 0,91 s |
| Fila média / moda / máx. | 0,38 / 0 / 2 | 0 / 0 / 0 |
| Rejeições 503 | 0 | 0 |
| Consultas GET | 229 | 101 |
| CPU média / memória pico | 302% / 919 MiB | 151% / 801 MiB |

Com carga leve, o controle não interfere: nenhuma rejeição. (Numa rodada perturbada por outro processo, o JS chegou a receber 10 rejeições: com reconstruções mais lentas, a espera estimada passa do alvo de 3 s. O JS tem pouca folga nesse cenário; o C++ tem muita.)

### 3.8 Fase 6: relatório comparativo final
`ferramentas/fase6_comparativo.py` roda cada cenário **3 vezes por servidor** com a configuração final (4 workers, SJF, alvo de 3 s, consulta dirigida), alternando JavaScript e C++ para diluir variações da máquina, e consolida tudo em `resultados/fase6/dados.json`. `ferramentas/relatorio_comparativo.py` gera `resultados/fase6/relatorio_comparativo.html`, com tabelas dos itens exigidos, gráficos interativos de CPU, memória e fila, a distribuição da fila, as conclusões e uma amostra das imagens com seus metadados.

| Métrica (média ± desvio, 3 repetições) | Oficial · JS | Oficial · C++ | Estresse · JS | Estresse · C++ |
|---|---|---|---|---|
| Imagens reconstruídas | 45 | 45 | 180 | 180 |
| Tempo total de execução | 22,35 ± 0,08 s | 21,29 ± 0,05 s | 72,69 ± 2,32 s | 36,02 ± 1,17 s |
| Tempo médio de reconstrução | 1 394 ± 21 ms | 529 ± 9 ms | 1 589 ± 51 ms | 793 ± 28 ms |
| Fila média / moda | 0,24 / 0 | 0 / 0 | 2,95 / 1,7 | 7,48 / 6,7 |
| Vazão | 2,02 img/s | 2,12 img/s | 2,48 ± 0,08 img/s | 5,00 ± 0,17 img/s |
| Espera no servidor (média) | 1,5 s | 0,53 s | 2,8 s | 2,3 s |
| Rejeições 503 | 0 | 0 | 365 | 162 |
| CPU média | 287% | 150% | 397% | 400% |
| Memória média | 900 MiB | 799 MiB | 961 MiB | 824 MiB |
| Falhas | 0 | 0 | 0 | 0 |

**Conclusão:** no cenário do enunciado as duas versões reconstroem as 45 imagens em praticamente o mesmo tempo (o ritmo é dos clientes), mas o JS leva 2,6× mais por imagem e usa o dobro da CPU. Sob carga, o C++ tem **2,0× a vazão** do JS e termina os 180 sinais na metade do tempo. O C++ usa ~100–140 MiB a menos. Com as rotinas de controle, a espera no servidor fica perto do alvo de 3 s nas duas versões, sem falhas. A fila do JS é menor porque o controle de admissão, calibrado em segundos, aceita menos sinais de um servidor mais lento.

---

## 4. Estrutura do projeto

```
sistemas_integrados/
├── PLANO.md                        plano de fases
├── docs/DECISOES.md                este documento
├── docs/api.yaml                   contrato OpenAPI dos dois servidores (D11)
├── Dados/                          dados originais do Moodle (CSV/zip)
│   └── bin/                        binários gerados (.f64, .csr) — 2,4 GiB, regeneráveis
├── ferramentas/
│   ├── converter_csv.py            CSV → .f64 (D2)
│   ├── gerar_csr.py                .f64 → .csr de H e Hᵀ (D3)
│   ├── bench_matvec.py             denso × CSR (§D3)
│   ├── fase3_benchmark.py          JavaScript × C++ (§3.2, §3.3)
│   ├── fase3_vazao.py              processos × threads (§3.4)
│   ├── executar.py                 cenário completo: servidor + monitor + clientes (D17)
│   ├── fase5_saturacao.py          experimentos workers / carga / controle (§3.7)
│   ├── graficos.py                 gráficos de fila, CPU e memória a partir do monitor.csv
│   ├── fase6_comparativo.py        coleta final, 3 repetições por cenário (§3.8)
│   ├── relatorio_comparativo.py    gera o relatório comparativo em HTML
│   └── rotular_imagens.py          grava legenda e metadados nos PNGs antigos (D23)
├── js/
│   ├── operacoes_basicas.js        atividade 2
│   ├── reconstrucao.js             núcleo: CSR em SharedArrayBuffer, ganho, CGNR, CGNE
│   ├── reconstruir.js              CLI de teste da fase 3
│   ├── worker.js                   thread de reconstrução (worker_threads)
│   └── servidor.js                 servidor Node.js http (porta 8001)
├── cliente/
│   └── cliente.py                  cliente: ganho, envio, coleta, relatório HTML
├── cpp/
│   ├── CMakeLists.txt
│   ├── operacoes_basicas.cpp       atividade 2
│   ├── reconstrucao.hpp/.cpp       núcleo: CSR + OpenMP, ganho, CGNR, CGNE
│   ├── reconstruir.cpp             CLI de teste da fase 3
│   ├── servidor.cpp                servidor cpp-httplib (porta 8002)
│   └── third_party/httplib.h       cpp-httplib v0.18.3
└── resultados/
    ├── fase3/                      imagens, benchmark.json/.md, vazao.md
    ├── fase5/                      workers.md, carga.md, controle.md, gráficos, cenários
    ├── fase6/                      dados.json, relatorio_comparativo.html, execuções
    └── execucoes/<cenário>/        monitor.csv, resumo.json, cliente-N/relatorio.html
```

### Como reproduzir
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd Dados && unzip H-1.csv.zip -x '__MACOSX/*' && unzip H-2.csv.zip && unzip "Dados(1).zip" -d ops && cd ..
.venv/bin/python ferramentas/converter_csv.py Dados/*.csv Dados/ops/*.csv
.venv/bin/python ferramentas/gerar_csr.py H-1 H-2
cmake -S cpp -B cpp/build && cmake --build cpp/build -j
node js/operacoes_basicas.js && ./cpp/build/operacoes_basicas
.venv/bin/python ferramentas/fase3_benchmark.py
.venv/bin/python ferramentas/fase3_vazao.py
.venv/bin/python ferramentas/executar.py --servidor js       # fase 4
.venv/bin/python ferramentas/executar.py --servidor cpp
.venv/bin/python ferramentas/fase5_saturacao.py workers carga controle   # fase 5 (~35 min)
.venv/bin/python ferramentas/fase6_comparativo.py && .venv/bin/python ferramentas/relatorio_comparativo.py   # fase 6 (~12 min)
```

---

## 5. Pendências e perguntas ao professor

1. **ε:** usar o valor absoluto de `‖r_{i+1}‖ − ‖r_i‖`? O limiar é `1e-4`? Ele aceitaria um critério relativo (D6)?
2. **c = ‖HᵀH‖₂ e λ = max|Hᵀg|·0,10:** estão definidos no enunciado, mas não aparecem no CGNR/CGNE dados. Devem ser usados (normalização, regularização)? Onde?
3. ~~**Python** vale como "linguagem não fortemente tipada" (D1)?~~ **Respondido (13/11): não.** O servidor interpretado foi refeito em JavaScript (D1).
4. "Modelo da imagem definido aleatoriamente" significa sortear entre o modelo 1 (60×60) e o 2 (30×30)?
5. CGNE é obrigatório nas duas versões ou opcional? Ele diverge nos sinais reais (D8).
6. "Ganho de sinal definido aleatoriamente": um fator aleatório sobre γ (D15) atende? Ou ele espera outra coisa (ligar/desligar o ganho, sortear parâmetros da fórmula)?
