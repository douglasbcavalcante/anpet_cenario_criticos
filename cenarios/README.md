# Pipeline de Geração de Cenários — da Taxonomia da PRF ao OpenSCENARIO

Este diretório transforma uma **célula da taxonomia de acidentes da PRF**
(ex.: "Atropelamento Pedestre, em reta, à noite, com tempo seco, envolvendo
um pedestre") em **arquivos OpenSCENARIO executáveis**, prontos para rodar
num simulador de VAC (Veículos Autônomos e Conectados).

Se você nunca leu este pipeline antes, leia este documento de cima a baixo —
ele segue exatamente a ordem em que os dados fluem, do CSV de entrada até os
arquivos `.xosc`/`.osc` finais.

## 1. De onde vêm os dados

Tudo começa em `../03_taxonomia_av.py` (fora desta pasta), que lê a base de
acidentes da PRF e produz `../reports/taxonomia_completa.csv` — uma linha por
**célula da taxonomia**, isto é, por combinação única de:

- **Nível 1 — Classe de Evento** (`nivel1_evento`): o gatilho causal do
  acidente (ex.: Colisão Frontal, Atropelamento Pedestre, Saída de Pista).
- **Nível 2 — ODD** (`nivel2_odd`): geometria da via × iluminação × clima
  (ex.: "Reta / Noturno / Seco").
- **Nível 3 — Perfil Modal** (`nivel3_modal`): quem estava envolvido além do
  ego (ex.: "Pedestre", "Pesado+Moto").

Cada célula também carrega estatísticas agregadas: `n_acidentes`,
`n_obitos`, `wilson_lower` (limite inferior de Wilson — ver artigo,
Equação 1), e os dois indicadores de criticidade:

- **FEAF** (coluna `score_av`) — Frequência Esperada de Acidentes Fatais.
- **ICL** (coluna `score_cauda_longa`) — Índice de Cauda Longa.

Este pipeline **não recalcula nada disso** — ele só lê essa tabela já
pronta e decide quais células viram cenário, e como.

## 2. Quais células virão cenário: as duas categorias

Com 10.212 células ativas na taxonomia, gerar um cenário completo para cada
uma seria inviável (ver `../reports/tabelas_artigo/geracao_cenarios.csv`: a
cobertura total geraria ~214 mil cenários). Por isso, `_selecao.py` escolhe
**50 células por categoria**, em duas categorias com propósitos distintos e
que **não se sobrepõem por construção** (0% de células em comum — ver
`../reports/tabelas_artigo/feaf_icl_overlap.csv`):

| Categoria | Critério | O que captura |
|---|---|---|
| `criticos` | Top 50 por **FEAF** | Volume alto × severidade alta — o "grosso" do risco observado na malha rodoviária. |
| `cauda_longa` | Top 50 por **ICL**, restrito a células raras (`n_acidentes ≤ 30`) | Cenários raros porém estatisticamente confiáveis, que o FEAF tende a subestimar por baixo volume absoluto. |

Por que duas categorias e não uma só? Porque FEAF e ICL priorizam por
construção matemática **aspectos diferentes** (FEAF = `n_acidentes ×
wilson_lower`; ICL = `wilson_lower / ln(1+n_acidentes)`) — ver a seção
"Comparação entre os Indicadores FEAF e ICL" do artigo para a justificativa
estatística completa (correlação de Spearman ≈ 0 entre os dois, entre
células com evidência de fatalidade).

```python
from _selecao import carregar_categoria
df = carregar_categoria(csv_path, "criticos")      # 50 linhas, coluna `rank` 1..50
df = carregar_categoria(csv_path, "cauda_longa")   # idem, ordenado por ICL
```

## 3. De uma célula a um cenário: os três níveis de abstração (Pegasus)

Cada uma das 100 células selecionadas (50 + 50) passa pelos três scripts
numerados, na ordem, seguindo o *framework* Pegasus adotado no artigo:

| Script | Nível | O que gera | Exemplo de diferença |
|---|---|---|---|
| `01_gerar_cenarios_funcionais.py` | **Funcional** | Parâmetros **simbólicos** — descreve *o quê* acontece, sem números. | `EgoInitSpeed = $EgoInitSpeed` (um nome de parâmetro, sem valor) |
| `02_gerar_cenarios_logicos.py` | **Lógico** | Valores **nominais + intervalos** `[min, max]` por parâmetro. | `EgoInitSpeed = 25.0` `<!-- range: [16.7, 33.3] m/s -->` |
| `03_gerar_cenarios_concretos.py` | **Concreto** | **5 instâncias numéricas** por cenário lógico, amostradas por Latin Hypercube (LHS). | `EgoInitSpeed = 28.417` (um valor real, sorteado dentro do intervalo lógico) |

O LHS (`lhs_sample()` em `03_gerar_cenarios_concretos.py`) divide o
intervalo `[min, max]` de cada parâmetro em 5 faixas iguais e sorteia um
valor dentro de cada faixa — isso garante que as 5 instâncias cobrem bem
todo o intervalo, em vez de ficarem todas próximas ao valor nominal (o que
aconteceria com amostragem puramente aleatória em amostras pequenas).

## 4. As três perspectivas do ego

Para **cada** célula, em **cada** nível, o pipeline gera o mesmo cenário sob
3 papéis do veículo ego (o VAC sob teste) — definidos em
`_role_templates.py`:

- **`causador`** — o ego executa a manobra de risco (ex.: o ego invade a
  faixa contrária).
- **`vitima`** — um ator externo (NPC) executa a manobra de risco *contra*
  o ego (ex.: um veículo invade a faixa do ego).
- **`espectador`** — o risco ocorre entre dois outros atores, e o ego apenas
  observa/reage defensivamente.

A tabela de decisão evento×papel (quais atores existem, quem faz o quê) fica
em `ROLE_TEMPLATES` (`_role_templates.py`). **Nem toda classe de evento tem
um template próprio**: das 14 classes de Nível 1, 8 têm um `ROLE_TEMPLATES`
dedicado (Colisão Frontal/Traseira/Transversal/Lateral, Atropelamento
Pedestre, Saída de Pista, Capotamento/Tombamento, Queda de Ocupante); as
outras 6 (Atropelamento Animal, Incêndio, Derramamento de Carga,
Engavetamento, Colisão com Objeto, Outro) usam o template de "Saída de
Pista" como *fallback* genérico de ator único — uma simplificação
documentada, não um erro: essas classes tendem a ser eventos de
único-veículo sem um antagonista natural bem definido, e ficam como
oportunidade de refinamento futuro (adicionar um `ROLE_TEMPLATES` dedicado
para cada uma).

## 5. Dois formatos, um só conteúdo

Cada arquivo é escrito em dois padrões abertos ASAM, com o mesmo conteúdo
lógico:

- **ASAM OpenSCENARIO 1.0** (XML, `.xosc`) — via `_xosc_builder.py`.
  Compatível com esmini, CARLA ScenarioRunner, IPG CarMaker, dSPACE
  AURELION.
- **ASAM OpenSCENARIO 2.0** (DSL, `.osc`) — via `_osc2_builder.py`.
  Compatível com toolchains OSC2, Foretellix Foretify, AVL SCENARIO. É este
  formato que `sync_scenarios.py` copia para o simulador ROS2/Gazebo deste
  repositório.

## 6. Nomenclatura e onde os arquivos caem

```
SC{rank:03d}_{categoria}_{evento}_{papel}_{nivel}[_concreto_{i:02d}].{xosc,osc}
```

- `rank` — posição (1..50) da célula **dentro da categoria** (não é um ID
  global; `criticos` e `cauda_longa` cada um tem seu próprio SC001..SC050).
- `categoria` — `criticos` ou `cauda_longa`.
- `evento` — o Nível 1, em *slug* (ex.: `atropelamento_pedestre`).
- `papel` — `causador`, `vitima` ou `espectador`.
- `nivel` — `funcional`, `logico` ou `concreto` (+ `_concreto_{i:02d}` para
  qual das 5 instâncias LHS).

Exemplo real (a célula #1 por FEAF — Atropelamento Pedestre, Reta/Noturno/
Seco, Pedestre, 5.042 acidentes, FEAF=1.856,87):

```
openscenario_1.0/funcional/SC001_criticos_atropelamento_pedestre_causador_funcional.xosc
openscenario_1.0/logico/SC001_criticos_atropelamento_pedestre_causador_logico.xosc
openscenario_1.0/concreto/SC001_criticos_atropelamento_pedestre_causador_concreto_01.xosc
openscenario_1.0/concreto/SC001_criticos_atropelamento_pedestre_causador_concreto_02.xosc
... (mais 3 instâncias concretas, + vitima/espectador, + o mesmo em .osc)
```

### Estrutura de diretórios

```
cenarios/
├── _selecao.py               ← categorias "criticos"/"cauda_longa" (Seção 2)
├── _role_templates.py         ← tabela evento×papel, templates de história
├── _xosc_builder.py            ← montagem do XML (OpenSCENARIO 1.0)
├── _osc2_builder.py            ← montagem do DSL (OpenSCENARIO 2.0)
├── 01_gerar_cenarios_funcionais.py
├── 02_gerar_cenarios_logicos.py
├── 03_gerar_cenarios_concretos.py  ← também gera CRITICIDADE_CENARIOS.md
├── sync_scenarios.py            ← copia .osc para o workspace do simulador
├── CRITICIDADE_CENARIOS.md      ← relatório humano: tabelas + gráfico ASCII por categoria
├── openscenario_1.0/{funcional,logico,concreto}/   (300 + 300 + 1.500 arquivos .xosc)
└── openscenario_2.0/{funcional,logico,concreto}/   (300 + 300 + 1.500 arquivos .osc)
```

Contagem por categoria (50 células × 3 papéis): 150 funcionais + 150
lógicos + 750 concretos (50×3×5) = 1.050 arquivos por formato. Duas
categorias × 2 formatos = **4.200 arquivos no total**.

## 7. Como rodar

Pré-requisito: `../reports/taxonomia_completa.csv` precisa existir (rode
`../03_taxonomia_av.py` primeiro).

```bash
cd dados_acidentes/prf/analise_acidentes_claude/cenarios
python3 01_gerar_cenarios_funcionais.py
python3 02_gerar_cenarios_logicos.py
python3 03_gerar_cenarios_concretos.py     # também escreve CRITICIDADE_CENARIOS.md

# opcional: publicar os .osc no workspace do simulador ROS2/Gazebo
python3 sync_scenarios.py --dry-run        # mostra o plano sem copiar nada
python3 sync_scenarios.py                  # copia de fato
python3 sync_scenarios.py --clean          # também remove arquivos obsoletos no destino
```

`sync_scenarios.py` publica em
`simulador/workspace/scenarios/{abstract,logical,concrete}/{categoria}/{evento}/{papel}/`,
preservando duas pastas escritas manualmente (`emergency_braking/`,
`overtaking/`) que não pertencem a este pipeline.

## 8. Onde ver os resultados já processados

- `CRITICIDADE_CENARIOS.md` — tabela completa (rank, criticidade, ODD,
  modal, acidentes, óbitos, FEAF/ICL) e um gráfico de barras em ASCII, para
  cada categoria.
- `../reports/tabelas_artigo/top{10,20,50}_{feaf,icl}.csv` e `.tex` — as
  mesmas tabelas em formato tabular, geradas por `../07_exportar_tabelas_artigo.py`,
  prontas para análise ou inclusão direta no artigo (`\input{}`).
