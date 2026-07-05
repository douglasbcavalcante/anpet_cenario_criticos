"""
Clustering of PRF accidents focused on critical AV/CAV scenarios.

Pipeline:
  1. Load SVD columns (svd_1..svd_40) from acidentes_validos + lethality enrichment
  2. MiniBatchKMeans on SVD space (k=20) — quality-scored with Silhouette + DB index
  3. HDBSCAN on SVD space (sklearn 1.9+) for density-based grouping
  4. Profile each cluster: lethality, road geometry, ODD attributes
  5. Rank clusters by AV criticality score
  6. Emit figures + reports/RELATORIO_CLUSTERING.md
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

from sklearn.cluster import MiniBatchKMeans, HDBSCAN
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score, davies_bouldin_score, calinski_harabasz_score
from sklearn.decomposition import PCA

sys.path.insert(0, str(Path(__file__).parent))
from db import run_query

warnings.filterwarnings("ignore", category=FutureWarning)

FIGS_DIR   = Path(__file__).parent / "figs"
REPORTS_DIR = Path(__file__).parent / "reports"
FIGS_DIR.mkdir(exist_ok=True)
REPORTS_DIR.mkdir(exist_ok=True)

SVD_COLS = [f"svd_{i}" for i in range(1, 41)]
SAMPLE_SILHOUETTE   = 30_000   # subset for Silhouette (expensive on full set)
KMEANS_K            = 20
HDBSCAN_MIN_CLUSTER = 300
HDBSCAN_SAMPLE      = 50_000  # HDBSCAN is O(n^2); subsample for feasibility

# ── Data loading ─────────────────────────────────────────────────────────────

_LOAD_SQL = """
SELECT
    a.id,
    {svd},
    COALESCE(tv.nome, 'Não Informado')      AS tracado,
    COALESCE(co.nome, 'Não Informado')      AS condicao_metereologica,
    COALESCE(fp.nome, 'Não Informado')      AS fase_dia,
    COALESCE(tp.nome, 'Não Informado')      AS tipo_pista,
    COUNT(DISTINCT p.pesid)                 AS n_pessoas,
    SUM(CASE WHEN p.estado_fisico = 'Óbito'         THEN 1 ELSE 0 END) AS n_obitos,
    SUM(CASE WHEN p.estado_fisico = 'Lesões Graves'  THEN 1 ELSE 0 END) AS n_graves,
    SUM(CASE WHEN p.estado_fisico = 'Lesões Leves'   THEN 1 ELSE 0 END) AS n_leves
