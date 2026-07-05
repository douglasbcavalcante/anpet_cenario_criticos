# Dados e código publicáveis — Geração Automática de Cenários Críticos para VAC

Esta pasta reúne, de forma autocontida, os scripts, dados intermediários,
tabelas e cenários que fundamentam os resultados do artigo *"Geração
Automática de Cenários Críticos para Teste de Veículos Autônomos e
Conectados: uma análise a partir da base de acidentes da PRF"*.

É um subconjunto curado de `dados_acidentes/prf/analise_acidentes_claude/`
(pasta de trabalho interna), reorganizado para reprodutibilidade: mesma
estrutura relativa de pastas dos scripts originais (`reports/`, `figs/`,
`cenarios/`), porém sem arquivos de trabalho intermediário, saídas obsoletas
ou de depuração que não têm relação com o texto atual do artigo.

## Estrutura

```
dados_publicaveis/
├── 01_criar_base_limpa.py          # Limpeza/filtragem da base bruta da PRF (644 mil registros válidos)
├── 02_clustering_critico.py        # Clustering (HDBSCAN / MiniBatchKMeans) para validação exploratória
├── 03_taxonomia_av.py              # Construção da taxonomia de 3 níveis e das 10.212 células ativas
├── 04_distribuicao_feaf_icl.py     # Cálculo de FEAF/ICL (Wilson) e gráficos de distribuição/cauda longa
├── 07_exportar_tabelas_artigo.py   # Exporta as tabelas .csv/.tex usadas no artigo (reports/tabelas_artigo/)
├── 08_analise_criticidade_por_nivel.py  # Agregação de criticidade por nível da taxonomia (Tabela 5)
├── db.py                           # Acesso centralizado ao banco Postgres com os dados da PRF
├── ANALISE_PROCESSOS.md            # Notas de processo da análise
│
├── reports/                        # Saídas de dados dos scripts acima
│   ├── taxonomia_completa.csv      # Dataset central: 1 linha por célula ativa (n_acidentes, FEAF, ICL, ...)
│   ├── cenarios_criticos_av.csv    # Células selecionadas para geração de cenários
│   ├── cluster_profile_*.csv       # Perfis dos clusters (HDBSCAN / KMeans)
│   ├── RELATORIO_*.md / SUMARIO_RESULTADOS.md  # Relatórios narrativos de cada etapa
│   └── tabelas_artigo/             # Tabelas .csv/.tex citadas diretamente no artigo (níveis 1/2/3 de
│                                    # criticidade, top-10/20/50 FEAF/ICL, correlação e overlap FEAF×ICL,
│                                    # geração de cenários, e resultado da checagem de qualidade OpenSCENARIO)
│
├── figs/                           # Figuras citadas no artigo ou que sustentam suas afirmações
│                                    # (distribuição de FEAF/ICL/n_acidentes, comparação FEAF×ICL, clusters)
│
└── cenarios/                       # Pipeline de geração de cenários OpenSCENARIO
    ├── 01_gerar_cenarios_funcionais.py   # Nível funcional (Pegasus)
    ├── 02_gerar_cenarios_logicos.py      # Nível lógico
    ├── 03_gerar_cenarios_concretos.py    # Nível concreto (amostragem por Latin Hypercube Sampling)
    ├── 09_checar_qualidade_openscenario.py  # Validação XSD/dinâmica via scenario_quality_checker (ika-rwth-aachen)
    ├── _selecao.py                       # Seleção das 100 células (top-50 "críticos" por FEAF + top-50 "cauda longa" por ICL)
    ├── _xosc_builder.py / _osc2_builder.py / _role_templates.py  # Construção dos arquivos OpenSCENARIO 1.0/2.0
    ├── sync_scenarios.py                 # Sincronização entre as duas representações (1.0 e 2.0)
    ├── CRITICIDADE_CENARIOS.md           # Notas sobre o critério de criticidade aplicado à seleção
    ├── openscenario_1.0/                 # 2.100 arquivos .xosc (XML) — funcional/lógico/concreto × críticos/cauda longa
    └── openscenario_2.0/                 # 2.100 arquivos .osc (DSL) — mesma estrutura, formato ASAM 2.0
```

## O que foi excluído, e por quê

- **`05_taxonomia_viz.py` e `06_taxonomia_viz_simple.py`** (e suas saídas
  `taxonomia_3niveis*.png/.tex`): geravam apenas diagramas TikZ da taxonomia
  que não são referenciados na versão atual do artigo.
- **`figs/cauda_longa_taxonomia.png`, `top_cenarios_taxonomia.png`,
  `distribuicao_evento.png`**: figuras de versões anteriores do artigo, não
  mais citadas no texto atual.
- **`cenarios/results/`**: pasta de saída vazia no ambiente de trabalho.
- **`__pycache__/`**: bytecode Python, sem valor para reprodutibilidade.

## Como reproduzir

Os scripts numerados na raiz e em `cenarios/` foram escritos para rodar a
partir de suas respectivas pastas, usando caminhos relativos (`reports/`,
`figs/`, `openscenario_1.0/`, etc.), na ordem indicada pela numeração. Os
scripts `01_criar_base_limpa.py`, `02_clustering_critico.py` e
`03_taxonomia_av.py` dependem de acesso a um banco Postgres com a base bruta
da PRF, via `db.py` (variável de ambiente `DATABASE_URL`; o valor
hard-coded em `db.py` é apenas um *placeholder* de desenvolvimento local —
`postgresql://prf_user:prf_password@localhost:5432/prf_db` — e não uma
credencial real). Os demais scripts (a partir de `04_`) consomem apenas
`reports/taxonomia_completa.csv`, já incluído nesta pasta, e podem ser
executados sem acesso ao banco.

A validação de qualidade dos cenários (`09_checar_qualidade_openscenario.py`)
depende da ferramenta externa
[scenario_quality_checker](https://github.com/ika-rwth-aachen/scenario_quality_checker)
(ika-rwth-aachen), usada como biblioteca Python, não instalada nesta pasta.

## Principais resultados

- 644 mil registros válidos da base de acidentes da PRF, estruturados em
  10.212 células ativas de uma taxonomia de 3 níveis (Classe de Evento, ODD,
  Perfil Modal).
- Dois indicadores de criticidade por célula, fundamentados no limite
  inferior de Wilson: FEAF (Frequência Esperada de Acidentes Fatais) e ICL
  (Índice de Cauda Longa) — sem sobreposição entre seus respectivos top-50.
- 100 células selecionadas (50 por FEAF + 50 por ICL) geraram 2.100 cenários
  OpenSCENARIO (funcional/lógico/concreto × 1.0/2.0), com 100% de
  conformidade ao esquema ASAM nas checagens estruturais e dinâmicas
  avaliáveis.
