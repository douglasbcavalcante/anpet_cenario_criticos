# Análise de Acidentes PRF — Documentação dos Processos

> **Contexto:** Engenharia de segurança automotiva — geração e priorização de cenários de teste para veículos autônomos e conectados (AV/CAV), alinhada ao framework **SOTIF (ISO 21448:2022 — Safety of the Intended Functionality)**.
>
> **Base de dados:** Registros de acidentes da Polícia Rodoviária Federal (PRF) armazenados em PostgreSQL, período 2007–2024.

---

## Sumário

1. [Arquitetura Geral](#1-arquitetura-geral)
2. [Acesso ao Banco de Dados](#2-acesso-ao-banco-de-dados)
3. [Etapa 01 — Validação e Limpeza da Base](#3-etapa-01--validação-e-limpeza-da-base)
4. [Etapa 02 — Clustering Crítico](#4-etapa-02--clustering-crítico)
5. [Etapa 03 — Taxonomia AV/CAV 3 Níveis](#5-etapa-03--taxonomia-avcav-3-níveis)
6. [Indicadores de Criticidade — Wilson Score](#6-indicadores-de-criticidade--wilson-score)
7. [Visualização — Diagrama da Taxonomia](#7-visualização--diagrama-da-taxonomia)
8. [FEAF e ICL — Metodologia Unificada](#8-feaf-e-icl--metodologia-unificada)
9. [Estrutura de Saídas](#9-estrutura-de-saídas)
10. [Decisões de Projeto](#10-decisões-de-projeto)

---

## 1. Arquitetura Geral

O pipeline é composto por três scripts Python independentes, executados em sequência. Cada script depende dos objetos de banco criados pelo anterior, mas produz saídas autônomas (CSVs, figuras, relatórios) que podem ser reutilizadas sem re-execução.

> **Nota:** havia um quarto script, `04_modelo_severidade.py` (RandomForestClassifier
> calibrado para P(fatal)), **removido** por ter um bug de cobertura (19,7% das
> células sem previsão) e nunca influenciar de fato a seleção de cenários — ver
> Seção 6 e `reports/RELATORIO_INDICADORES_CRITICIDADE.md`.

```
acidentes (tabela bruta)
         │
         ▼
01_criar_base_limpa.py
         │
         ├─▶ anomalias_prf (TABLE)
         └─▶ acidentes_validos (VIEW) ──────────────────────┐
                                                            │
              ┌─────────────────────────────────────────────┤
              │                                             │
              ▼                                             ▼
02_clustering_critico.py                    03_taxonomia_av.py
              │                                             │
              ├─▶ cluster_profile_kmeans.csv                ├─▶ taxonomia_completa.csv
              ├─▶ cluster_profile_hdbscan.csv                   (wilson_lower, score_av,
              └─▶ figs/clusters_*.png                            score_cauda_longa)
                                                            ├─▶ cenarios_criticos_av.csv
                                                            └─▶ figs/top_cenarios_*.png,
                                                                figs/cauda_longa_*.png
```

**Dependências Python:** `pandas`, `numpy`, `scikit-learn`, `sqlalchemy`, `matplotlib`

**Banco de dados:** PostgreSQL via SQLAlchemy. URL configurável por variável de ambiente `DATABASE_URL` (padrão: `postgresql://prf_user:prf_password@localhost:5432/prf_db`).

---

## 2. Acesso ao Banco de Dados

Módulo centralizado `db.py` com singleton de engine e duas funções utilitárias:

```python
# db.py
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://...")

def get_engine():          # singleton SQLAlchemy engine com pool_pre_ping
def run_query(sql) -> pd.DataFrame:   # SELECT → DataFrame
def execute_sql(sql):                 # DDL/DML (usa begin() para commit automático)
```

O uso de `pool_pre_ping=True` garante que conexões inativas sejam revalidadas antes do uso, evitando erros de timeout em consultas longas (o SVD query do script 02 pode levar alguns minutos).

### Esquema principal

```
acidentes          — registro mestre por acidente (id, data, UF, BR, km, geo, FK para tabelas de lookup)
acidente_tipo      — N tipos de acidente por acidente_id (ordem_tipo_acidente = sequência causal)
tipos_acidente     — lookup de nomes de tipo
acidente_causa     — N causas por acidente_id
causas_acidente    — lookup de causas
acidente_tracado   — N traçados por acidente_id (DISTINCT ON: um por acidente)
tracados_via       — lookup de traçado (Reta, Curva, Declive…)
veiculos           — N veículos por acidente_id (com tipo_veiculo_id)
tipos_veiculo      — lookup (Motocicleta, Caminhão…)
pessoas            — N pessoas por acidente_id (com estado_fisico, tipo_envolvido)
condicoes_metereologicas / fases_dia / tipos_pista / brs — lookups de atributos do acidente
```

Todos os scripts carregam dados exclusivamente via `acidentes_validos` — a VIEW filtrada que exclui anomalias.

---

## 3. Etapa 01 — Validação e Limpeza da Base

**Script:** `01_criar_base_limpa.py`  
**Tempo de execução:** ~30 segundos

### 3.1 Objetivo

Identificar e catalogar registros com inconsistências lógicas antes de qualquer análise. A remoção é feita de forma **não-destrutiva**: os registros originais em `acidentes` são preservados; apenas seus IDs são coletados na tabela `anomalias_prf`.

### 3.2 Detecção de Anomalias — SQL

**Tipo 1: Inversão cronológica**

A tabela `acidente_tipo` registra a cadeia causal de eventos através do campo `ordem_tipo_acidente`. Um tombamento deve seguir uma colisão, nunca precedê-la. A query detecta acidentes onde um evento de consequência (`Tombamento`, `Capotamento`, `Incêndio`, `Derramamento de carga`) aparece em posição 1 e uma Colisão aparece em posição posterior:

```sql
SELECT DISTINCT at1.acidente_id, 'inversao_cronologica' AS tipo_anomalia
FROM   acidente_tipo at1
JOIN   tipos_acidente ta1 ON at1.tipo_id = ta1.id
JOIN   acidente_tipo at2
       ON  at1.acidente_id = at2.acidente_id
       AND at2.ordem_tipo_acidente > at1.ordem_tipo_acidente
JOIN   tipos_acidente ta2 ON at2.tipo_id = ta2.id
WHERE  at1.ordem_tipo_acidente = 1
  AND  ta1.nome IN ('Tombamento', 'Capotamento', 'Incêndio', 'Derramamento de carga')
  AND  ta2.nome LIKE 'Colisão%'
```

**5.427 acidentes** detectados.

**Tipo 2: Colisão com veículo único**

Tipos de colisão interveicular exigem ao menos 2 veículos cadastrados. A query verifica subcontagem via correlated subquery:

```sql
SELECT DISTINCT a.id AS acidente_id, 'colisao_veiculo_unico' AS tipo_anomalia
FROM   acidentes a
JOIN   acidente_tipo at ON a.id = at.acidente_id
JOIN   tipos_acidente ta ON at.tipo_id = ta.id
WHERE  ta.nome IN (
         'Colisão traseira', 'Colisão transversal', 'Colisão frontal',
         'Colisão lateral', 'Colisão lateral mesmo sentido',
         'Colisão lateral sentido oposto'
       )
  AND  (SELECT COUNT(DISTINCT v.id) FROM veiculos v WHERE v.acidente_id = a.id) <= 1
```

**6.611 acidentes** detectados.

**Tipo 3: Evento duplicado consecutivo** — mesmo tipo em posições consecutivas de `ordem_tipo_acidente`. Detectado via self-join, mas mantido na base (impacto analítico menor).

### 3.3 Construção dos Objetos de Banco

Os três DataFrames de anomalias são concatenados com `pd.concat(...).drop_duplicates(subset=["acidente_id"])` — garantindo que um acidente com múltiplos tipos de anomalia seja contado apenas uma vez.

```python
# Tabela de anomalias (não-destrutiva)
CREATE TABLE anomalias_prf (
    acidente_id   INTEGER PRIMARY KEY,
    tipo_anomalia VARCHAR(50)
)

# View canônica para todas as análises subsequentes
CREATE OR REPLACE VIEW acidentes_validos AS
SELECT a.* FROM acidentes a
WHERE  a.id NOT IN (SELECT acidente_id FROM anomalias_prf)
```

### 3.4 Resultado

| Item | Valor |
|---|---|
| Total bruto | 656.145 |
| Anomalias removidas | 12.038 (1,83%) |
| **Base válida** | **644.107** |

---

## 4. Etapa 02 — Clustering Crítico

**Script:** `02_clustering_critico.py`  
**Tempo de execução:** ~5–10 minutos

### 4.1 Espaço de Features — SVD 40D

A tabela `acidentes` já contém 40 componentes SVD (`svd_1` … `svd_40`) pré-calculados a partir de ~423 features binárias de texto (tipo de acidente, causa, condições). O uso do SVD é deliberado:

- **Espaço contínuo** — adequado para métricas euclidianas (K-Means pressupõe geometria euclidiana; features binárias esparsas violam essa premissa)
- **Redução de dimensionalidade** — 423D → 40D sem perda significativa de variância
- **Semântica implícita** — eventos que coocorrem frequentemente ficam próximos no espaço SVD

O script carrega as colunas SVD junto com atributos ODD enriquecidos via JOIN:

```sql
SELECT a.id, a.svd_1, ..., a.svd_40,
       tv.nome AS tracado, co.nome AS condicao_metereologica,
       fp.nome AS fase_dia, tp.nome AS tipo_pista,
       SUM(CASE WHEN p.estado_fisico = 'Óbito' THEN 1 ELSE 0 END) AS n_obitos,
       SUM(CASE WHEN p.estado_fisico = 'Lesões Graves' THEN 1 ELSE 0 END) AS n_graves
FROM acidentes_validos a
LEFT JOIN ... pessoas p ON p.acidente_id = a.id
WHERE a.svd_1 IS NOT NULL
GROUP BY a.id, ...
```

Antes do clustering, as 40 dimensões SVD são normalizadas com `StandardScaler` (média zero, variância unitária por dimensão) — necessário porque as componentes SVD têm escalas diferentes.

### 4.2 MiniBatchKMeans (k=20)

```python
MiniBatchKMeans(
    n_clusters=20,
    random_state=42,
    batch_size=10_000,
    n_init=10,
    max_iter=300
)
```

- `batch_size=10_000`: cada iteração processa 10k amostras aleatórias — viabiliza o algoritmo em 644k pontos sem custo O(n²)
- `n_init=10`: 10 inicializações diferentes, escolhe a de menor inércia — reduz sensibilidade à inicialização aleatória
- k=20 foi escolhido por produzir clusters pequenos o suficiente para interpretação ODD homogênea, grandes o suficiente para ter suporte estatístico

### 4.3 HDBSCAN

```python
HDBSCAN(
    min_cluster_size=300,
    min_samples=50,
    cluster_selection_epsilon=0.0,
    metric="euclidean",
    store_centers="centroid",
    n_jobs=-1
)
```

O HDBSCAN tem complexidade O(n log n) na sklearn 1.9+, mas ainda é lento para 644k pontos. O script aplica uma estratégia de dois passos:

1. **Ajuste em amostra aleatória de 50.000 pontos** — produz labels de cluster e centroides
2. **Extensão aos demais pontos** — via distância euclidiana ao centroide mais próximo (`np.argmin` sobre matriz de distâncias entre pontos não-amostrados e centroides HDBSCAN)
3. **Ruído redistribuído** — pontos classificados como ruído (label=-1) são atribuídos ao centroide mais próximo antes das métricas finais

### 4.4 Métricas de Qualidade

Calculadas sobre subconjunto de 30.000 pontos (Silhouette é O(n²)):

```python
sil = silhouette_score(X[idx], labels[idx], metric="euclidean")
db  = davies_bouldin_score(X, labels)
ch  = calinski_harabasz_score(X, labels)
```

| Algoritmo | Clusters | Silhouette | Davies-Bouldin | Calinski-Harabász |
|---|---|---|---|---|
| MiniBatchKMeans k=20 | 20 | 0,116 | 2,417 | 16.643 |
| HDBSCAN | 3 | 0,110 | 2,627 | 17.621 |

**Silhouette ~0,11**: não indica falha — acidentes rodoviários formam um contínuo no espaço SVD, sem fronteiras naturais nítidas. Valores entre 0,05 e 0,20 são típicos para dados de tráfego heterogêneos.

### 4.5 Perfilamento dos Clusters

Para cada cluster, o script calcula via `groupby().agg()`:

```python
grp = df.groupby("cluster").agg(
    n_acidentes    = ("id",                   "count"),
    n_obitos       = ("n_obitos",             "sum"),
    n_graves       = ("n_graves",             "sum"),
    top_tracado    = ("tracado",              lambda x: x.value_counts().index[0]),
    top_meteo      = ("condicao_metereologica", lambda x: x.value_counts().index[0]),
    top_fase_dia   = ("fase_dia",             lambda x: x.value_counts().index[0]),
    top_tipo_pista = ("tipo_pista",           lambda x: x.value_counts().index[0]),
)
```

O Score AV (métrica exploratória deste script de clustering, distinta do FEAF
calculado posteriormente em `03_taxonomia_av.py`) é então calculado e os
clusters ordenados por prioridade decrescente.

### 4.6 Visualizações

**Scatter PCA 2D:** Os 40D SVD são reduzidos a 2D via PCA para visualização. 50.000 pontos são amostrados aleatoriamente (rasterizados com `rasterized=True` para eficiência). Cores por cluster usando `tab20b` colormap; pontos de ruído em cinza.

**Top clusters críticos:** Dois painéis horizontais — Score AV, a métrica exploratória de clustering (ranking principal) — e taxa de óbito (%) — para os top 15 clusters.

---

## 5. Etapa 03 — Taxonomia AV/CAV 3 Níveis

**Script:** `03_taxonomia_av.py`  
**Tempo de execução:** ~3 minutos

### 5.1 Motivação da Estrutura 3 Níveis

A taxonomia anterior (`analise_acidentes/`) usava 5 níveis e gerava 183.360 categorias com 89,5% inativas — esparsa demais para priorização estatística. Esta taxonomia resolve com 3 níveis alinhados ao ODD SOTIF:

| Nível | Dimensão | Rationale |
|---|---|---|
| L1 | Classe de evento (gatilho causal) | Mapeia 1:N para funções ADAS |
| L2 | ODD: Geometria × Iluminação × Clima | Alinhado à definição de ODD da ISO 21448 Cláusula 5.3 |
| L3 | Perfil modal (VRUs envolvidos) | Determina quais sensores e algoritmos são testados |

### 5.2 Carregamento de Dados — SQL com CTEs

A query usa 5 CTEs para agregar dados normalizados de cada tabela relacionada:

```sql
WITH acc_tracado AS (
    SELECT DISTINCT ON (acidente_id) acidente_id, tracado_id
    FROM acidente_tracado ORDER BY acidente_id, tracado_id
),
acc_tipos AS (
    SELECT at2.acidente_id,
           string_agg(DISTINCT ta.nome, ' → ' ORDER BY ta.nome) AS tipos_acidente
    FROM acidente_tipo at2 JOIN tipos_acidente ta ON at2.tipo_id = ta.id
    GROUP BY at2.acidente_id
),
acc_veiculos AS (
    SELECT v.acidente_id,
           COUNT(*) AS n_veiculos,
           SUM(CASE WHEN tpv.nome IN ('Motocicleta','Motoneta','Ciclomotor') THEN 1 ELSE 0 END) AS n_motos,
           SUM(CASE WHEN tpv.nome IN ('Caminhão','Caminhão-trator','Ônibus','Semireboque') THEN 1 ELSE 0 END) AS n_pesados
    ...
```

O campo `tipos_acidente` é construído como `string_agg(DISTINCT ta.nome, ' → ')` — uma string concatenando todos os tipos do acidente em ordem alfabética, usada depois pelo classificador Python.

### 5.3 Nível 1 — Classificação Multi-Label de Eventos

A função `assign_event_class(tipos: str) -> list[str]` retorna **todas** as classes aplicáveis (multi-label), verificando substrings na string agregada `tipos_acidente`:

```python
def assign_event_class(tipos: str) -> list[str]:
    t = tipos.lower()
    classes = []
    if "colisão frontal"              in t: classes.append("Colisão Frontal")
    if "colisão traseira"             in t: classes.append("Colisão Traseira")
    if any(x in t for x in ("capotamento", "tombamento")):
        classes.append("Capotamento/Tombamento")
    if "saída de leito carroçável"    in t: classes.append("Saída de Pista")
    if "atropelamento de pedestre"    in t: classes.append("Atropelamento Pedestre")
    # ... 10 classes adicionais
    if not classes: classes.append("Outro")
    return classes
```

Isso gera **967.077 instâncias** para 644.107 acidentes — a expansão multi-label. Um acidente que resulta em colisão frontal e depois capotamento é contabilizado em ambas as classes.

### 5.4 Nível 2 — Mapeamento ODD

Três dicionários de mapeamento normalizam as categorias brutas do banco (que têm variações de preenchimento) para a vocabulário ODD canônico:

```python
_TRACADO_MAP = {
    "Reta": "Reta", "Curva": "Curva",
    "Declive": "Declive/Aclive", "Aclive": "Declive/Aclive",
    "Interseção de Vias": "Interseção",
    "Ponte": "Obra-de-Arte", "Túnel": "Obra-de-Arte", "Viaduto": "Obra-de-Arte",
}

_FASE_MAP = {
    "Pleno dia": "Diurno",
    "Amanhecer": "Amanhecer",
    "Anoitecer": "Anoitecer",
    "Plena Noite": "Noturno",
}

_METEO_MAP = {
    "Céu Claro": "Seco", "Nublado": "Seco", "Sol": "Seco",
    "Chuva": "Chuva", "Garoa/Chuvisco": "Chuva",
    "Nevoeiro/Neblina": "Neblina",
    "Vento": "Adverso", "Neve": "Adverso", "Granizo": "Adverso",
}
```

> **Nota de correção:** as chaves originais (`"Amanhecer/Crepúsculo"` e `"Neblina/Névoa"`/`"Nevoeiro"`) não
> correspondiam a nenhum valor real das colunas `fase_dia`/`condicao_meteorologica` no banco (que usam
> `"Amanhecer"`/`"Anoitecer"` separados e `"Nevoeiro/Neblina"` combinado). Isso fazia com que todo acidente de
> amanhecer/anoitecer ou nevoeiro/neblina caísse silenciosamente em `"Outro"`, deixando as categorias
> `"Crepúsculo"` e `"Neblina"` sempre vazias. Corrigido para usar os literais reais do banco; amanhecer e
> anoitecer permanecem como categorias distintas (não fundidas em "Crepúsculo"), pois representam condições
> de iluminação/tráfego diferentes.

O ODD resultante é uma string composta: `"Reta / Noturno / Chuva"` — chave de agrupamento para a taxonomia.

### 5.5 Nível 3 — Perfil Modal

A função `assign_modal(row)` determina o perfil pela presença de tipos especiais de veículo/usuário:

```python
def assign_modal(row) -> str:
    parts = []
    if row["n_pesados"]    > 0: parts.append("Pesado")
    if row["n_motos"]      > 0: parts.append("Moto")
    if row["n_bicicletas"] > 0: parts.append("Ciclista")
    if row["n_pedestres"]  > 0: parts.append("Pedestre")
    n_veic = row["n_veiculos"]
    if n_veic >= 3: parts.insert(0, "Multi-veículo")
    elif n_veic == 2 and not parts: parts.append("2 VLs")
    elif n_veic <= 1 and not parts: parts.append("1 VL")
    return "+".join(parts) if parts else "1 VL"
```

Combinações como `"Pesado+Moto"` ou `"Pesado+Pedestre"` emergem naturalmente.

### 5.6 Construção e Agregação da Taxonomia

```python
# Expansão multi-label: um dict por (acidente, classe de evento)
rows = []
for _, acc in df.iterrows():
    for evt_class in assign_event_class(acc["tipos_acidente"]):
        rows.append({
            "acidente_id":   acc["id"],
            "nivel1_evento": evt_class,
            "nivel2_odd":    assign_odd(acc),    # "Geo / Luz / Meteo"
            "nivel3_modal":  assign_modal(acc),
            "n_obitos":      acc["n_obitos"],
            "n_graves":      acc["n_graves"],
            "adas_functions": ", ".join(_ADAS_MAP.get(evt_class, [])),
        })

tax = pd.DataFrame(rows)  # 908.323 linhas
tax["fatal_flag"] = (tax["n_obitos"] > 0).astype(int)   # acidente teve >=1 óbito?

# Agregação: acidente_id → nunique (evita dupla-contagem no multi-label)
agg = tax.groupby(["nivel1_evento", "nivel2_odd", "nivel3_modal", "adas_functions"]).agg(
    n_acidentes        = ("acidente_id",  "nunique"),
    n_acidentes_fatais = ("fatal_flag",   "sum"),
    n_obitos           = ("n_obitos",     "sum"),
    n_graves           = ("n_graves",     "sum"),
).reset_index()
```

O uso de `"nunique"` para `n_acidentes` é crítico: evita contar o mesmo acidente múltiplas vezes na mesma célula da taxonomia quando o acidente tem tipos duplicados. `n_acidentes_fatais` conta acidentes (não pessoas) com >=1 óbito — a base para o Wilson score (Seção 6), diferente de `n_obitos` (soma de pessoas mortas, usada apenas em `taxa_obito_pct` para exibição).

### 5.7 FEAF e Ordenação (Wilson-based, ver Seção 6)

```python
agg["taxa_obito_pct"] = agg["n_obitos"] / agg["n_acidentes"] * 100
agg["wilson_lower"] = wilson_lower_bound(agg["n_acidentes_fatais"], agg["n_acidentes"])
agg["score_av"] = (agg["n_acidentes"] * agg["wilson_lower"]).round(2)
agg["score_cauda_longa"] = (
    agg["wilson_lower"] / np.log1p(agg["n_acidentes"] + 1)
).round(4)
agg = agg.sort_values("score_av", ascending=False)
```

### 5.8 Mapeamento ADAS

```python
_ADAS_MAP = {
    "Colisão Frontal":        ["AEB-FCW", "LKA"],
    "Atropelamento Pedestre": ["AEB-VRU-Pedestrian", "V2X-GLOSA"],
    "Capotamento/Tombamento": ["RSC", "ESC"],
    "Saída de Pista":         ["LKA", "RDW"],
    "Engavetamento":          ["AEB-Rear", "CACC"],
    "Colisão Transversal":    ["AEB-Intersection", "V2X-GLOSA"],
    ...
}
```

O mapeamento é **multi-label**: cada classe de evento recebe uma lista de funções ADAS. A taxonomia anterior usava if-elif exclusivo (1 função por acidente), que perdia funções co-ativas.

### 5.9 Resultado

- **10.212 células ativas** (100% de ativação)
- Top cenário por taxa fatal (bruta): Colisão Frontal / Reta / Noturno / Seco / Pesado+Moto — **63,0% de fatalidade** (n=1.097, volume suficiente para a taxa bruta ser confiável aqui)
- Top cenário por FEAF (Frequência Esperada de Acidentes Fatais): Atropelamento Pedestre / Reta / Noturno / Seco / Pedestre — n=5.042, Wilson=36,8%, score_av=1.856,9
- Top cenário por ICL (Índice de Cauda Longa, n≤30): Incêndio / Curva / Noturno / Seco / Pesado+Moto — n=8, Wilson=67,6%

---

## 6. Indicadores de Criticidade — Wilson Score

**Script:** `03_taxonomia_av.py` (função `wilson_lower_bound` + `aggregate_taxonomy`)  
**Relatório completo:** `reports/RELATORIO_INDICADORES_CRITICIDADE.md`

### 6.1 Histórico — o que havia antes

Havia um quarto script, `04_modelo_severidade.py`, que treinava um
`RandomForestClassifier` calibrado (isotônico) para estimar P(fatal | ODD,
modal, evento) por acidente, agregava as previsões por célula da taxonomia
(`p_fatal_media`), e produzia `score_severidade_taxonomia.csv`. Ele foi
**removido** por três motivos, todos documentados com evidência empírica em
`RELATORIO_INDICADORES_CRITICIDADE.md`:

1. **Bug de cobertura:** a função que recalculava o evento nível-1 por
   acidente (`first_event()`) pegava apenas o *primeiro* rótulo que batesse,
   enquanto a taxonomia real (script 03) é multi-label. Resultado: 1.898 de
   9.632 células (19,7%) ficavam sem nenhuma previsão do modelo, incluindo
   células com até 102 acidentes.
2. **Sem uso real:** os scripts de geração de cenários (`cenarios/`) já
   ordenavam por `score_av` — o P(fatal) do RF só decorava um rótulo de
   criticidade *depois* de a seleção já ter sido feita.
3. **Comparação estatística desfavorável:** o Wilson score converge fortemente
   com Bayes empírico (11/15 de sobreposição no top-15 de cauda longa), mas o
   RF diverge de ambos (0–1/15) — ele responde a uma pergunta diferente
   (risco aprendido de células parecidas via features), incluindo casos em que
   atribuía alto risco (64,3%) a uma célula cujo único acidente observado
   *não* foi fatal.

### 6.2 O problema que motivou a substituição

A taxa bruta (`n_acidentes_fatais / n_acidentes`) é instável em amostra
pequena: 1.744 das 9.632 células (18,1%) têm apenas 1 acidente — uma célula
com 1 acidente fatal em 1 registrado leria "100% fatal" sem nenhuma
confiabilidade estatística. (Antes da correção da definição de taxa — ver
Seção 5.9 — usar a soma de óbitos/pessoas em vez de acidentes-com-óbito
chegava a gerar taxas de até 700%.)

### 6.3 Limite inferior de Wilson

```python
def wilson_lower_bound(x, n, z=1.96):
    """Limite inferior de Wilson (1927), 95% de confiança, para a proporção x/n."""
    n = np.asarray(n, dtype=float)
    x = np.asarray(x, dtype=float)
    p = np.divide(x, n, out=np.zeros_like(x), where=n > 0)
    denom = 1 + z**2 / n
    center = p + z**2 / (2 * n)
    margin = z * np.sqrt((p * (1 - p) + z**2 / (4 * n)) / n)
    lower = (center - margin) / denom
    return np.where(n > 0, np.clip(lower, 0.0, 1.0), 0.0)
```

Referência: Wilson, E. B. (1927). *Probable Inference, the Law of Succession,
and Statistical Inference*. Journal of the American Statistical Association,
22(158), 209–212.

Comportamento validado empiricamente (tabela de encolhimento por faixa de
`n_acidentes`, ver `RELATORIO_INDICADORES_CRITICIDADE.md` Seção 4): o Wilson
diverge fortemente da taxa bruta quando `n` é pequeno (2,6% vs. 12,7% em
células com n=1) e converge quando `n` cresce (6,5% vs. 7,4% em n>1000) —
comportamento de *shrinkage* estatístico correto.

### 6.4 Dois indicadores derivados

```python
agg["wilson_lower"] = wilson_lower_bound(agg["n_acidentes_fatais"], agg["n_acidentes"])

# Frequency-Severity: contagem esperada conservadora de acidentes fatais
# (análogo ao Expected Crash Frequency / Empirical Bayes do AASHTO HSM)
agg["score_av"] = (agg["n_acidentes"] * agg["wilson_lower"]).round(2)

# Cauda longa: severidade estatisticamente confiável, penalizada por volume
agg["score_cauda_longa"] = (
    agg["wilson_lower"] / np.log1p(agg["n_acidentes"] + 1)
).round(4)
```

**FEAF — Frequência Esperada de Acidentes Fatais** (nome anterior "Score AV") substitui o `n_obitos×5 + n_graves×2 ×
log1p(n_acidentes)` original (pesos sem citação, alegadamente "alinhados ao
MAIS" — alegação que não se sustenta, pois MAIS é uma escala de severidade de
lesões *individuais*, não um esquema de ponderação de contagens agregadas).
O novo formato é análogo ao método de *Expected Crash Frequency* / *Empirical
Bayes* do AASHTO Highway Safety Manual, e ao padrão exposição×severidade
discutido em Feng et al. (2021, criticidade = exposição × desafio de manobra,
inspirado na ISO 26262) e Gulino et al. (2024, risco = frequência × injury
risk calibrado).

**ICL — Índice de Cauda Longa** é um indicador novo, sem equivalente na versão
anterior do pipeline — criado especificamente para atender ao objetivo de
identificar cenários raros-porém-letais que o FEAF (dominado por volume)
naturalmente teria dificuldade em destacar.

### 6.5 Por que não usar Importance Sampling?

Avaliou-se também a técnica de *Accelerated Evaluation using Importance
Sampling* (canônica em Zhao et al. 2017, revisada em Feng et al. 2021, Zhang
et al. 2022, Chen et al. 2025) como candidata a indicador de cauda longa (ICL). Ela
foi descartada: IS acelera a *estimativa de probabilidade em simulação*
(requer uma distribuição contínua de parâmetros de cenário e um simulador
consultável repetidamente), não a mineração de um dataset histórico de
contagens discretas já completo. Chen et al. (2025) confirmam essa limitação:
IS "tem dificuldade em ajustar espaços de parâmetros de alta dimensão
espaço-temporalmente correlacionados" e depende de uma "boa distribuição
proposta" — infraestrutura que este projeto não possui (nem precisa, dado que
já tem a enumeração completa dos casos históricos).

---

## 7. Visualização — Diagrama da Taxonomia

**Script:** `05_taxonomia_viz.py`  
**Saídas:** `figs/taxonomia_3niveis.png` e `figs/taxonomia_3niveis.tex`

### 7.1 PNG — Matplotlib (dark theme)

O diagrama usa coordenadas absolutas em data units (não frações de eixo), permitindo layout preciso com verificação aritmética explícita antes de cada elemento:

- **Canvas:** `figsize=(20,16)`, `add_axes([0,0,1,1])`, `xlim=(0,20)`, `ylim=(0,16)` — espaço de coordenadas 20×16 unidades
- **Coluna L1:** Barras horizontais com largura sqrt-normalizada (`bw ∝ √(n/max_n)`) — evita que categorias raras sejam invisíveis; labels e contagens dentro da barra
- **Coluna L2:** 3 grupos ODD empilhados (Geometria, Iluminação, Clima), cada grupo com header colorido + itens; total verificado para caber em `SPAN=10,65`
- **Coluna L3:** Blocos uniformes coloridos por gradiente azul→laranja→roxo
- **Setas:** `ax.annotate("", arrowstyle="-|>", lw=2.5)` com `mutation_scale=20` para ponta visível; gap L1→L2 ≈ 1,14 unidades, L2→L3 ≈ 1,85 unidades
- **Highlights:** `mpatches.Rectangle` com `fill=False, edgecolor="#FFD700", linestyle="--"` em Colisão Frontal (L1), Curva/Noturno/Chuva (L2), +Pesado (L3)
- **Helper `_fancy_box`:** `FancyBboxPatch` com `boxstyle="round,pad=..."` para cantos arredondados

### 7.2 TikZ/LaTeX

Template completo gerado como string literal com `\documentclass[tikz,border=8pt]{standalone}`. Inclui:

- Estilos de nó customizados: `l1node`, `l2node`, `l2item`, `l3node`, `highlight`
- Cores `accentred`, `accentblue`, `accentgreen` para os cabeçalhos de nível
- Aristas com `->` e labels `above,midway,font=\footnotesize`
- Compatível com `pdflatex` e `lualatex`

```latex
\documentclass[tikz,border=8pt]{standalone}
\usepackage{tikz}
\usetikzlibrary{shapes.rounded, arrows.meta, positioning, fit}
\begin{document}
\begin{tikzpicture}[...]
  % Nível 1
  \node[l1node, fill=accentred] (l1_cf) {Colisão Frontal};
  ...
  % Nível 2
  \node[l2node, ...] (geo_hdr) {Geometria};
  ...
  % Setas
  \draw[->] (l1_cf.east) -- (geo_hdr.west) node[midway,above]{...};
\end{tikzpicture}
\end{document}
```

---

## 8. FEAF e ICL — Metodologia Unificada

> **Atualizado:** a fórmula abaixo foi usada no script 02 (perfilamento de
> clusters) e, até esta revisão, também no script 03. O script 03 agora usa o
> FEAF baseado em Wilson score (Seção 6) — `n_acidentes × wilson_lower` —
> por não ter base citável a ponderação 5:2 nem o log1p original. O script 02
> mantém a fórmula original abaixo, pois pontua *clusters* SVD (unidade de
> análise diferente da taxonomia, fora do escopo desta revisão).

```
score_av (script 02, clusters) = (n_obitos × 5 + n_graves × 2) × log(1 + n_acidentes)
```

| Componente | Fonte | Justificativa |
|---|---|---|
| `n_obitos` | `pessoas.estado_fisico = 'Óbito'` | Contagem precisa por acidente (não `classificacao_acidente`, que é campo derivado e sujeito a erro) |
| `n_graves` | `pessoas.estado_fisico = 'Lesões Graves'` | Proxy de risco de mortalidade diferida |
| Peso 5 vs. 2 | — | **Sem base citável** — a alegação de alinhamento ao MAIS (Maximum Abbreviated Injury Scale) não se sustenta, pois MAIS é uma escala de severidade de lesões individuais, não um esquema de ponderação de contagens agregadas. Ver `RELATORIO_INDICADORES_CRITICIDADE.md` Seção 1. |
| `log1p(volume)` | — | Compressão logarítmica: um cluster 10× maior score apenas ~1,5× mais, não 10× — evita dominância de volume sobre severidade |

Para a fórmula atual da taxonomia (script 03), ver Seção 6.

---

## 9. Estrutura de Saídas

```
analise_acidentes_claude/
├── db.py
├── 01_criar_base_limpa.py
├── 02_clustering_critico.py
├── 03_taxonomia_av.py                      # inclui indicadores de criticidade (Wilson)
├── 05_taxonomia_viz.py
├── 06_taxonomia_viz_simple.py
│
├── figs/
│   ├── clusters_minibatchkmeans_k=20.png   # Scatter PCA 2D — KMeans
│   ├── clusters_hdbscan.png                # Scatter PCA 2D — HDBSCAN
│   ├── top_clusters_minibatchkmeans_k=20.png
│   ├── top_clusters_hdbscan.png
│   ├── top_cenarios_taxonomia.png          # Top 25 por FEAF (Frequência Esperada de Acidentes Fatais)
│   ├── cauda_longa_taxonomia.png           # Top 20 ICL (Índice de Cauda Longa)
│   ├── distribuicao_evento.png             # Distribuição L1
│   ├── taxonomia_3niveis.png               # Diagrama visual
│   └── taxonomia_3niveis.tex               # Fonte TikZ/LaTeX
│
└── reports/
    ├── RELATORIO_BASE_LIMPA.md
    ├── RELATORIO_CLUSTERING.md
    ├── RELATORIO_TAXONOMIA_AV.md
    ├── RELATORIO_INDICADORES_CRITICIDADE.md  # comparação Wilson/bruto/Bayes/RF
    ├── SUMARIO_RESULTADOS.md
    ├── cluster_profile_kmeans.csv          # Perfil dos 20 clusters
    ├── cluster_profile_hdbscan.csv         # Perfil dos 3 clusters
    ├── cenarios_criticos_av.csv            # Top 50 cenários (FEAF)
    └── taxonomia_completa.csv              # 10.212 células — wilson_lower, score_av (FEAF), score_cauda_longa (ICL)
```

---

## 10. Decisões de Projeto

### Por que não usar as features binárias 423D para clustering?

O espaço binário 423D viola a premissa de geometria euclidiana do K-Means: a distância euclidiana entre vetores esparsos tende a ser uniforme, criando clusters sem interpretação semântica. O SVD 40D resolve esse problema ao capturar coocorrências em espaço denso contínuo.

### Por que mapeamento multi-label para L1?

Um acidente que termina em colisão frontal E capotamento deve ser contabilizado em ambas as classes, pois testadores precisam simular ambos os eventos para cobrir todos os sistemas ADAS relevantes (AEB-FCW para a colisão, RSC para o capotamento). O mapeamento exclusivo anterior perdia essa informação.

### Por que "Colisão com Objeto" e não "Colisão Objeto Fixo"?

O check original (`"colisão com objeto fixo" in t`) nunca batia com nenhum
valor real de `tipos_acidente` — o banco tem `"Colisão com objeto"`,
`"Colisão com objeto em movimento"` e `"Colisão com objeto estático"`, nenhum
contendo a substring "objeto fixo". Resultado: 94.505 acidentes (14,7% da
base) caíam silenciosamente em "Outro" em vez desta classe. Corrigido para
`"colisão com objeto" in t` (substring real, cobre as 3 variantes) e
renomeado — "Fixo" não descreve corretamente objetos em movimento. Mesmo
padrão de bug do `_FASE_MAP`/`_METEO_MAP` (Seção 5.4): checagem de substring
que nunca existiu nos dados reais.

### Por que "Colisão com Ciclista" foi removida do Nível 1?

Inicialmente essa classe foi mantida na taxonomia como "0 acidentes, mas
relevante para ADAS" (AEB-VRU-Cyclist), sob a hipótese de que fosse uma
limitação de dados a documentar, não um bug a corrigir. Investigação nos
**CSVs brutos da PRF** (`dados_acidentes/prf/dados/acidentes*_todas_causas_tipos.csv`,
2017-2026) mostrou algo mais específico: a palavra "ciclista" **nunca ocorre em
nenhum dos 10 arquivos anuais** (confirmado por busca direta), mas "Bicicleta"
ocorre normalmente, milhares de vezes por ano — como **tipo de veículo**
(`tipos_veiculo`), não como tipo de vítima (diferente de pedestre/animal, que
têm `tipo_acidente` próprio: "Atropelamento de Pedestre"/"...de Animal"). A
PRF classifica acidentes com ciclista pelo **mecanismo real da colisão**,
tratando a bicicleta como só mais um veículo — exatamente como já faz com
motocicleta (que também não tem classe L1 própria).

Cruzamento confirmou a extensão: dos 17.258 acidentes com bicicleta na base,
apenas 265 (1,5%) caem em "Colisão com objeto em movimento" (o suspeito
inicial de esconder ciclistas mal classificados); os outros 94%+ já estão
corretamente distribuídos em Queda de Ocupante (6.468), Colisão Transversal
(6.457), Tombamento (4.066), Colisão Traseira/Frontal/Lateral (~6.700
combinadas). Criar uma classe L1 a partir do sinal parcial (só os 265 casos)
geraria uma categoria **enganosamente incompleta** — pareceria "cobrir
ciclista" enquanto escondia 94% dos casos reais nas classes corretas.

Decisão final: **removida** do Nível 1 (14 classes, não 15) — simétrica ao
tratamento de motocicleta. Cenários de ciclista devem ser buscados pelo
**perfil modal** (Nível 3, `n_bicicletas`/"+Ciclista"), que já cobre os 17.258
acidentes reais através de qualquer classe de evento de Nível 1, não só 265.

### Por que remover o Random Forest e usar Wilson score?

O RF calibrado (isotônico) tinha valor estatístico real (suavização de amostra
pequena), mas um bug de cobertura (19,7% das células sem previsão, por
inconsistência multi-label/single-label na atribuição de evento) e nunca
influenciava de fato a seleção de cenários — a ordenação já era feita pelo
FEAF antes de o P(fatal) existir. O Wilson score resolve o mesmo problema
de amostra pequena (comportamento de shrinkage validado empiricamente) com
100% de cobertura garantida, zero hiperparâmetro de treino, e uma citação de
uma linha (Wilson, 1927) em vez de uma justificativa metodológica inteira de
pipeline de ML. Ver `RELATORIO_INDICADORES_CRITICIDADE.md` para a comparação
completa (inclusive a convergência de 11/15 entre Wilson e Bayes empírico,
contra 0–1/15 do RF com qualquer um dos dois).

### Por que 100% de ativação na taxonomia é bom?

Categorias vazias em uma taxonomia de simulação significam cenários que nunca ocorreram na base histórica — se incluídos, geram cenários "sintéticos" sem evidência empírica de risco, diluindo o orçamento de testes em combinações teóricas improváveis. A taxonomia 3-níveis foi calibrada para que todas as 10.212 células tenham pelo menos 1 acidente registrado.

### Por que `pessoas.estado_fisico` e não `classificacao_acidente`?

`classificacao_acidente` é um campo derivado (`Com Vítimas Fatais / Com Vítimas / Sem Vítimas`) calculado na época do BO e sujeito a erros de classificação posterior (óbito hospitalar pós-BO não refletido). `pessoas.estado_fisico` é contado diretamente por pessoa, capturando múltiplos óbitos por acidente e sendo mais granular e auditável.
