"""
Distribuição ordenada de FEAF, ICL e n_acidentes entre as células ativas da
taxonomia, e comparação direta entre FEAF e ICL.

Lê reports/taxonomia_completa.csv (saída de 03_taxonomia_av.py, que atribui a
cada célula um `cell_id` numérico sequencial, 1..N, ordenado por FEAF
decrescente) e gera:
  - distribuicao_feaf.png / distribuicao_icl.png / distribuicao_n_acidentes.png
    -- área ordenada de forma decrescente pelo respectivo indicador, com o
    rank (1..N) em escala linear nas abcissas (necessário para o efeito
    visual de cauda longa -- em escala log a cauda parece ocupar menos
    espaço do que realmente ocupa). Com ~10 mil categorias em ~1300 px de
    largura, o rasterizador Agg descarta os picos mais extremos e finos
    independentemente do dpi (os maiores valores desapareciam
    silenciosamente do gráfico); por isso a série é reamostrada para no
    máximo `max_points` posições antes de desenhar, sempre preservando o
    valor máximo, o que resolve a renderização sem alterar a forma da curva
    (monotônica decrescente) na resolução exibida.
  - distribuicao_n_acidentes_logx.png / _loglog.png -- mesma distribuição de
    n_acidentes, mas com o eixo X (rank) em escala log, e uma variante com X
    e Y ambos em log -- útil para inspecionar a forma da cauda longa em maior
    detalhe (a escala linear "esmaga" visualmente a cauda contra o eixo X;
    ver distribuicao_n_acidentes.png para a leitura de cauda longa "correta").
  - comparacao_feaf_icl.png -- dispersão FEAF (x) vs. ICL (y), colorida por
    n_acidentes. Plotar os dois indicadores contra cell_id resultava numa
    nuvem de pontos para o ICL (o ranking por FEAF não organiza o ICL); como
    FEAF = n·w e ICL = w/log1p(n) compartilham o mesmo w (limite de Wilson)
    e diferem apenas pela transformação de n, plotar um contra o outro revela
    diretamente essa relação -- um leque de retas por n_acidentes, com
    inclinação decrescente conforme o volume da célula aumenta.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).parent
CSV_PATH = BASE_DIR / "reports" / "taxonomia_completa.csv"
FIGS_DIR = BASE_DIR / "figs"
FIGS_DIR.mkdir(exist_ok=True)


def plot_distribution(values: pd.Series, label: str, filename: str, color: str, max_points: int = 1000,
                       xscale: str = "linear", yscale: str = "linear", figsize: tuple = (7, 3.6)):
    """xscale/yscale: "linear" ou "log".

    A amostragem para reduzir o número de pontos plotados precisa respeitar
    a escala do eixo X: uniforme em RANK (linspace) é correta para xscale
    "linear", mas em xscale "log" ela sub-amostra catastroficamente a
    primeira década (ranks 1-10) -- com max_points=1000 espalhados
    uniformemente em rank sobre ~10 mil células, o passo entre pontos
    amostrados é ~10, e nenhum ponto cai nos ranks 2-9; o resultado visual é
    um platô raso e reto exatamente onde a escala log mais precisaria de
    detalhe. Por isso, para xscale "log" a amostragem é log-espaçada
    (geomspace), densa nos primeiros ranks e esparsa nos últimos."""
    values = values.sort_values(ascending=False).reset_index(drop=True)
    n = len(values)

    if xscale == "log":
        idx = np.unique(np.round(np.geomspace(1, n, min(max_points, n))).astype(int) - 1)
    elif n > max_points:
        idx = np.unique(np.linspace(0, n - 1, max_points).astype(int))
    else:
        idx = np.arange(n)
    rank_ds = idx + 1
    values_ds = values.values[idx]

    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    ax.scatter(rank_ds, values_ds, s=8, color=color, alpha=0.6, linewidths=0)

    if xscale == "log":
        ax.set_xscale("log")
        ax.set_xlim(0.9, n * 1.05)  # margem para o marcador do rank=1 não ser cortado pela borda do eixo
    else:
        ax.set_xlim(-n * 0.01, n * 1.01)  # idem, em escala linear
    if yscale == "log":
        ax.set_yscale("log")
        ax.set_ylim(max(values_ds[values_ds > 0].min(), 1e-6) * 0.9, values.max() * 1.1)
    else:
        ax.set_ylim(0, values.max() * 1.02)

    ax.set_xlabel(f"Rank da célula (ordenado por {label} decrescente)",
                  color="#333333", fontsize=15)
    ax.set_ylabel(label, color="#333333", fontsize=15)
    titulo = f"Distribuição de {label} entre as {n:,} células ativas"
    ax.set_title(titulo, color="#1a1a1a", fontsize=17)
    ax.tick_params(colors="#333333", labelsize=13)
    for sp in ax.spines.values():
        sp.set_edgecolor("#999999")
    ax.grid(True, which="both" if (xscale == "log" or yscale == "log") else "major",
            axis="both" if xscale == "log" else "y", color="#e5e5e5", linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)

    fig.tight_layout()
    path = FIGS_DIR / filename
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path


def plot_feaf_icl_scatter(df: pd.DataFrame, filename: str = "comparacao_feaf_icl.png"):
    pos = df[(df["score_av"] > 0) & (df["score_cauda_longa"] > 0)]
    n_excluidas = len(df) - len(pos)

    fig, ax = plt.subplots(figsize=(10, 8))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")

    sca = ax.scatter(
        pos["score_av"], pos["score_cauda_longa"],
        c=pos["n_acidentes"], norm=mcolors.LogNorm(),
        cmap="viridis_r", s=10, alpha=0.7, linewidths=0,
    )

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("FEAF (escala log)", color="#333333")
    ax.set_ylabel("ICL (escala log)", color="#333333")
    ax.set_title(
        f"FEAF vs. ICL por célula (n={len(pos):,}; {n_excluidas:,} células sem\n"
        "evidência de acidente fatal, FEAF=ICL=0, omitidas)",
        color="#1a1a1a", fontsize=12,
    )
    ax.tick_params(colors="#333333")
    for sp in ax.spines.values():
        sp.set_edgecolor("#999999")
    ax.grid(True, which="both", color="#e5e5e5", linewidth=0.5, zorder=0)
    ax.set_axisbelow(True)

    cbar = fig.colorbar(sca, ax=ax)
    cbar.set_label("n_acidentes (escala log)", color="#333333")
    cbar.ax.tick_params(colors="#333333")

    fig.tight_layout()
    path = FIGS_DIR / filename
    fig.savefig(path, dpi=120, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  Figura salva: {path.name}")
    return path


def main():
    df = pd.read_csv(CSV_PATH)
    plot_distribution(df["score_av"], "FEAF", "distribuicao_feaf.png", "#F2B327")
    plot_distribution(df["score_cauda_longa"], "ICL", "distribuicao_icl.png", "#8E44AD")
    plot_distribution(df["n_acidentes"], "n_acidentes", "distribuicao_n_acidentes.png", "#C0392B")
    plot_distribution(df["n_acidentes"], "n_acidentes", "distribuicao_n_acidentes_logx.png", "#C0392B",
                       xscale="log", yscale="linear", figsize=(9, 5))
    plot_distribution(df["n_acidentes"], "n_acidentes", "distribuicao_n_acidentes_loglog.png", "#C0392B",
                       xscale="log", yscale="log")
    plot_feaf_icl_scatter(df)


if __name__ == "__main__":
    main()
