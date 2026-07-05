"""
3-level AV-focused accident taxonomy aligned with SOTIF (ISO 21448) ODD.

Level 1 — Event class (20 categories)
Level 2 — ODD (Operational Design Domain): road geometry × lighting × weather
Level 3 — Modal profile (ego + interacting agents)

Priority scoring per cell (Wilson-score based, replaces the old ad-hoc
n_obitos×5 + n_graves×2 weighting — see reports/RELATORIO_INDICADORES_CRITICIDADE.md
for the comparison that motivated this):
    wilson_lower  = Wilson (1927) 95% lower bound of P(acidente fatal) per célula
    score_av      = n_acidentes × wilson_lower           (FEAF — Frequência
                    Esperada de Acidentes Fatais; nome anterior "Score AV";
                    análogo ao método de Expected Crash Frequency / Empirical
                    Bayes do AASHTO Highway Safety Manual)
    score_cauda_longa = wilson_lower / log1p(n_acidentes)  (ICL — Índice
                    de Cauda Longa; prioriza severidade estatisticamente
                    confiável em cenários raros)

Exports:
  - cenarios_criticos_av.csv   — top scenarios for simulation prioritization
  - reports/RELATORIO_TAXONOMIA_AV.md
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

sys.path.insert(0, str(Path(__file__).parent))
from db import run_query

FIGS_DIR    = Path(__file__).parent / "figs"
REPORTS_DIR = Path(__file__).parent / "reports"
FIGS_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)

# ── Data loading ─────────────────────────────────────────────────────────────

_DATA_SQL = """
WITH acc_tracado AS (
    SELECT DISTINCT ON (acidente_id) acidente_id, tracado_id
    FROM acidente_tracado ORDER BY acidente_id, tracado_id
),
acc_tipos AS (
    SELECT at2.acidente_id,
           string_agg(DISTINCT ta.nome, ' → ' ORDER BY ta.nome) AS tipos_acidente
    FROM   acidente_tipo at2
    JOIN   tipos_acidente ta ON at2.tipo_id = ta.id
    GROUP BY at2.acidente_id
),
acc_causas AS (
    SELECT ac.acidente_id,
           string_agg(DISTINCT ca.nome, ' | ' ORDER BY ca.nome) AS causas
    FROM   acidente_causa ac
    JOIN   causas_acidente ca ON ac.causa_id = ca.id
    GROUP BY ac.acidente_id
),
acc_veiculos AS (
    SELECT v.acidente_id,
           COUNT(*)                                                                          AS n_veiculos,
           SUM(CASE WHEN tpv.nome IN ('Motocicleta','Motoneta','Ciclomotor') THEN 1 ELSE 0 END) AS n_motos,
           SUM(CASE WHEN tpv.nome = 'Bicicleta'                              THEN 1 ELSE 0 END) AS n_bicicletas,
           SUM(CASE WHEN tpv.nome IN ('Caminhão','Caminhão-trator',
                                      'Caminhonete','Ônibus','Semireboque')  THEN 1 ELSE 0 END) AS n_pesados
    FROM   veiculos v
    LEFT JOIN tipos_veiculo tpv ON v.tipo_veiculo_id = tpv.id
    GROUP BY v.acidente_id
),
acc_pessoas AS (
    SELECT p.acidente_id,
           COUNT(*)                                                                       AS n_pessoas,
           SUM(CASE WHEN p.estado_fisico = 'Óbito'         THEN 1 ELSE 0 END)           AS n_obitos,
           SUM(CASE WHEN p.estado_fisico = 'Lesões Graves'  THEN 1 ELSE 0 END)           AS n_graves,
           SUM(CASE WHEN p.estado_fisico = 'Lesões Leves'   THEN 1 ELSE 0 END)           AS n_leves,
           SUM(CASE WHEN p.tipo_envolvido = 'Pedestre'       THEN 1 ELSE 0 END)           AS n_pedestres
    FROM   pessoas p
    GROUP BY p.acidente_id
)
SELECT
    a.id,
    COALESCE(tv.nome,  'Não Informado') AS tracado,
    COALESCE(co.nome,  'Não Informado') AS condicao_meteo,
    COALESCE(fp.nome,  'Não Informado') AS fase_dia,
    COALESCE(tp.nome,  'Não Informado') AS tipo_pista,
    COALESCE(br.nome,  'Não Informado') AS br,
    COALESCE(act.tipos_acidente, '')    AS tipos_acidente,
    COALESCE(acc.causas, '')            AS causas,
    COALESCE(av.n_veiculos,   0)        AS n_veiculos,
    COALESCE(ap.n_pessoas,    0)        AS n_pessoas,
    COALESCE(ap.n_obitos,     0)        AS n_obitos,
    COALESCE(ap.n_graves,     0)        AS n_graves,
    COALESCE(ap.n_leves,      0)        AS n_leves,
    COALESCE(av.n_motos,      0)        AS n_motos,
    COALESCE(av.n_bicicletas, 0)        AS n_bicicletas,
    COALESCE(ap.n_pedestres,  0)        AS n_pedestres,
    COALESCE(av.n_pesados,    0)        AS n_pesados