FROM acidentes_validos a
LEFT JOIN (
    SELECT DISTINCT ON (acidente_id) acidente_id, tracado_id
    FROM acidente_tracado ORDER BY acidente_id, tracado_id
) atj ON atj.acidente_id = a.id
LEFT JOIN tracados_via                tv  ON atj.tracado_id               = tv.id
LEFT JOIN condicoes_metereologicas    co  ON a.condicao_metereologica_id  = co.id
LEFT JOIN fases_dia                   fp  ON a.fase_dia_id                = fp.id
LEFT JOIN tipos_pista                 tp  ON a.tipo_pista_id              = tp.id
LEFT JOIN pessoas                     p   ON p.acidente_id                = a.id
WHERE {svd_not_null}
GROUP BY a.id, {svd}, tv.nome, co.nome, fp.nome, tp.nome
""".format(
    svd=", ".join(f"a.{c}" for c in SVD_COLS),
    svd_not_null=f"a.{SVD_COLS[0]} IS NOT NULL",
)


def load_data() -> pd.DataFrame:
    print("Carregando dados SVD + enriquecimento de letalidade…")
    df = run_query(_LOAD_SQL)
    print(f"  {len(df):,} acidentes com SVD disponível")
    return df


# ── Clustering ───────────────────────────────────────────────────────────────

def fit_kmeans(X: np.ndarray, k: int):
    print(f"MiniBatchKMeans k={k}…")
    km = MiniBatchKMeans(n_clusters=k, random_state=42, batch_size=10_000,
                         n_init=10, max_iter=300)
    labels = km.fit_predict(X)
    return labels, km


def fit_hdbscan(X: np.ndarray):
    """Run HDBSCAN on a stratified sample, then assign remaining points by KMeans proximity."""
    rng = np.random.default_rng(42)
    n = len(X)
    sample_size = min(HDBSCAN_SAMPLE, n)
    idx_sample = rng.choice(n, size=sample_size, replace=False)
    Xs = X[idx_sample]

    print(f"HDBSCAN min_cluster_size={HDBSCAN_MIN_CLUSTER} on {sample_size:,} sample…")
    hdb = HDBSCAN(min_cluster_size=HDBSCAN_MIN_CLUSTER, min_samples=50,
                  cluster_selection_epsilon=0.0, metric="euclidean",
                  store_centers="centroid", n_jobs=-1)
    sample_labels = hdb.fit_predict(Xs)
    n_clusters = len(set(sample_labels)) - (1 if -1 in sample_labels else 0)
    n_noise    = (sample_labels == -1).sum()
    print(f"  {n_clusters} clusters, {n_noise:,} ruído na amostra ({n_noise/sample_size*100:.1f}%)")

    # Assign all points to nearest HDBSCAN cluster centroid (noise → -1 kept)
    labels_full = np.full(n, -1, dtype=np.int32)
    labels_full[idx_sample] = sample_labels
    if n_clusters > 0 and hasattr(hdb, "centroids_") and hdb.centroids_ is not None:
        centroids = hdb.centroids_
        # assign non-sampled points to nearest centroid
        unsampled_mask = np.ones(n, dtype=bool)
        unsampled_mask[idx_sample] = False
        Xu = X[unsampled_mask]
        dists = np.linalg.norm(Xu[:, None, :] - centroids[None, :, :], axis=2)
        labels_full[unsampled_mask] = np.argmin(dists, axis=1)
        # also re-assign noise in sample to nearest centroid
        noise_mask = np.zeros(n, dtype=bool)
        noise_mask[idx_sample] = sample_labels == -1
        if noise_mask.any():
            dists_n = np.linalg.norm(X[noise_mask][:, None, :] - centroids[None, :, :], axis=2)
            labels_full[noise_mask] = np.argmin(dists_n, axis=1)

    total_noise = (labels_full == -1).sum()
    print(f"  Rótulos atribuídos ao dataset completo. Ruído residual: {total_noise:,}")
    return labels_full


def compute_metrics(X: np.ndarray, labels: np.ndarray, algo: str) -> dict:
    mask = labels != -1
    Xm, lm = X[mask], labels[mask]
    if len(set(lm)) < 2:
        return {"algo": algo, "n_clusters": len(set(lm)), "silhouette": None,
                "davies_bouldin": None, "calinski_harabasz": None}
    idx = np.random.default_rng(42).choice(len(Xm),
                                           size=min(SAMPLE_SILHOUETTE, len(Xm)),
                                           replace=False)
    sil  = silhouette_score(Xm[idx], lm[idx], metric="euclidean")
    db   = davies_bouldin_score(Xm, lm)
    ch   = calinski_harabasz_score(Xm, lm)
    return {"algo": algo, "n_clusters": len(set(lm)),
            "silhouette": round(sil, 4), "davies_bouldin": round(db, 4),
            "calinski_harabasz": round(ch, 1)}


# ── Cluster profiling ────────────────────────────────────────────────────────

def profile_clusters(df: pd.DataFrame, labels: np.ndarray, algo: str) -> pd.DataFrame:
    df = df.copy()
    df["cluster"] = labels

    grp = df[df["cluster"] != -1].groupby("cluster").agg(
        n_acidentes   = ("id", "count"),
        n_obitos      = ("n_obitos", "sum"),
        n_graves      = ("n_graves", "sum"),
        top_tracado   = ("tracado", lambda x: x.value_counts().index[0]),
        top_meteo     = ("condicao_metereologica", lambda x: x.value_counts().index[0]),
        top_fase_dia  = ("fase_dia", lambda x: x.value_counts().index[0]),
        top_tipo_pista= ("tipo_pista", lambda x: x.value_counts().index[0]),
    ).reset_index()

    grp["taxa_obito_pct"]  = grp["n_obitos"] / grp["n_acidentes"] * 100
    grp["taxa_grave_pct"]  = grp["n_graves"] / grp["n_acidentes"] * 100

    # AV criticality score: severity × log-volume
    grp["score_av"] = (
        (grp["n_obitos"] * 5 + grp["n_graves"] * 2)
        * np.log1p(grp["n_acidentes"])
    ).round(1)

    grp = grp.sort_values("score_av", ascending=False).reset_index(drop=True)
    grp["rank"] = grp.index + 1
    grp["algo"] = algo
    return grp


# ── Figures ──────────────────────────────────────────────────────────────────

def _pca2(X: np.ndarray, labels: np.ndarray) -> tuple:
    pca = PCA(n_components=2, random_state=42)
    Xr  = pca.fit_transform(X)
    return Xr, pca.explained_variance_ratio_


def plot_clusters(X: np.ndarray, labels: np.ndarray, algo: str,
                  scores: dict, n_sample: int = 50_000):
    rng = np.random.default_rng(42)
    idx = rng.choice(len(X), size=min(n_sample, len(X)), replace=False)
    Xs, ls = X[idx], labels[idx]
    Xr, var = _pca2(Xs, ls)

    fig, ax = plt.subplots(figsize=(10, 7))
    ax.set_facecolor("white")
    fig.patch.set_facecolor("white")

    unique = sorted(set(ls))
    cmap = plt.get_cmap("tab20b")
    colors = {c: ("#bbbbbb" if c == -1 else cmap(i % 20)) for i, c in enumerate(unique)}
    sizes  = {c: (1 if c == -1 else 4) for c in unique}
    alpha  = {c: (0.15 if c == -1 else 0.55) for c in unique}

    for c in unique:
        m = ls == c
        ax.scatter(Xr[m, 0], Xr[m, 1], s=sizes[c], c=[colors[c]],
                   alpha=alpha[c], linewidths=0, rasterized=True)

    sil_txt = f"Silhouette={scores['silhouette']:.4f}" if scores["silhouette"] else ""
    db_txt  = f"DB={scores['davies_bouldin']:.4f}"     if scores["davies_bouldin"] else ""
    title   = (f"{algo} — {scores['n_clusters']} clusters  |  "
               f"PCA var {var[0]*100:.1f}%+{var[1]*100:.1f}%")
    subtitle = "  ".join(filter(None, [sil_txt, db_txt]))

    ax.set_title(title, color="#1a1a1a", fontsize=12, pad=10)
    ax.text(0.5, -0.08, subtitle, transform=ax.transAxes,
            ha="center", color="#555555", fontsize=9)
    ax.tick_params(colors="#333333")
    for spine in ax.spines.values():
        spine.set_edgecolor("#999999")

    path = FIGS_DIR / f"clusters_{algo.lower().replace(' ', '_')}.png"
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path.name


def plot_top_clusters(profile: pd.DataFrame, algo: str, top_n: int = 15):
    top = profile.head(top_n).copy()
    top["label"] = top["cluster"].astype(str).str.zfill(2) + "  " + top["top_tracado"]

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    fig.patch.set_facecolor("white")

    colors_bar = ["#F2B327"] * top_n

    for ax in axes:
        ax.set_facecolor("white")
        ax.tick_params(colors="#333333")
        for sp in ax.spines.values():
            sp.set_edgecolor("#999999")

    # Left: score AV
    axes[0].barh(top["label"][::-1], top["score_av"][::-1], color=colors_bar[::-1])
    axes[0].set_title("Score AV (severidade × log-volume)", color="#1a1a1a", fontsize=11)
    axes[0].set_xlabel("Score", color="#333333")

    # Right: taxa de óbito
    axes[1].barh(top["label"][::-1], top["taxa_obito_pct"][::-1], color=colors_bar[::-1])
    axes[1].set_title("Taxa de óbito (%)", color="#1a1a1a", fontsize=11)
    axes[1].set_xlabel("%", color="#333333")
    axes[1].xaxis.set_major_formatter(mticker.FormatStrFormatter("%.1f"))

    for ax in axes:
        ax.yaxis.set_tick_params(labelcolor="#222222", labelsize=8)

    fig.suptitle(f"{algo} — Top {top_n} clusters críticos para AV",
                 color="#1a1a1a", fontsize=13)
    fig.tight_layout()

    path = FIGS_DIR / f"top_clusters_{algo.lower().replace(' ', '_')}.png"
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path.name


# ── Markdown report ──────────────────────────────────────────────────────────

def _fmt(v, fmt="{:,.0f}") -> str:
    return fmt.format(v) if v is not None else "—"


def build_report(metrics_list: list, profiles: dict, fig_scatter: dict, fig_top: dict):
    lines = [
        "# Clustering Crítico de Acidentes — AV/CAV",
        "",
        "> Base: `acidentes_validos` (anomalias removidas). Espaço de features: SVD 40D.",
        "",
        "## 1. Métricas de Qualidade dos Clusters",
        "",
        "| Algoritmo | Clusters | Silhouette ↑ | Davies-Bouldin ↓ | Calinski-Harabász ↑ |",
        "|---|---|---|---|---|",
    ]
    for m in metrics_list:
        lines.append(
            f"| {m['algo']} | {m['n_clusters']} | {_fmt(m['silhouette'],'{:.4f}')} "
            f"| {_fmt(m['davies_bouldin'],'{:.4f}')} "
            f"| {_fmt(m['calinski_harabasz'],'{:,.0f}')} |"
        )

    lines += [
        "",
        "> **Silhouette**: [-1,1], maior é melhor (compacidade e separação).",
        "> **Davies-Bouldin**: ≥0, menor é melhor (razão intra/inter-cluster).",
        "> **Calinski-Harabász**: ≥0, maior é melhor (densidade relativa).",
        "",
    ]

    for algo, profile in profiles.items():
        top10 = profile.head(10)
        lines += [
            f"## 2. Perfil dos Clusters — {algo}",
            "",
            f"![Scatter PCA 2D]({fig_scatter[algo]})",
            "",
            f"![Top clusters críticos]({fig_top[algo]})",
            "",
            "### Top 10 clusters por Score AV",
            "",
            "| Rank | Cluster | Acidentes | Óbitos | Taxa Óbito | Top Traçado | Top Meteo | Top Fase | Score AV |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for _, row in top10.iterrows():
            lines.append(
                f"| {int(row['rank'])} | {int(row['cluster'])} "
                f"| {int(row['n_acidentes']):,} "
                f"| {int(row['n_obitos']):,} "
                f"| {row['taxa_obito_pct']:.1f}% "
                f"| {row['top_tracado']} "
                f"| {row['top_meteo']} "
                f"| {row['top_fase_dia']} "
                f"| {row['score_av']:,.0f} |"
            )
        lines.append("")

    lines += [
        "## 3. Score AV — Metodologia",
        "",
        "```",
        "score_av = (n_obitos × 5 + n_graves × 2) × log(1 + n_acidentes)",
        "```",
        "",
        "- **n_obitos**: `pessoas.estado_fisico = 'Óbito'` por cluster",
        "- **n_graves**: `pessoas.estado_fisico = 'Lesões Graves'` por cluster",
        "- **log(1 + volume)**: pondera clusters grandes sem deixar pequenos clusters "
        "letais passarem despercebidos",
        "",
        "Clusters com alto score AV indicam padrões de acidente frequentes E letais — "
        "candidatos prioritários para geração de cenários de teste AV.",
        "",
        "## 4. Interpretação para Testes AV/CAV",
        "",
        "| Atributo | Mapeamento ODD (SOTIF ISO 21448) |",
        "|---|---|",
        "| `top_tracado = Curva` | ODD: geometria de via complexa — testar LKAS/LKA |",
        "| `top_tracado = Interseção de Vias` | ODD: interseção não sinalizada — testar AEB + V2X |",
        "| `top_fase_dia = Plena Noite` | ODD: iluminação reduzida — testar câmera vs. LiDAR |",
        "| `top_meteo = Chuva` | ODD: superfície molhada — testar ABS + controle de tração |",
        "| `top_meteo = Nevoeiro` | ODD: visibilidade limitada — testar sensor fusion |",
        "| `top_tipo_pista = Simples` | ODD: pista única bidirecional — testar detecção de head-on |",
    ]

    report_path = REPORTS_DIR / "RELATORIO_CLUSTERING.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Relatório salvo em {report_path}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    df = load_data()

    X_raw = df[SVD_COLS].values.astype(np.float32)
    scaler = StandardScaler()
    X = scaler.fit_transform(X_raw)

    # MiniBatchKMeans
    km_labels, _ = fit_kmeans(X, KMEANS_K)
    km_metrics    = compute_metrics(X, km_labels, f"MiniBatchKMeans k={KMEANS_K}")
    km_profile    = profile_clusters(df, km_labels, f"MiniBatchKMeans k={KMEANS_K}")
    print(f"  Silhouette={km_metrics['silhouette']}  DB={km_metrics['davies_bouldin']}")

    # HDBSCAN
    hdb_labels  = fit_hdbscan(X)
    hdb_metrics = compute_metrics(X, hdb_labels, "HDBSCAN")
    hdb_profile = profile_clusters(df, hdb_labels, "HDBSCAN")
    print(f"  Silhouette={hdb_metrics['silhouette']}  DB={hdb_metrics['davies_bouldin']}")

    # Figures
    km_algo  = f"MiniBatchKMeans k={KMEANS_K}"
    hdb_algo = "HDBSCAN"

    fig_scatter = {
        km_algo:  plot_clusters(X, km_labels,  km_algo,  km_metrics),
        hdb_algo: plot_clusters(X, hdb_labels, hdb_algo, hdb_metrics),
    }
    fig_top = {
        km_algo:  plot_top_clusters(km_profile,  km_algo),
        hdb_algo: plot_top_clusters(hdb_profile, hdb_algo),
    }

    build_report(
        metrics_list=[km_metrics, hdb_metrics],
        profiles={km_algo: km_profile, hdb_algo: hdb_profile},
        fig_scatter=fig_scatter,
        fig_top=fig_top,
    )

    # Export cluster profiles as CSV
    km_out = REPORTS_DIR / "cluster_profile_kmeans.csv"
    hdb_out = REPORTS_DIR / "cluster_profile_hdbscan.csv"
    km_profile.to_csv(km_out, index=False)
    hdb_profile.to_csv(hdb_out, index=False)
    print(f"CSVs exportados: {km_out.name}, {hdb_out.name}")
    print("Concluído.")


if __name__ == "__main__":
    main()
