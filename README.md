# Reconstrução de imagens por CGNR/CGNE: servidor JavaScript × C++

Projeto APS de **ICSM31 – Desenvolvimento Integrado de Sistemas** (UTFPR).

Sistema cliente-servidor que reconstrói imagens a partir de sinais de ultrassom (`g = H·f`) com os algoritmos
CGNR e CGNE. O servidor existe em duas versões com o **mesmo contrato REST** (`docs/api.yaml`):

| Versão | Linguagem | Bibliotecas | Porta |
|---|---|---|---|
| Interpretada, não fortemente tipada | JavaScript (Node.js 20) | nenhuma: `http` e `worker_threads` nativos, CSR em `Float64Array` | 8001 |
| Compilada, fortemente tipada | C++17 | OpenBLAS (CBLAS), OpenMP, cpp-httplib | 8002 |

O cliente (Python) aplica o ganho de sinal, envia os sinais em intervalos aleatórios (mesma sequência para as
duas versões, via semente fixa), baixa as imagens e gera um relatório HTML. Cada PNG traz, na própria imagem e
nos campos de texto do arquivo, o cliente, o sinal, o algoritmo, o início e o término da reconstrução e o número
de iterações.

## Documentos

| Arquivo | Conteúdo |
|---|---|
| `PLANO.md` | plano por fases |
| `docs/DECISOES.md` | **todas as decisões (D1–D23), medições e justificativas** |
| `docs/api.yaml` | contrato OpenAPI 3.0 dos dois servidores |
| `resultados/fase6/relatorio_comparativo.html` | relatório comparativo final (JavaScript × C++) |
| `resultados/**/cliente-N/relatorio.html` | relatório de cada cliente, com todas as imagens |

## Resultado em uma linha

No cenário do enunciado (3 clientes × 15 sinais) as duas versões entregam as 45 imagens quase no mesmo tempo
(22,4 s no JS, 21,3 s no C++), mas cada imagem leva 2,6× mais no JavaScript, que usa o dobro da CPU. Sob carga o C++
tem 2,0× a vazão (5,00 × 2,48 img/s) e usa ~100 MiB a menos. O C++ é limitado pela banda de memória; o JavaScript,
pela CPU. O controle de saturação (admissão por latência-alvo, SJF e consulta dirigida) mantém a espera no servidor
em 2,3–2,8 s nas duas versões. Detalhes em `docs/DECISOES.md` §3.

## Requisitos

- Linux, Node.js 20+, Python 3.10+ (cliente e ferramentas), g++ com C++17 e OpenMP, CMake, OpenBLAS com `cblas.h` (`libopenblas-dev`)
- ~8 GiB de RAM (o servidor ocupa ~800 MiB; a conversão do `H-1.csv` chega a ~4,5 GB de pico)

## Preparação

Os dados não estão no repositório (3,3 GB). Baixe do Moodle para `Dados/`: `H-1.csv.zip`, `H-2.csv.zip`,
os sinais (`G-1.csv`, `G-2.csv`, `A-60x60-1.csv`, `g-30x30-1.csv`, `g-30x30-2.csv`, `A-30x30-1.csv`) e
`Dados(1).zip` (operações básicas).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd Dados && unzip H-1.csv.zip -x '__MACOSX/*' && unzip H-2.csv.zip && unzip "Dados(1).zip" -d ops && cd ..
.venv/bin/python ferramentas/converter_csv.py Dados/*.csv Dados/ops/*.csv   # CSV → binário (Dados/bin/)
.venv/bin/python ferramentas/gerar_csr.py H-1 H-2                           # H e Hᵀ em CSR

cmake -S cpp -B cpp/build && cmake --build cpp/build -j
```

## Execução

```bash
# Atividade 2: operações básicas (M·N, a·M, M·a)
node js/operacoes_basicas.js
./cpp/build/operacoes_basicas

# Cenário oficial: sobe o servidor, 3 clientes × 15 sinais, monitor de CPU/memória/fila
.venv/bin/python ferramentas/executar.py --servidor js
.venv/bin/python ferramentas/executar.py --servidor cpp

# Saturação e controle (atividade 4, ~35 min) e relatório comparativo final (~12 min)
.venv/bin/python ferramentas/fase5_saturacao.py workers carga controle
.venv/bin/python ferramentas/fase6_comparativo.py
.venv/bin/python ferramentas/relatorio_comparativo.py
```

Para rodar as partes separadamente:

```bash
node js/servidor.js --porta 8001                          # ou: ./cpp/build/servidor --porta 8002
.venv/bin/python cliente/cliente.py --servidor http://localhost:8001 --id 1 --saida saida/cliente-1
```

Opções dos servidores (workers, política de fila, latência-alvo, teto de memória etc.): `node js/servidor.js --help`
e o comentário no topo de `cpp/servidor.cpp` no C++.

## Estrutura

```
cliente/cliente.py        ganho de sinal, envio, coleta, PNG com metadados, relatório HTML
js/                       servidor Node.js (http + worker_threads) e núcleo de reconstrução (CGNR, CGNE)
cpp/                      servidor cpp-httplib e núcleo de reconstrução (CSR + OpenMP)
ferramentas/              conversão de dados, benchmarks, orquestração, experimentos e relatórios
docs/                     decisões e contrato da API
resultados/               medições, imagens e relatórios de cada fase
```