FROM acidentes_validos a
LEFT JOIN acc_tracado     atj ON atj.acidente_id  = a.id
LEFT JOIN tracados_via    tv  ON atj.tracado_id   = tv.id
LEFT JOIN condicoes_metereologicas co ON a.condicao_metereologica_id = co.id
LEFT JOIN fases_dia       fp  ON a.fase_dia_id    = fp.id
LEFT JOIN tipos_pista     tp  ON a.tipo_pista_id  = tp.id
LEFT JOIN brs             br  ON a.br_id          = br.id
LEFT JOIN acc_tipos       act ON act.acidente_id  = a.id
LEFT JOIN acc_causas      acc ON acc.acidente_id  = a.id
LEFT JOIN acc_veiculos    av  ON av.acidente_id   = a.id
LEFT JOIN acc_pessoas     ap  ON ap.acidente_id   = a.id
"""


def load_data() -> pd.DataFrame:
    print("Carregando base de dados validada…")
    df = run_query(_DATA_SQL)
    print(f"  {len(df):,} acidentes válidos carregados")
    return df


# ── Level 1: Event class ──────────────────────────────────────────────────────

# Lista canônica de todas as 14 classes que assign_event_class() pode produzir
# (13 gatilhos detectáveis + "Outro"), usada para exibir todas nos gráficos
# mesmo quando uma classe tem poucos/0 acidentes na base.
L1_EVENT_CLASSES_CANONICAL = [
    "Colisão Frontal", "Colisão Traseira", "Colisão Lateral", "Colisão Transversal",
    "Atropelamento Pedestre", "Atropelamento Animal", "Capotamento/Tombamento",
    "Saída de Pista", "Queda de Ocupante", "Incêndio", "Derramamento de Carga",
    "Engavetamento", "Colisão com Objeto", "Outro",
]


def assign_event_class(tipos: str) -> list[str]:
    """Return ALL applicable event classes (multi-label)."""
    if not isinstance(tipos, str):
        tipos = ""
    t = tipos.lower()
    classes = []

    if "colisão frontal"   in t: classes.append("Colisão Frontal")
    if "colisão traseira"  in t: classes.append("Colisão Traseira")
    if "colisão lateral"   in t: classes.append("Colisão Lateral")
    if "colisão transversal" in t: classes.append("Colisão Transversal")
    if "atropelamento de pedestre" in t: classes.append("Atropelamento Pedestre")
    if "atropelamento de animal"   in t: classes.append("Atropelamento Animal")
    if any(x in t for x in ("capotamento", "tombamento")): classes.append("Capotamento/Tombamento")
    if "saída de leito carroçável" in t: classes.append("Saída de Pista")
    if "queda de ocupante" in t: classes.append("Queda de Ocupante")
    if "incêndio" in t: classes.append("Incêndio")
    if "derramamento de carga" in t: classes.append("Derramamento de Carga")
    if "engavetamento" in t: classes.append("Engavetamento")
    # "colisão com objeto fixo" nunca batia com os valores reais do banco
    # ("Colisão com objeto" | "... em movimento" | "... estático") — 94.505
    # acidentes caíam silenciosamente em "Outro". Corrigido para o substring real.
    if "colisão com objeto" in t: classes.append("Colisão com Objeto")
    # Não existe (e não deveria existir) uma classe L1 "Colisão com Ciclista":
    # para a PRF, bicicleta é um TIPO DE VEÍCULO (tipos_veiculo), não um tipo
    # de vítima como pedestre/animal — acidentes com ciclista são classificados
    # pelo mecanismo real da colisão (Colisão Transversal, Traseira, Queda de
    # Ocupante etc.), exatamente como motocicleta. Confirmado nos CSVs brutos
    # da PRF (2017-2026): a palavra "ciclista" nunca ocorre; "Bicicleta" ocorre
    # normalmente como tipo_veiculo. Ciclista é um atributo MODAL (Nível 3,
    # n_bicicletas/"+Ciclista"), não um gatilho de Nível 1 — simétrico ao
    # tratamento de motocicleta, que também não tem classe L1 própria.
    if any(x in t for x in ("motocicleta", "motoneta")): pass  # captured via modal

    if not classes:
        classes.append("Outro")
    return classes


# ── Level 2: ODD ─────────────────────────────────────────────────────────────

_TRACADO_MAP = {
    "Reta":               "Reta",
    "Curva":              "Curva",
    "Declive":            "Declive/Aclive",
    "Aclive":             "Declive/Aclive",
    "Interseção de Vias": "Interseção",
    "Rotatória":          "Rotatória",
    "Ponte":              "Obra-de-Arte",
    "Túnel":              "Obra-de-Arte",
    "Viaduto":            "Obra-de-Arte",
}

_FASE_MAP = {
    "Pleno dia":          "Diurno",
    "Amanhecer":          "Amanhecer",
    "Anoitecer":          "Anoitecer",
    "Plena Noite":        "Noturno",
}

_METEO_MAP = {
    "Céu Claro":          "Seco",
    "Nublado":            "Seco",
    "Chuva":              "Chuva",
    "Garoa/Chuvisco":     "Chuva",
    "Nevoeiro/Neblina":   "Neblina",
    "Sol":                "Seco",
    "Vento":              "Adverso",
    "Neve":               "Adverso",
    "Granizo":            "Adverso",
}


def assign_odd(row) -> str:
    geo   = _TRACADO_MAP.get(row["tracado"], "Outro")
    luz   = _FASE_MAP.get(row["fase_dia"],   "Outro")
    meteo = _METEO_MAP.get(row["condicao_meteo"], "Outro")
    return f"{geo} / {luz} / {meteo}"


# ── Level 3: Modal profile ────────────────────────────────────────────────────

def assign_modal(row) -> str:
    parts = []
    if row["n_pesados"]   > 0: parts.append("Pesado")
    if row["n_motos"]     > 0: parts.append("Moto")
    if row["n_bicicletas"]> 0: parts.append("Ciclista")
    if row["n_pedestres"] > 0: parts.append("Pedestre")
    n_veic = row["n_veiculos"]
    if n_veic >= 3: parts.insert(0, "Multi-veículo")
    elif n_veic == 2 and not parts: parts.append("2 VLs")
    elif n_veic <= 1 and not parts: parts.append("1 VL")
    return "+".join(parts) if parts else "1 VL"


# ── ADAS/SOTIF mapping ────────────────────────────────────────────────────────

_ADAS_MAP = {
    "Colisão Frontal":          ["AEB-FCW", "LKA"],
    "Colisão Traseira":         ["AEB-Rear", "FCW"],
    "Colisão Lateral":          ["BSD", "LCW"],
    "Colisão Transversal":      ["AEB-Intersection", "V2X-GLOSA"],
    "Atropelamento Pedestre":   ["AEB-VRU-Pedestrian", "V2X-GLOSA"],
    "Atropelamento Animal":     ["AEB-VRU-Animal"],
    "Capotamento/Tombamento":   ["RSC", "ESC"],
    "Saída de Pista":           ["LKA", "RDW"],
    "Queda de Ocupante":        ["Passive-Safety"],
    "Engavetamento":            ["AEB-Rear", "CACC"],
    "Colisão com Objeto":       ["AEB-FCW"],
    "Incêndio":                 ["FDS"],
    "Derramamento de Carga":    ["HazMat-Alert"],
    "Outro":                    [],
}


# ── Build taxonomy ────────────────────────────────────────────────────────────

def build_taxonomy(df: pd.DataFrame) -> pd.DataFrame:
    print("Construindo taxonomia 3 níveis…")
    rows = []
    for _, acc in df.iterrows():
        for evt_class in assign_event_class(acc["tipos_acidente"]):
            rows.append({
                "acidente_id":   acc["id"],
                "nivel1_evento": evt_class,
                "nivel2_odd":    assign_odd(acc),
                "nivel3_modal":  assign_modal(acc),
                "n_obitos":      acc["n_obitos"],
                "n_graves":      acc["n_graves"],
                "n_acidentes_raw": 1,
                "adas_functions": ", ".join(_ADAS_MAP.get(evt_class, [])),
            })

    tax = pd.DataFrame(rows)
    print(f"  {len(tax):,} instâncias (multi-label expandido)")
    return tax


def wilson_lower_bound(x: np.ndarray, n: np.ndarray, z: float = 1.96) -> np.ndarray:
    """Wilson (1927) 95% lower confidence bound for a binomial proportion x/n.

    Corrects the small-sample instability of raw taxa_obito_pct — e.g. a
    single-accident cell with 1 death reads as "100% fatal" on the raw rate,
    but Wilson shrinks that to ~21%, reflecting the real statistical
    uncertainty. Converges to the raw rate as n grows.
    """
    n = np.asarray(n, dtype=float)
    x = np.asarray(x, dtype=float)
    p = np.divide(x, n, out=np.zeros_like(x), where=n > 0)
    denom = 1 + z**2 / n
    center = p + z**2 / (2 * n)
    margin = z * np.sqrt((p * (1 - p) + z**2 / (4 * n)) / n)
    lower = (center - margin) / denom
    return np.where(n > 0, np.clip(lower, 0.0, 1.0), 0.0)


def aggregate_taxonomy(tax: pd.DataFrame) -> pd.DataFrame:
    tax = tax.copy()
    tax["fatal_flag"] = (tax["n_obitos"] > 0).astype(int)

    agg = tax.groupby(["nivel1_evento", "nivel2_odd", "nivel3_modal", "adas_functions"]).agg(
        n_acidentes        = ("acidente_id",  "nunique"),
        n_acidentes_fatais = ("fatal_flag",   "sum"),
        n_obitos           = ("n_obitos",     "sum"),
        n_graves           = ("n_graves",     "sum"),
    ).reset_index()

    agg["taxa_obito_pct"] = agg["n_obitos"] / agg["n_acidentes"] * 100
    agg["wilson_lower"] = wilson_lower_bound(agg["n_acidentes_fatais"], agg["n_acidentes"])

    # Frequency-Severity: contagem esperada conservadora de acidentes fatais
    # (análogo ao Expected Crash Frequency / Empirical Bayes do AASHTO HSM)
    agg["score_av"] = (agg["n_acidentes"] * agg["wilson_lower"]).round(2)

    # Cauda longa: severidade estatisticamente confiável, penalizada por volume,
    # para não deixar cenários raros-porém-letais dominados pelos de alto volume
    agg["score_cauda_longa"] = (
        agg["wilson_lower"] / np.log1p(agg["n_acidentes"])
    ).round(4)

    agg = agg.sort_values("score_av", ascending=False).reset_index(drop=True)
    agg.insert(0, "cell_id", np.arange(1, len(agg) + 1))
    return agg


# ── Figures ───────────────────────────────────────────────────────────────────

def plot_top_scenarios(agg: pd.DataFrame, top_n: int = 25):
    top = agg.head(top_n).copy()
    top["label"] = (
        top["nivel1_evento"].str[:20] + "\n"
        + top["nivel2_odd"].str.split(" / ").str[0].str.strip()
        + " · " + top["nivel3_modal"].str[:15]
    )

    fig, ax = plt.subplots(figsize=(14, 9))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ax.barh(range(top_n), top["score_av"].values[::-1],
            color="#F2B327", alpha=0.9)

    ax.set_yticks(range(top_n))
    ax.set_yticklabels(top["label"].values[::-1], fontsize=8, color="#222222")
    ax.set_xlabel("FEAF — Frequência Esperada de Acidentes Fatais", color="#333333")
    ax.set_title(f"Top {top_n} Cenários Críticos — Taxonomia AV/CAV", color="#1a1a1a", fontsize=13)
    ax.tick_params(colors="#333333")
    for sp in ax.spines.values():
        sp.set_edgecolor("#999999")

    fig.tight_layout()
    path = FIGS_DIR / "top_cenarios_taxonomia.png"
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path.name


def plot_cauda_longa(agg: pd.DataFrame, top_n: int = 20, n_max: int = 30):
    """Top cenários de cauda longa: raros (poucos acidentes) mas com maior
    limite inferior de Wilson — severidade estatisticamente confiável mesmo
    em amostra pequena, sem serem dominados pelos cenários de alto volume."""
    pool = agg[agg["n_acidentes"] <= n_max].copy()
    top = pool.sort_values("score_cauda_longa", ascending=False).head(top_n)
    top["label"] = (
        top["nivel1_evento"].str[:20] + "\n"
        + top["nivel2_odd"].str.split(" / ").str[0].str.strip()
        + " · " + top["nivel3_modal"].str[:15]
        + " (n=" + top["n_acidentes"].astype(str) + ")"
    )

    fig, ax = plt.subplots(figsize=(14, 8))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ax.barh(range(len(top)), (top["wilson_lower"] * 100).values[::-1],
            color="#8E44AD", alpha=0.85)

    ax.set_yticks(range(len(top)))
    ax.set_yticklabels(top["label"].values[::-1], fontsize=8, color="#222222")
    ax.set_xlabel("Limite inferior de Wilson — P(acidente fatal), 95% (%)", color="#333333")
    ax.set_title(f"Top {len(top)} Cenários de Cauda Longa — ICL (raros, n_acidentes ≤ {n_max})",
                 color="#1a1a1a", fontsize=13)
    ax.tick_params(colors="#333333")
    for sp in ax.spines.values():
        sp.set_edgecolor("#999999")

    fig.tight_layout()
    path = FIGS_DIR / "cauda_longa_taxonomia.png"
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path.name


def plot_event_distribution(agg: pd.DataFrame, n_total: int = None):
    """Distribuição por Classe de Evento (Nível 1) — mostra as 14 classes
    canônicas, incluindo as com poucos acidentes, para não ocultar gatilhos
    definidos na taxonomia mas raros na base real.
    Como o Nível 1 é multi-label, a soma das barras excede o total de
    acidentes — um mesmo acidente pode contar em mais de uma classe."""
    ev = (
        agg.groupby("nivel1_evento")["n_acidentes"].sum()
        .reindex(L1_EVENT_CLASSES_CANONICAL, fill_value=0)
        .sort_values(ascending=False)
    )

    fig, ax = plt.subplots(figsize=(12, 6))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ax.bar(range(len(ev)), ev.values, color="#2C7FB8", alpha=0.9)
    ax.set_xticks(range(len(ev)))
    ax.set_xticklabels(ev.index, rotation=40, ha="right", fontsize=9, color="#222222")
    ax.set_ylabel("Número de acidentes", color="#333333")
    title = "Distribuição por Classe de Evento (Nível 1 — multi-label)"
    if n_total:
        title += f"\ntotal de acidentes: {n_total:,}  ·  soma das barras pode exceder o total"
    ax.set_title(title, color="#1a1a1a", fontsize=12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:,.0f}"))
    ax.tick_params(colors="#333333")
    for sp in ax.spines.values():
        sp.set_edgecolor("#999999")
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)

    fig.tight_layout()
    path = FIGS_DIR / "distribuicao_evento.png"
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path.name


# ── Report ────────────────────────────────────────────────────────────────────

def build_report(agg: pd.DataFrame, fig_top: str, fig_dist: str, fig_cauda_longa: str, n_total: int):
    n_cat_total = len(agg)
    n_cat_active = (agg["n_acidentes"] > 0).sum()
    top50 = agg.head(50)

    ev_summary = agg.groupby("nivel1_evento").agg(
        n_acidentes=("n_acidentes","sum"),
        n_obitos=("n_obitos","sum"),
        score_total=("score_av","sum"),
        n_funcoes_adas=("adas_functions", lambda x: sum(1 for v in x if v))
    ).sort_values("score_total", ascending=False).reset_index()

    lines = [
        "# Taxonomia AV/CAV — Cenários Críticos para Testes",
        "",
        "> **Alinhamento:** SOTIF ISO 21448 · ODD · ADAS Feature Mapping",
        "> **Base:** `acidentes_validos` (anomalias removidas)",
        "",
        "## 1. Resumo da Taxonomia",
        "",
        f"| Dimensão | Valor |",
        f"|---|---|",
        f"| Acidentes na base válida | {n_total:,} |",
        f"| Categorias ativas (L1×L2×L3) | {n_cat_active:,} |",
        f"| Categorias total geradas | {n_cat_total:,} |",
        f"| % de ativação | {n_cat_active/n_cat_total*100:.1f}% |",
        "",
        "### Nível 1 — Classes de Evento",
        "",
        "| Evento | Acidentes | Óbitos | FEAF | Funções ADAS |",
        "|---|---|---|---|---|",
    ]
    for _, row in ev_summary.iterrows():
        adas = ", ".join(_ADAS_MAP.get(row["nivel1_evento"], []))[:50]
        lines.append(
            f"| {row['nivel1_evento']} | {int(row['n_acidentes']):,} "
            f"| {int(row['n_obitos']):,} | {row['score_total']:,.0f} | {adas} |"
        )

    lines += [
        "",
        "## 2. Distribuição por Classe de Evento",
        "",
        f"![Distribuição por evento]({fig_dist})",
        "",
        "## 3. Metodologia dos Indicadores de Criticidade",
        "",
        "O `score_av` anterior (`n_obitos×5 + n_graves×2 × log1p(n_acidentes)`) usava pesos "
        "arbitrários sem base citável. Foi substituído por dois indicadores estatisticamente "
        "fundamentados — ver comparação completa em `RELATORIO_INDICADORES_CRITICIDADE.md`.",
        "",
        "**Limite inferior de Wilson** — corrige a instabilidade da taxa bruta "
        "`n_acidentes_fatais/n_acidentes` em células com poucos registros (uma célula com "
        "1 acidente fatal em 1 registrado leria \"100% fatal\"; o Wilson reduz isso a ~21%, "
        "refletindo a incerteza estatística real) [Wilson, 1927].",
        "",
        "```",
        "wilson_lower = limite_inferior_wilson(n_acidentes_fatais, n_acidentes, 95%)",
        "```",
        "",
        "**FEAF — Frequência Esperada de Acidentes Fatais** (substitui o nome anterior "
        "\"Score AV\") — contagem esperada conservadora de acidentes fatais por célula, "
        "análoga ao método de Expected Crash Frequency / Empirical Bayes do AASHTO "
        "Highway Safety Manual, e ao padrão exposição×severidade discutido em "
        "Feng et al. (2021) e Gulino et al. (2024):",
        "",
        "```",
        "score_av = n_acidentes × wilson_lower   # FEAF",
        "```",
        "",
        "**ICL — Índice de Cauda Longa** — prioriza severidade estatisticamente confiável em "
        "cenários raros, penalizando o volume (o oposto do FEAF), para não deixar "
        "padrões raros-porém-letais mascarados pelos de alto volume:",
        "",
        "```",
        "score_cauda_longa = wilson_lower / log1p(n_acidentes)   # ICL",
        "```",
        "",
        "## 4. Top 50 Cenários Críticos (FEAF)",
        "",
        f"![Top cenários]({fig_top})",
        "",
        "| Rank | Evento (L1) | ODD (L2) | Modal (L3) | Acidentes | Ac. Fatais | Wilson % | FEAF | ADAS |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, row in top50.iterrows():
        lines.append(
            f"| {i+1} | {row['nivel1_evento']} | {row['nivel2_odd']} "
            f"| {row['nivel3_modal']} | {int(row['n_acidentes']):,} "
            f"| {int(row['n_acidentes_fatais']):,} | {row['wilson_lower']*100:.1f}% "
            f"| {row['score_av']:,.1f} | {row['adas_functions']} |"
        )

    n_max_cauda = 30
    top_cauda = agg[agg["n_acidentes"] <= n_max_cauda].sort_values(
        "score_cauda_longa", ascending=False).head(20)
    lines += [
        "",
        f"## 5. Top 20 Cenários de Cauda Longa — ICL (raros, n_acidentes ≤ {n_max_cauda})",
        "",
        f"![Cauda longa]({fig_cauda_longa})",
        "",
        "| Rank | Evento (L1) | ODD (L2) | Modal (L3) | Acidentes | Ac. Fatais | Wilson % |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, (_, row) in enumerate(top_cauda.iterrows(), start=1):
        lines.append(
            f"| {i} | {row['nivel1_evento']} | {row['nivel2_odd']} "
            f"| {row['nivel3_modal']} | {int(row['n_acidentes']):,} "
            f"| {int(row['n_acidentes_fatais']):,} | {row['wilson_lower']*100:.1f}% |"
        )

    lines += [
        "",
        "## 6. Taxonomia — 3 Níveis",
        "",
        "```",
        "Nível 1 — Classe de Evento (13 + Outro = 14 classes)",
        "  Colisão Frontal | Colisão Traseira | Colisão Lateral | Colisão Transversal",
        "  Atropelamento Pedestre | Atropelamento Animal | Capotamento/Tombamento",
        "  Saída de Pista | Queda de Ocupante | Engavetamento | Colisão com Objeto",
        "  Incêndio | Derramamento de Carga | Outro",
        "  (Sem 'Colisão com Ciclista': para a PRF bicicleta é tipo de veículo, não",
        "   tipo de vítima — acidentes com ciclista são classificados pelo mecanismo",
        "   real da colisão. Ciclista é atributo modal — Nível 3, '+Ciclista' —,",
        "   simétrico ao tratamento de motocicleta)",
        "",
        "Nível 2 — ODD: Geometria / Iluminação / Condição Climática",
        "  Geometria:   Reta | Curva | Declive/Aclive | Interseção | Rotatória | Obra-de-Arte | Outro",
        "  Iluminação:  Diurno | Amanhecer | Anoitecer | Noturno",
        "  Condição:    Seco | Chuva | Neblina | Adverso | Outro",
        "  → max 7 × 4 × 5 = 140 ODDs",
        "  (Iluminação não tem 'Outro': fases_dia tem exatamente 4 valores no banco,",
        "   sem nulos possíveis — diferente de Geometria/Clima, onde 'Outro' é",
        "   alcançável por traçados não mapeados / condição 'Ignorado')",
        "",
        "Nível 3 — Perfil Modal",
        "  1 VL | 2 VLs | Multi-veículo | +Pesado | +Moto | +Ciclista | +Pedestre",
        "  → max ~10 combinações relevantes",
        "",
        "Total máximo: 14 × 140 × 10 = 19.600 (vs 183.360 da taxonomia 5-níveis original)",
        "```",
        "",
        "## 7. Mapeamento ADAS/SOTIF",
        "",
        "| Classe de Evento | Funções ADAS | Cenário SOTIF |",
        "|---|---|---|",
        "| Colisão Frontal | AEB-FCW, LKA | Falha de manutenção de faixa em reta/curva |",
        "| Colisão Traseira | AEB-Rear, FCW | Falha de detecção de veículo lento à frente |",
        "| Atropelamento Pedestre | AEB-VRU-Pedestrian | Pedestre em cruzamento não sinalizado |",
        "| Capotamento/Tombamento | RSC, ESC | Perda de controle em curva molhada |",
        "| Saída de Pista | LKA, RDW | Fadiga do condutor em trecho noturno |",
        "| Engavetamento | AEB-Rear, CACC | Veículo de referência em freio abrupto |",
        "| Colisão Transversal | AEB-Intersection, V2X | Veículo invadindo preferencial |",
        "",
        "> **Ciclista (AEB-VRU-Cyclist):** não é uma classe de evento própria — é um",
        "> atributo modal (Nível 3, `n_bicicletas`/\"+Ciclista\"). Cenários relevantes",
        "> para essa função ADAS devem ser filtrados pelo perfil modal, não pela",
        "> classe de evento; eles já aparecem distribuídos entre Colisão Transversal,",
        "> Traseira, Frontal, Queda de Ocupante etc., conforme o mecanismo real.",
        "",
        "## 8. Arquivo de Exportação",
        "",
        "Ver `cenarios_criticos_av.csv` — os 50 cenários mais críticos com todos os",
        "atributos para priorização de simulações SIL/HIL.",
    ]

    report_path = REPORTS_DIR / "RELATORIO_TAXONOMIA_AV.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Relatório salvo em {report_path}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    df  = load_data()
    tax = build_taxonomy(df)
    agg = aggregate_taxonomy(tax)

    fig_top         = plot_top_scenarios(agg)
    fig_dist        = plot_event_distribution(agg, n_total=len(df))
    fig_cauda_longa = plot_cauda_longa(agg)

    # Export top-50
    csv_path = REPORTS_DIR / "cenarios_criticos_av.csv"
    agg.head(50).to_csv(csv_path, index=False)
    print(f"CSV exportado: {csv_path}")

    # Full taxonomy export
    full_path = REPORTS_DIR / "taxonomia_completa.csv"
    agg.to_csv(full_path, index=False)
    print(f"Taxonomia completa: {full_path} ({len(agg):,} linhas)")

    build_report(agg, fig_top, fig_dist, fig_cauda_longa, n_total=len(df))
    print("Concluído.")


if __name__ == "__main__":
    main()
