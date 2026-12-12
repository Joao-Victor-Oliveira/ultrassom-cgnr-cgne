"""Fase 6: gera o relatório comparativo JavaScript × C++ a partir de resultados/fase6/dados.json.

Uso: python relatorio_comparativo.py
Saída:
    resultados/fase6/relatorio_comparativo.html   página completa, para abrir no navegador
    resultados/fase6/publicar/relatorio.html      mesmo conteúdo sem o esqueleto <html>, para publicar
Os gráficos usam Chart.js (cdnjs), então a página precisa de internet para desenhá-los.
"""
import base64
import html
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FASE6 = RAIZ / "resultados" / "fase6"
CHARTJS = "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"
NOMES = {"js": "JavaScript", "cpp": "C++"}
PASSO_S = 0.2  # grade comum dos gráficos de tempo


def num(v: float, casas: int = 0) -> str:
    s = f"{v:,.{casas}f}"
    return s.replace(",", " ").replace(".", ",")


def pm(m: dict, casas: int = 0, unidade: str = "") -> str:
    u = f" {unidade}" if unidade else ""
    if m["desvio"] == 0:
        return f"{num(m['media'], casas)}{u}"
    return f"{num(m['media'], casas)}{u} <span class=\"dp\">± {num(m['desvio'], casas)}</span>"


def reamostrar(serie: dict) -> dict:
    """Leva a série do monitor para uma grade comum de PASSO_S, para alinhar JavaScript e C++ no tooltip."""
    t, saida = serie["t"], {"cpu": [], "mem": [], "fila": []}
    n = int(max(t) / PASSO_S) + 1
    j = 0
    for k in range(n):
        alvo = k * PASSO_S
        while j + 1 < len(t) and t[j + 1] <= alvo:
            j += 1
        for c in saida:
            saida[c].append(serie[c][j])
    return saida


def imagem_b64(caminho: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(caminho.read_bytes()).decode()


def main() -> None:
    d = json.loads((FASE6 / "dados.json").read_text())
    C = d["cenarios"]
    of, es = C["oficial"]["servidores"], C["estresse"]["servidores"]
    m = lambda cen, srv, k: C[cen]["servidores"][srv]["metricas"][k]

    # dados dos gráficos
    graficos = {}
    for cen, bloco in C.items():
        g = {}
        for srv, v in bloco["servidores"].items():
            g[srv] = reamostrar(v["serie_r1"])
            hist = {int(k): c for k, c in v["histograma_fila"].items()}
            total = sum(hist.values()) or 1
            g[srv]["hist"] = {str(k): round(100 * c / total, 1) for k, c in hist.items()}
        n = max(len(g[s]["cpu"]) for s in g)
        for s in g:  # completa a série mais curta com nulos (servidor já terminou)
            for c in ("cpu", "mem", "fila"):
                g[s][c] += [None] * (n - len(g[s][c]))
        g["t"] = [round(k * PASSO_S, 1) for k in range(n)]
        graficos[cen] = g

    # tabela dos itens exigidos pelo enunciado
    linhas_req = [
        ("Nº total de imagens reconstruídas", "imagens_reconstruidas", 0, ""),
        ("Tempo total de execução", "tempo_total_execucao_s", 2, "s"),
        ("Tempo médio de reconstrução", "tempo_medio_reconstrucao_ms", 0, "ms"),
        ("Nº médio de imagens na fila", "fila_media", 2, ""),
        ("Nº moda de imagens na fila", "fila_moda", 1, ""),
        ("Consumo médio de CPU", "cpu_medio_pct", 0, "%"),
        ("Memória média (RSS)", "memoria_media_mib", 0, "MiB"),
    ]
    tabela_req = "".join(
        f"<tr><th scope=\"row\">{rot}</th>"
        + "".join(f"<td>{pm(m(cen, srv, k), casas, u)}</td>" for cen in ("oficial", "estresse") for srv in ("js", "cpp"))
        + "</tr>" for rot, k, casas, u in linhas_req)
    tabela_req += ("<tr><th scope=\"row\">Gráficos de CPU e de memória durante a execução</th>"
                   "<td colspan=\"4\"><a href=\"#graficos\">Seção 3, abaixo</a></td></tr>")

    linhas_extra = [
        ("Vazão", "vazao_img_s", 2, "img/s"),
        ("Latência no servidor, média", "latencia_servidor_media_ms", 0, "ms"),
        ("Latência no servidor, p95", "latencia_servidor_p95_ms", 0, "ms"),
        ("Latência no cliente, média", "latencia_media_ms", 0, "ms"),
        ("Fila máxima", "fila_maxima", 0, ""),
        ("Rejeições 503 (controle de admissão)", "rejeicoes_503", 0, ""),
        ("Consultas de estado (GET)", "consultas_estado", 0, ""),
        ("Pico de CPU", "cpu_pico_pct", 0, "%"),
        ("Pico de memória (RSS)", "memoria_pico_mib", 0, "MiB"),
        ("Falhas", "falhas", 0, ""),
    ]
    tabela_extra = "".join(
        f"<tr><th scope=\"row\">{rot}</th>"
        + "".join(f"<td>{pm(m(cen, srv, k), casas, u)}</td>" for cen in ("oficial", "estresse") for srv in ("js", "cpp"))
        + "</tr>" for rot, k, casas, u in linhas_extra)
    tabela_modelo = "".join(
        f"<tr><th scope=\"row\">Modelo {mod} ({'60×60' if mod == '1' else '30×30'})</th>"
        + "".join(f"<td>{num(C[cen]['servidores'][srv]['por_modelo_ms'][mod])} ms</td>"
                  for cen in ("oficial", "estresse") for srv in ("js", "cpp")) + "</tr>"
        for mod in ("1", "2"))

    # galeria: 3 primeiras imagens de cada cliente do cenário oficial, servidor C++, repetição 1
    cards = []
    por_cliente = {}
    for img in of["cpp"]["amostra_imagens"]:
        por_cliente.setdefault(img["cliente"], []).append(img)
    for cliente in sorted(por_cliente):
        for img in por_cliente[cliente][:3]:
            meta = [("Cliente", img["cliente"]), ("Sinal", img["sinal"]), ("Algoritmo", img["algoritmo"].upper()),
                    ("Modelo", f"{img['modelo']} ({'60×60' if img['modelo'] == 1 else '30×30'})"),
                    ("Fator de ganho", num(img["fator_ganho"], 3)),
                    ("Início", img["inicio"][11:23]), ("Término", img["fim"][11:23]),
                    ("Iterações", img["iteracoes"]), ("Reconstrução", f"{num(img['duracao_ms'])} ms")]
            dl = "".join(f"<dt>{html.escape(k)}</dt><dd>{html.escape(str(v))}</dd>" for k, v in meta)
            cards.append(f"<figure class=\"img\"><img src=\"{imagem_b64(FASE6 / img['arquivo'])}\" "
                         f"alt=\"Imagem reconstruída do sinal {html.escape(img['sinal'])}\" width=\"180\" height=\"180\">"
                         f"<figcaption><dl>{dl}</dl></figcaption></figure>")
    data_execucao = of["cpp"]["amostra_imagens"][0]["inicio"][:10]

    # números citados no texto
    vz = lambda srv: m("estresse", srv, "vazao_img_s")["media"]
    tt = lambda srv: m("estresse", srv, "tempo_total_execucao_s")["media"]
    mem_of = lambda srv: m("oficial", srv, "memoria_media_mib")["media"]
    razao_vazao = vz("cpp") / vz("js")
    rec = lambda cen, srv: m(cen, srv, "tempo_medio_reconstrucao_ms")["media"]
    razao_rec = rec("oficial", "js") / rec("oficial", "cpp")
    cpu_of = lambda srv: m("oficial", srv, "cpu_medio_pct")["media"]
    espera = lambda srv: m("estresse", srv, "latencia_servidor_media_ms")["media"] / 1000
    ganho_tempo = 100 * (1 - tt("cpp") / tt("js"))
    dif_mem = mem_of("js") - mem_of("cpp")

    pagina = f"""<title>Reconstrução JavaScript × C++</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans+Condensed:wght@500;600&family=IBM+Plex+Sans:ital,wght@0,400;0,600;1,400&display=swap">
<style>
/* Layout: relatório de laboratório em coluna única; tabelas e gráficos com largura total, texto a ~65 caracteres */
:root {{
  --bg: #f6f7f9; --superficie: #ffffff; --tinta: #14171c; --tinta-2: #4a5160; --tinta-3: #6b7280;
  --linha: #dde1e8; --grade: #e8ebf0; --destaque: #1c5cab; --js: #2a78d6; --cpp: #eb6834;
  --fonte-titulo: "IBM Plex Sans Condensed", "Arial Narrow", system-ui, sans-serif;
  --fonte-texto: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --fonte-dados: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #121417; --superficie: #1a1d22; --tinta: #eceef2; --tinta-2: #b4bac6; --tinta-3: #8b93a1;
  --linha: #2e333b; --grade: #262a31; --destaque: #6da7ec; --js: #3987e5; --cpp: #d95926; color-scheme: dark; }} }}
:root[data-theme="dark"] {{
  --bg: #121417; --superficie: #1a1d22; --tinta: #eceef2; --tinta-2: #b4bac6; --tinta-3: #8b93a1;
  --linha: #2e333b; --grade: #262a31; --destaque: #6da7ec; --js: #3987e5; --cpp: #d95926; color-scheme: dark; }}
body {{ background: var(--bg); color: var(--tinta); font: 15px/1.6 var(--fonte-texto); }}
.pagina {{ max-width: 1040px; margin: 0 auto; padding-block: 40px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 48px; }}
h1, h2, h3 {{ font-family: var(--fonte-titulo); font-weight: 600; text-wrap: balance; margin: 0; line-height: 1.2; }}
h1 {{ font-size: clamp(1.9rem, 4vw, 2.6rem); }}
h2 {{ font-size: 1.45rem; }}
h3 {{ font-size: 1.05rem; color: var(--tinta-2); }}
p {{ margin: 0; max-width: 68ch; }}
a {{ color: var(--destaque); }}
a:focus-visible, button:focus-visible {{ outline: 2px solid var(--destaque); outline-offset: 2px; }}
section {{ display: grid; gap: 16px; min-width: 0; }}
.rotulo {{ font: 500 0.75rem/1 var(--fonte-dados); letter-spacing: 0.08em; text-transform: uppercase; color: var(--tinta-3); }}
header {{ display: grid; gap: 12px; }}
.contexto {{ color: var(--tinta-2); }}
.cifras {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }}
.cifra {{ background: var(--superficie); border: 1px solid var(--linha); border-radius: 6px; padding: 16px; display: grid; gap: 6px; align-content: start; }}
.cifra b {{ font: 500 1.6rem/1.1 var(--fonte-dados); font-variant-numeric: tabular-nums; }}
.cifra span {{ color: var(--tinta-2); font-size: 0.9rem; }}
.rolagem {{ overflow-x: auto; background: var(--superficie); border: 1px solid var(--linha); border-radius: 6px; }}
table {{ border-collapse: collapse; width: 100%; min-width: 680px; font-size: 0.9rem; }}
th, td {{ padding: 9px 14px; text-align: right; border-bottom: 1px solid var(--grade); vertical-align: top; }}
thead th {{ font-weight: 600; color: var(--tinta-2); background: var(--bg); }}
thead tr:first-child th {{ text-align: center; font-family: var(--fonte-titulo); color: var(--tinta); }}
tbody th {{ text-align: left; font-weight: 400; }}
td {{ font-family: var(--fonte-dados); font-variant-numeric: tabular-nums; white-space: nowrap; }}
td[colspan] {{ text-align: center; font-family: var(--fonte-texto); }}
tbody tr:last-child > * {{ border-bottom: 0; }}
.dp {{ color: var(--tinta-3); font-size: 0.85em; }}
.sep {{ border-left: 1px solid var(--linha); }}
.chave {{ display: inline-flex; align-items: center; gap: 6px; }}
.chave::before {{ content: ""; width: 14px; height: 3px; border-radius: 2px; background: var(--cor); }}
.controles {{ display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: center; justify-content: space-between; }}
.segmentos {{ display: inline-flex; border: 1px solid var(--linha); border-radius: 6px; overflow: hidden; background: var(--superficie); }}
.segmentos button {{ font: 500 0.9rem var(--fonte-texto); color: var(--tinta-2); background: none; border: 0; padding: 8px 14px; cursor: pointer; }}
.segmentos button + button {{ border-left: 1px solid var(--linha); }}
.segmentos button[aria-pressed="true"] {{ background: var(--tinta); color: var(--bg); }}
.legenda {{ display: flex; gap: 18px; color: var(--tinta-2); font-size: 0.9rem; }}
.graficos {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr)); gap: 16px; }}
.grafico {{ background: var(--superficie); border: 1px solid var(--linha); border-radius: 6px; padding: 14px 14px 8px; display: grid; gap: 8px; min-width: 0; }}
.grafico .area {{ position: relative; height: 230px; }}
.grafico p {{ font-size: 0.85rem; color: var(--tinta-2); }}
.galeria {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap: 12px; }}
.img {{ margin: 0; background: var(--superficie); border: 1px solid var(--linha); border-radius: 6px; padding: 12px; display: flex; gap: 12px; align-items: flex-start; min-width: 0; }}
.img img {{ width: 96px; height: 96px; object-fit: cover; object-position: top; image-rendering: pixelated; background: #000; border-radius: 3px; flex: none; }}
.img dl {{ margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 1px 10px; font-size: 0.78rem; }}
.img dt {{ color: var(--tinta-3); }}
.img dd {{ margin: 0; font-family: var(--fonte-dados); overflow-wrap: anywhere; }}
.conclusoes {{ display: grid; gap: 12px; padding: 0; margin: 0; list-style: none; max-width: 76ch; }}
.conclusoes li {{ display: grid; gap: 2px; }}
.conclusoes b {{ font-family: var(--fonte-titulo); font-size: 1.05rem; }}
.metodo {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 12px 32px; }}
.metodo dl {{ margin: 0; display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; font-size: 0.9rem; align-content: start; }}
.metodo dt {{ color: var(--tinta-3); }}
.metodo dd {{ margin: 0; }}
footer {{ color: var(--tinta-3); font-size: 0.85rem; border-top: 1px solid var(--linha); padding-top: 16px; }}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; }} }}
</style>

<main class="pagina">
<header>
  <span class="rotulo">ICSM31 · Desenvolvimento Integrado de Sistemas · UTFPR · APS</span>
  <h1>Reconstrução de imagens de ultrassom: servidor JavaScript × servidor C++</h1>
  <p class="contexto">Relatório comparativo entre as duas versões do servidor de reconstrução (CGNR/CGNE sobre a matriz de modelo H esparsa).
  Cada cenário foi executado {d['repeticoes']} vezes por servidor, com a mesma sequência de sinais nas duas versões; os valores são média ± desvio-padrão.
  Execução em {data_execucao}.</p>
</header>

<section aria-labelledby="s-resumo">
  <h2 id="s-resumo">1. Resumo</h2>
  <div class="cifras">
    <div class="cifra"><span class="rotulo">Cenário oficial</span><b>{num(m('oficial','js','imagens_reconstruidas')['media'])} / {num(m('oficial','cpp','imagens_reconstruidas')['media'])}</b>
      <span>imagens em {num(m('oficial','js','tempo_total_execucao_s')['media'],1)} s (JavaScript) e {num(m('oficial','cpp','tempo_total_execucao_s')['media'],1)} s (C++); o ritmo é ditado pelos clientes, mas cada imagem leva {num(razao_rec,1)}× mais no JavaScript</span></div>
    <div class="cifra"><span class="rotulo">Estresse · vazão</span><b>{num(razao_vazao,1)}×</b>
      <span>C++ reconstrói {num(vz('cpp'),2)} img/s contra {num(vz('js'),2)} do JavaScript; {num(ganho_tempo,1)}% menos tempo total</span></div>
    <div class="cifra"><span class="rotulo">Memória</span><b>−{num(dif_mem)} MiB</b>
      <span>C++ usa {num(mem_of('cpp'))} MiB contra {num(mem_of('js'))} do JavaScript, quase tudo é H e Hᵀ em CSR (779 MiB)</span></div>
    <div class="cifra"><span class="rotulo">Estresse · espera no servidor</span><b>{num(espera('js'),1)} / {num(espera('cpp'),1)} s</b>
      <span>JavaScript / C++, com 180 sinais e alvo de 3 s; sem as rotinas de controle eram ~35 s e ~18 s</span></div>
  </div>
</section>

<section aria-labelledby="s-req">
  <h2 id="s-req">2. Itens exigidos pelo enunciado</h2>
  <p>{html.escape(C['oficial']['descricao'])}. Estresse: {html.escape(C['estresse']['descricao'])}.</p>
  <div class="rolagem"><table>
    <thead>
      <tr><th></th><th colspan="2" class="sep">Cenário oficial (3 × 15)</th><th colspan="2" class="sep">Estresse (6 × 30)</th></tr>
      <tr><th style="text-align:left">Métrica</th><th class="sep"><span class="chave" style="--cor:var(--js)">JavaScript</span></th><th><span class="chave" style="--cor:var(--cpp)">C++</span></th>
          <th class="sep"><span class="chave" style="--cor:var(--js)">JavaScript</span></th><th><span class="chave" style="--cor:var(--cpp)">C++</span></th></tr>
    </thead>
    <tbody>{tabela_req}</tbody>
  </table></div>
  <p>A fila média e a moda vêm de amostras a cada 100 ms durante o período ativo (do primeiro sinal recebido até a última reconstrução), por isso são ponderadas pelo tempo.
  No cenário oficial a fila nunca se forma: cada sinal encontra um worker livre.</p>
</section>

<section aria-labelledby="graficos">
  <h2 id="graficos">3. CPU, memória e fila durante a execução</h2>
  <div class="controles">
    <div class="segmentos" role="group" aria-label="Cenário">
      <button type="button" id="b-oficial" data-cenario="oficial" aria-pressed="false">Oficial (3 × 15)</button>
      <button type="button" id="b-estresse" data-cenario="estresse" aria-pressed="true">Estresse (6 × 30)</button>
    </div>
    <div class="legenda"><span class="chave" style="--cor:var(--js)">JavaScript</span><span class="chave" style="--cor:var(--cpp)">C++</span></div>
  </div>
  <div class="graficos">
    <figure class="grafico" style="margin:0"><h3>Consumo de CPU</h3><div class="area"><canvas id="g-cpu" aria-label="Consumo de CPU ao longo do tempo"></canvas></div>
      <p>Percentual do processo servidor; 100% = 1 núcleo. A máquina tem 4 núcleos físicos / 8 threads.</p></figure>
    <figure class="grafico" style="margin:0"><h3>Consumo de memória (RSS)</h3><div class="area"><canvas id="g-mem" aria-label="Consumo de memória ao longo do tempo"></canvas></div>
      <p>H e Hᵀ dos dois modelos em CSR ocupam 779 MiB e são carregadas uma vez; o resto é o runtime de cada linguagem.</p></figure>
    <figure class="grafico" style="margin:0"><h3>Imagens na fila de reconstrução</h3><div class="area"><canvas id="g-fila" aria-label="Tamanho da fila ao longo do tempo"></canvas></div>
      <p>Sinais aceitos esperando um dos 4 workers. O controle de admissão (alvo de 3 s) segura a fila perto de 7 no C++ e de 3 no JavaScript, que é mais lento e por isso aceita menos sinais.</p></figure>
    <figure class="grafico" style="margin:0"><h3>Distribuição da fila</h3><div class="area"><canvas id="g-hist" aria-label="Distribuição do tamanho da fila"></canvas></div>
      <p>Percentual do tempo ativo com cada tamanho de fila, somando as {d['repeticoes']} repetições. A barra mais alta é a moda.</p></figure>
  </div>
  <p>Séries da primeira repetição de cada servidor, reamostradas a cada {num(PASSO_S,1)} s a partir do primeiro sinal recebido.</p>
</section>

<section aria-labelledby="s-extra">
  <h2 id="s-extra">4. Métricas complementares</h2>
  <div class="rolagem"><table>
    <thead>
      <tr><th></th><th colspan="2" class="sep">Cenário oficial (3 × 15)</th><th colspan="2" class="sep">Estresse (6 × 30)</th></tr>
      <tr><th style="text-align:left">Métrica</th><th class="sep">JavaScript</th><th>C++</th><th class="sep">JavaScript</th><th>C++</th></tr>
    </thead>
    <tbody>{tabela_extra}</tbody>
  </table></div>
  <h3>Tempo médio de reconstrução por modelo</h3>
  <div class="rolagem"><table>
    <thead><tr><th style="text-align:left">Modelo</th><th class="sep">Oficial · JavaScript</th><th>Oficial · C++</th><th class="sep">Estresse · JavaScript</th><th>Estresse · C++</th></tr></thead>
    <tbody>{tabela_modelo}</tbody>
  </table></div>
  <p>No estresse cada reconstrução leva mais que no cenário oficial porque os 4 workers trabalham ao mesmo tempo: no C++ (~1,5×) eles disputam a banda de memória; no JavaScript (~1,15×) o processador baixa o clock com os 4 núcleos ocupados. O tempo por imagem cresce, mas o total de imagens por segundo é o maior possível em cada versão.</p>
</section>

<section aria-labelledby="s-conc">
  <h2 id="s-conc">5. Conclusões</h2>
  <ul class="conclusoes">
    <li><b>No cenário do enunciado as duas versões entregam as 45 imagens quase no mesmo tempo.</b>
      <span>Com envios a cada 0,5–2 s, quem dita o ritmo são os clientes, e as duas versões dão conta. Mas o JavaScript leva {num(razao_rec,1)}× mais por imagem e usa {num(cpu_of('js'))}% de CPU contra {num(cpu_of('cpp'))}% do C++ para fazer o mesmo trabalho.</span></li>
    <li><b>Sob carga o C++ reconstrói {num(razao_vazao,1)}× mais imagens por segundo.</b>
      <span>{num(vz('cpp'),2)} × {num(vz('js'),2)} img/s, e {num(ganho_tempo,0)}% menos tempo total para os 180 sinais. O trabalho pesado é o produto da matriz esparsa pelo vetor. No C++ ele é compilado antes, com otimização e vetorização (<code>-O3 -march=native</code>); no JavaScript é o mesmo laço sobre <code>Float64Array</code>, compilado em tempo de execução pelo V8, que não vetoriza e verifica limites a cada acesso. Com 1 thread, o C++ é ~2,1× mais rápido.</span></li>
    <li><b>Os gargalos são diferentes.</b>
      <span>O C++ é limitado pela banda de memória (cada reconstrução lê ~6 GB de H) e satura com 2–4 workers; 8 pioram. O JavaScript é limitado pela CPU: dobra de 1 para 2 workers e para nos 4 núcleos físicos, em ~2,7 img/s.</span></li>
    <li><b>O C++ economiza memória.</b>
      <span>~{num(dif_mem)} MiB a menos de RSS. O JavaScript carrega o V8 e um isolado por worker; as matrizes ficam numa única cópia nos dois (<code>SharedArrayBuffer</code> no JS).</span></li>
    <li><b>As rotinas de controle mantêm o serviço previsível sob saturação.</b>
      <span>Admissão por latência-alvo, menor tarefa primeiro e consulta dirigida: espera média no servidor de {num(espera('js'),1)} s (JavaScript) e {num(espera('cpp'),1)} s (C++), zero falhas e nenhuma perda de vazão. O controle não aproxima as versões em capacidade, mas devolve ao cliente a pressão que o servidor mais lento não consegue absorver.</span></li>
  </ul>
</section>

<section aria-labelledby="s-imgs">
  <h2 id="s-imgs">6. Amostra das imagens reconstruídas</h2>
  <p>Três primeiras imagens de cada cliente no cenário oficial (servidor C++, repetição 1), com os dados que cada imagem precisa carregar. Os relatórios completos de cada cliente ficam em <code>resultados/fase6/&lt;cenário&gt;/&lt;servidor&gt;-rN/cliente-N/relatorio.html</code>.</p>
  <div class="galeria">{''.join(cards)}</div>
</section>

<section aria-labelledby="s-metodo">
  <h2 id="s-metodo">7. Método</h2>
  <div class="metodo">
    <dl>
      <dt>Máquina</dt><dd>Intel Core i5-1135G7 (4 núcleos / 8 threads), 7,6 GiB RAM, Ubuntu 22.04</dd>
      <dt>JavaScript</dt><dd>Node.js 20.20 (V8), módulos nativos <code>http</code> e <code>worker_threads</code>; CSR em <code>Float64Array</code>/<code>SharedArrayBuffer</code>, sem bibliotecas externas</dd>
      <dt>C++</dt><dd>C++17, g++ 11.4 -O3, OpenBLAS (CBLAS), OpenMP, cpp-httplib 0.18</dd>
      <dt>Modelos</dt><dd>H-1: 50 816 × 3 600 (15% não-nulos) · H-2: 27 904 × 900 (25%), em CSR</dd>
    </dl>
    <dl>
      <dt>Servidor</dt><dd>4 workers, fila com menor tarefa primeiro, admissão por latência-alvo de 3 s</dd>
      <dt>Parada</dt><dd>|‖r<sub>i+1</sub>‖ − ‖r<sub>i</sub>‖| &lt; 10⁻⁴ ou 10 iterações</dd>
      <dt>Clientes</dt><dd>processos simultâneos; modelo, sinal, fator de ganho, algoritmo e intervalo sorteados com semente fixa (42)</dd>
      <dt>Medição</dt><dd>CPU e RSS do processo servidor (psutil) e fila (<code>/status</code>) a cada 100 ms</dd>
    </dl>
  </div>
</section>

<footer>Gerado por <code>ferramentas/relatorio_comparativo.py</code> a partir de <code>resultados/fase6/dados.json</code>. Decisões e experimentos detalhados em <code>docs/DECISOES.md</code>.</footer>
</main>

<script src="{CHARTJS}"></script>
<script>
const DADOS = {json.dumps(graficos, separators=(",", ":"))};
const NOMES = {{js: "JavaScript", cpp: "C++"}};
let cenario = "estresse";
const graficos = {{}};

function token(nome) {{ return getComputedStyle(document.documentElement).getPropertyValue(nome).trim(); }}
function fmt(v, casas) {{ return v == null ? "–" : v.toLocaleString("pt-BR", {{minimumFractionDigits: casas, maximumFractionDigits: casas}}); }}

function base(eixoY, unidade, casas) {{
  const tinta2 = token("--tinta-2"), grade = token("--grade");
  return {{
    animation: false, responsive: true, maintainAspectRatio: false,
    interaction: {{mode: "index", intersect: false}},
    plugins: {{
      legend: {{display: false}},
      tooltip: {{
        backgroundColor: token("--superficie"), titleColor: token("--tinta"), bodyColor: token("--tinta"),
        borderColor: token("--linha"), borderWidth: 1, padding: 10, boxPadding: 4, usePointStyle: true,
        titleFont: {{family: "IBM Plex Mono"}}, bodyFont: {{family: "IBM Plex Sans"}},
        callbacks: {{ label: c => `${{c.dataset.label}}: ${{fmt(c.parsed.y, casas)}} ${{unidade}}` }}
      }}
    }},
    scales: {{
      x: {{ticks: {{color: tinta2, maxTicksLimit: 8, font: {{family: "IBM Plex Mono", size: 11}}}}, grid: {{color: grade}}, border: {{color: grade}}}},
      y: {{beginAtZero: true, title: {{display: true, text: eixoY, color: tinta2}},
           ticks: {{color: tinta2, font: {{family: "IBM Plex Mono", size: 11}}}}, grid: {{color: grade}}, border: {{display: false}}}}
    }}
  }};
}}

function linha(id, campo, eixoY, unidade, casas) {{
  const d = DADOS[cenario];
  const opcoes = base(eixoY, unidade, casas);
  opcoes.scales.x.title = {{display: true, text: "segundos desde o primeiro sinal", color: token("--tinta-2")}};
  // marca só os múltiplos de 5 s
  Object.assign(opcoes.scales.x.ticks, {{autoSkip: false, maxRotation: 0,
    callback: (v, i) => (Math.abs(d.t[i] % 5) < 1e-6 ? String(d.t[i]) : null)}});
  opcoes.plugins.tooltip.callbacks.title = itens => `t = ${{fmt(Number(itens[0].label), 1)}} s`;
  return new Chart(document.getElementById(id), {{
    type: "line",
    data: {{labels: d.t, datasets: ["js", "cpp"].map(s => ({{
      label: NOMES[s], data: d[s][campo], borderColor: token(s === "js" ? "--js" : "--cpp"),
      backgroundColor: token(s === "js" ? "--js" : "--cpp"), borderWidth: 2, pointRadius: 0,
      pointHoverRadius: 4, pointHoverBorderWidth: 2, pointHoverBorderColor: token("--superficie"), spanGaps: false
    }}))}},
    options: opcoes
  }});
}}

function histograma() {{
  const d = DADOS[cenario];
  const max = Math.max(0, ...["js", "cpp"].flatMap(s => Object.keys(d[s].hist).map(Number)));
  const rotulos = Array.from({{length: max + 1}}, (_, k) => String(k));
  const opcoes = base("% do tempo ativo", "% do tempo", 1);
  opcoes.scales.x.title = {{display: true, text: "imagens na fila", color: token("--tinta-2")}};
  opcoes.plugins.tooltip.callbacks.title = itens => `Fila = ${{itens[0].label}}`;
  return new Chart(document.getElementById("g-hist"), {{
    type: "bar",
    data: {{labels: rotulos, datasets: ["js", "cpp"].map(s => ({{
      label: NOMES[s], data: rotulos.map(k => d[s].hist[k] ?? 0),
      backgroundColor: token(s === "js" ? "--js" : "--cpp"), borderRadius: {{topLeft: 4, topRight: 4}},
      borderSkipped: "bottom", borderColor: token("--superficie"), borderWidth: {{left: 1, right: 1}},
      categoryPercentage: 0.8, barPercentage: 0.9
    }}))}},
    options: opcoes
  }});
}}

function desenhar() {{
  if (!window.Chart) return;
  Object.values(graficos).forEach(g => g.destroy());
  graficos.cpu = linha("g-cpu", "cpu", "% de CPU", "%", 0);
  graficos.mem = linha("g-mem", "mem", "MiB", "MiB", 0);
  graficos.fila = linha("g-fila", "fila", "imagens na fila", "imagens", 0);
  graficos.hist = histograma();
}}

document.querySelectorAll("[data-cenario]").forEach(b => b.addEventListener("click", () => {{
  cenario = b.dataset.cenario;
  document.querySelectorAll("[data-cenario]").forEach(o => o.setAttribute("aria-pressed", String(o === b)));
  desenhar();
}}));
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", desenhar);
new MutationObserver(desenhar).observe(document.documentElement, {{attributes: true, attributeFilter: ["data-theme"]}});
desenhar();
</script>
"""
    (FASE6 / "publicar").mkdir(exist_ok=True)
    (FASE6 / "publicar" / "relatorio.html").write_text(pagina)
    completo = ("<!doctype html>\n<html lang=\"pt-BR\">\n<head>\n<meta charset=\"utf-8\">\n"
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">\n"
                "<style>body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style>\n"
                + pagina.replace("<main", "</head>\n<body>\n<main", 1) + "</body>\n</html>\n")
    (FASE6 / "relatorio_comparativo.html").write_text(completo)
    print(f"relatório: {FASE6 / 'relatorio_comparativo.html'} ({len(completo) / 1024:.0f} KiB)")


if __name__ == "__main__":
    main()
