"""
Exporta as tabelas que justificam cada número citado na seção de Resultados
do artigo (artigo-latex/artigo.tex), a partir de reports/taxonomia_completa.csv
(saída de 03_taxonomia_av.py).

Cada tabela corresponde a uma afirmação específica do texto, para que os
números do artigo sejam sempre rastreáveis a um cálculo reprodutível:
  - resumo_taxonomia.csv       -- §3.1 (células ativas, cauda longa, evidência de fatalidade)
  - encolhimento_wilson.csv    -- §3.2 (taxa bruta vs. Wilson por faixa de n_acidentes)
  - feaf_icl_overlap.csv       -- §3.2 (sobreposição top-10/20/50 entre FEAF e ICL)
  - feaf_icl_correlacao.csv    -- §3.2 (correlação de Spearman, geral vs. células com fatalidade)
  - top{10,20,50}_feaf.csv/.tex -- top-N cenários por FEAF (§3.3, Tabela 2 do artigo é o top10)
  - top{10,20,50}_icl.csv/.tex  -- top-N cenários por ICL, raros (n_acidentes<=30; §3.3, Figura 2 é o top20)
  - geracao_cenarios.csv        -- §3.4 (cenários gerados no piloto vs. taxonomia completa)

As tabelas top-N são exportadas em dois formatos: .csv (para análise) e .tex
(tabularx + booktabs, prontas para \\input{} no artigo caso se queira detalhar
os top-20/50 além do top-10 já incluído no corpo do texto).

Ao final, imprime uma conferência linha-a-linha entre o valor calculado e o
valor atualmente citado no artigo, para detectar números desatualizados
(ex.: caso a taxonomia seja regerada após correções futuras).
"""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

BASE_DIR = Path(__file__).parent
CSV_PATH = BASE_DIR / "reports" / "taxonomia_completa.csv"
OUT_DIR = BASE_DIR / "reports" / "tabelas_artigo"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TEORICO_MAX = 14 * 140 * 27  # Nível 1 x Nível 2 (ODD) x Nível 3 (perfil modal)
N_CATEGORIAS_CENARIO = 2     # "criticos" (top-N FEAF) + "cauda_longa" (top-N ICL) -- ver cenarios/_selecao.py
N_POR_CATEGORIA = 50
PAPEIS_EGO = 3          # causador, vítima, espectador
INSTANCIAS_LHS = 5       # amostras concretas por cenário lógico


def classificar_criticidade(wilson_lower: pd.Series) -> pd.Series:
    return pd.cut(
        wilson_lower,
        bins=[-np.inf, 0.05, 0.15, 0.30, np.inf],
        labels=["Baixo", "Médio", "Alto", "Crítico"],
        right=False,
    )


def compute_resumo_taxonomia(df: pd.DataFrame) -> pd.DataFrame:
    n = len(df)
    com_fatal = (df["score_av"] > 0).sum()
    return pd.DataFrame([{
        "celulas_ativas": n,
        "celulas_teorico_max": TEORICO_MAX,
        "mediana_n_acidentes": df["n_acidentes"].median(),
        "pct_celulas_le_10_acidentes": round((df["n_acidentes"] <= 10).mean() * 100, 1),
        "pct_celulas_le_30_acidentes": round((df["n_acidentes"] <= 30).mean() * 100, 1),
        "celulas_com_evidencia_fatal": com_fatal,
        "pct_com_evidencia_fatal": round(com_fatal / n * 100, 1),
        "celulas_sem_evidencia_fatal": n - com_fatal,
        "pct_sem_evidencia_fatal": round((n - com_fatal) / n * 100, 1),
    }])


def compute_encolhimento_wilson(df: pd.DataFrame) -> pd.DataFrame:
    p_hat = df["n_acidentes_fatais"] / df["n_acidentes"] * 100
    bins = [(1, 1), (2, 5), (6, 20), (21, 100), (101, 1000), (1001, np.inf)]
    labels = ["1", "2-5", "6-20", "21-100", "101-1000", ">1000"]
    rows = []
    for (lo, hi), label in zip(bins, labels):
        mask = (df["n_acidentes"] >= lo) & (df["n_acidentes"] <= hi)
        sub = df[mask]
        rows.append({
            "faixa_n_acidentes": label,
            "n_celulas": len(sub),
            "taxa_bruta_media_pct": round(p_hat[mask].mean(), 1),
            "wilson_media_pct": round(sub["wilson_lower"].mean() * 100, 1),
        })
    return pd.DataFrame(rows)


def compute_feaf_icl_overlap(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for k in (10, 20, 50):
        top_feaf = set(df.sort_values("score_av", ascending=False).head(k)["cell_id"])
        top_icl = set(df.sort_values("score_cauda_longa", ascending=False).head(k)["cell_id"])
        overlap = len(top_feaf & top_icl)
        rows.append({"top_k": k, "celulas_em_comum": overlap, "pct_sobreposicao": round(overlap / k * 100, 1)})
    return pd.DataFrame(rows)


def compute_feaf_icl_correlacao(df: pd.DataFrame) -> pd.DataFrame:
    pos = df[(df["score_av"] > 0) & (df["score_cauda_longa"] > 0)]
    rho_all, _ = spearmanr(df["score_av"], df["score_cauda_longa"])
    rho_pos, _ = spearmanr(pos["score_av"], pos["score_cauda_longa"])
    return pd.DataFrame([
        {"grupo": "todas as células", "n_celulas": len(df), "spearman_rho": round(rho_all, 3)},
        {"grupo": "com evidência de fatalidade", "n_celulas": len(pos), "spearman_rho": round(rho_pos, 3)},
    ])


TOP_KS = (10, 20, 50)
N_MAX_CAUDA_LONGA = 30  # mesmo corte da Figura 2 do artigo e da categoria "cauda_longa" em cenarios/


def compute_top_feaf(df: pd.DataFrame, k: int) -> pd.DataFrame:
    top = df.sort_values("score_av", ascending=False).head(k).copy()
    top["rank"] = range(1, len(top) + 1)
    top["criticidade"] = classificar_criticidade(top["wilson_lower"])
    top["taxa_fatal_pct"] = top["taxa_obito_pct"].round(1)
    top["wilson_pct"] = (top["wilson_lower"] * 100).round(1)
    top["feaf"] = top["score_av"]
    return top[["rank", "criticidade", "nivel1_evento", "nivel2_odd", "nivel3_modal",
                "n_acidentes", "n_obitos", "taxa_fatal_pct", "wilson_pct", "feaf"]].rename(columns={
        "nivel1_evento": "evento_l1", "nivel2_odd": "odd_l2", "nivel3_modal": "modal_l3",
    })


def compute_top_icl(df: pd.DataFrame, k: int, n_max: int = N_MAX_CAUDA_LONGA) -> pd.DataFrame:
    pool = df[df["n_acidentes"] <= n_max]
    top = pool.sort_values("score_cauda_longa", ascending=False).head(k).copy()
    top["rank"] = range(1, len(top) + 1)
    top["wilson_pct"] = (top["wilson_lower"] * 100).round(1)
    top["icl"] = top["score_cauda_longa"]
    return top[["rank", "nivel1_evento", "nivel2_odd", "nivel3_modal", "n_acidentes", "wilson_pct", "icl"]].rename(
        columns={"nivel1_evento": "evento_l1", "nivel2_odd": "odd_l2", "nivel3_modal": "modal_l3"}
    )


def _fmt_pt(x, decimals: int = 0) -> str:
    """Formata número no padrão BR: ponto como separador de milhar, vírgula decimal."""
    s = f"{x:,.{decimals}f}"
    return s.replace(",", "").replace(".", ",").replace("", ".")


def to_latex_table(df: pd.DataFrame, headers: list[str], colspec: str, caption: str, label: str,
                    pct_cols=(), int_cols=(), dec_cols=()) -> str:
    """Gera uma tabela LaTeX (tabularx + booktabs) a partir de um DataFrame,
    com formatação numérica no padrão BR (vírgula decimal, ponto de milhar)."""
    lines = [
        r"\begin{table}[!ht]",
        r"\centering",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\scriptsize",
        rf"\begin{{tabularx}}{{\textwidth}}{{{colspec}}}",
        r"\toprule",
        " & ".join(rf"\textbf{{{h}}}" for h in headers) + r" \\",
        r"\midrule",
    ]
    for _, row in df.iterrows():
        cells = []
        for col, val in row.items():
            if col in pct_cols:
                cells.append(f"{_fmt_pt(val, 1)}\\%")
            elif col in int_cols:
                cells.append(_fmt_pt(val, 0))
            elif col in dec_cols:
                cells.append(_fmt_pt(val, dec_cols[col]))
            else:
                cells.append(str(val))
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines)


def export_top_feaf(df: pd.DataFrame, k: int, out_dir: Path):
    tabela = compute_top_feaf(df, k)
    tabela.to_csv(out_dir / f"top{k}_feaf.csv", index=False)
    latex = to_latex_table(
        tabela,
        headers=["Rank", "Criticidade", "Evento (L1)", "ODD (L2)", "Modal (L3)",
                 "Acidentes", "Óbitos", "Taxa Fatal", "Wilson (95\\%)", "FEAF"],
        colspec="c l X l l r r r r r",
        caption=f"Top {k} cenários críticos de teste AV/CAV por FEAF, extraídos da base da PRF.",
        label=f"tab:top{k}_feaf",
        pct_cols={"taxa_fatal_pct", "wilson_pct"},
        int_cols={"rank", "n_acidentes", "n_obitos"},
        dec_cols={"feaf": 2},
    )
    (out_dir / f"top{k}_feaf.tex").write_text(latex, encoding="utf-8")
    return tabela


def export_top_icl(df: pd.DataFrame, k: int, out_dir: Path):
    tabela = compute_top_icl(df, k)
    tabela.to_csv(out_dir / f"top{k}_icl.csv", index=False)
    latex = to_latex_table(
        tabela,
        headers=["Rank", "Evento (L1)", "ODD (L2)", "Modal (L3)", "Acidentes", "Wilson (95\\%)", "ICL"],
        colspec="c X l l r r r",
        caption=(f"Top {k} cenários de cauda longa por ICL "
                 f"(raros, $n_{{\\text{{acidentes}}}} \\le {N_MAX_CAUDA_LONGA}$), extraídos da base da PRF."),
        label=f"tab:top{k}_icl",
        pct_cols={"wilson_pct"},
        int_cols={"rank", "n_acidentes"},
        dec_cols={"icl": 4},
    )
    (out_dir / f"top{k}_icl.tex").write_text(latex, encoding="utf-8")
    return tabela


def compute_geracao_cenarios(df: pd.DataFrame) -> pd.DataFrame:
    n_ativas = len(df)
    celulas_piloto = N_CATEGORIAS_CENARIO * N_POR_CATEGORIA  # 2 x 50 = 100
    cenarios_por_celula = PAPEIS_EGO * (1 + 1 + INSTANCIAS_LHS)  # funcional + lógico + concretos = 21
    total_piloto = celulas_piloto * cenarios_por_celula
    total_completo = n_ativas * cenarios_por_celula
    return pd.DataFrame([{
        "n_categorias": N_CATEGORIAS_CENARIO,
        "celulas_por_categoria": N_POR_CATEGORIA,
        "celulas_selecionadas_piloto": celulas_piloto,
        "cenarios_por_celula": cenarios_por_celula,
        "funcionais_piloto": celulas_piloto * PAPEIS_EGO,
        "logicos_piloto": celulas_piloto * PAPEIS_EGO,
        "concretos_piloto": celulas_piloto * PAPEIS_EGO * INSTANCIAS_LHS,
        "total_cenarios_piloto": total_piloto,
        "celulas_ativas_taxonomia_completa": n_ativas,
        "total_cenarios_taxonomia_completa": total_completo,
        "fator_multiplicador": round(total_completo / total_piloto, 1),
    }])


def conferir_com_artigo(tabelas: dict):
    """Confere valores calculados contra os números atualmente citados no
    artigo, para detectar defasagem após futuras regerações da taxonomia."""
    citados = {
        "resumo_taxonomia.celulas_ativas": 10212,
        "resumo_taxonomia.celulas_teorico_max": 52920,
        "resumo_taxonomia.mediana_n_acidentes": 4.0,
        "resumo_taxonomia.pct_celulas_le_10_acidentes": 67.8,
        "resumo_taxonomia.pct_celulas_le_30_acidentes": 80.7,
        "resumo_taxonomia.celulas_com_evidencia_fatal": 5043,
        "resumo_taxonomia.celulas_sem_evidencia_fatal": 5169,
        "feaf_icl_overlap.pct_sobreposicao_top10": 0.0,
        "feaf_icl_overlap.pct_sobreposicao_top20": 0.0,
        "feaf_icl_overlap.pct_sobreposicao_top50": 0.0,
        "geracao_cenarios.total_cenarios_piloto": 420,
        "geracao_cenarios.total_cenarios_taxonomia_completa": 214452,
        "geracao_cenarios.fator_multiplicador": 511.0,  # artigo arredonda ("cerca de 511 vezes")
    }
    tolerancias = {"geracao_cenarios.fator_multiplicador": 0.6}
    calculados = {
        "resumo_taxonomia.celulas_ativas": tabelas["resumo_taxonomia"].loc[0, "celulas_ativas"],
        "resumo_taxonomia.celulas_teorico_max": tabelas["resumo_taxonomia"].loc[0, "celulas_teorico_max"],
        "resumo_taxonomia.mediana_n_acidentes": tabelas["resumo_taxonomia"].loc[0, "mediana_n_acidentes"],
        "resumo_taxonomia.pct_celulas_le_10_acidentes": tabelas["resumo_taxonomia"].loc[0, "pct_celulas_le_10_acidentes"],
        "resumo_taxonomia.pct_celulas_le_30_acidentes": tabelas["resumo_taxonomia"].loc[0, "pct_celulas_le_30_acidentes"],
        "resumo_taxonomia.celulas_com_evidencia_fatal": tabelas["resumo_taxonomia"].loc[0, "celulas_com_evidencia_fatal"],
        "resumo_taxonomia.celulas_sem_evidencia_fatal": tabelas["resumo_taxonomia"].loc[0, "celulas_sem_evidencia_fatal"],
        "feaf_icl_overlap.pct_sobreposicao_top10": tabelas["feaf_icl_overlap"].loc[0, "pct_sobreposicao"],
        "feaf_icl_overlap.pct_sobreposicao_top20": tabelas["feaf_icl_overlap"].loc[1, "pct_sobreposicao"],
        "feaf_icl_overlap.pct_sobreposicao_top50": tabelas["feaf_icl_overlap"].loc[2, "pct_sobreposicao"],
        "geracao_cenarios.total_cenarios_piloto": tabelas["geracao_cenarios"].loc[0, "total_cenarios_piloto"],
        "geracao_cenarios.total_cenarios_taxonomia_completa": tabelas["geracao_cenarios"].loc[0, "total_cenarios_taxonomia_completa"],
        "geracao_cenarios.fator_multiplicador": tabelas["geracao_cenarios"].loc[0, "fator_multiplicador"],
    }

    print("\n=== Conferência: artigo vs. cálculo atual ===")
    divergiu = False
    for chave, valor_artigo in citados.items():
        valor_calc = calculados[chave]
        ok = np.isclose(float(valor_artigo), float(valor_calc), rtol=0, atol=tolerancias.get(chave, 0.05))
        marca = "OK " if ok else "DIVERGE"
        if not ok:
            divergiu = True
        print(f"  [{marca}] {chave}: artigo={valor_artigo}  calculado={valor_calc}")
    if not divergiu:
        print("Todos os valores citados no artigo conferem com o cálculo atual.")
    else:
        print("Há divergência(s) -- revisar o texto do artigo com os valores acima.")


def main():
    df = pd.read_csv(CSV_PATH)

    tabelas = {
        "resumo_taxonomia": compute_resumo_taxonomia(df),
        "encolhimento_wilson": compute_encolhimento_wilson(df),
        "feaf_icl_overlap": compute_feaf_icl_overlap(df),
        "feaf_icl_correlacao": compute_feaf_icl_correlacao(df),
        "geracao_cenarios": compute_geracao_cenarios(df),
    }

    for nome, tabela in tabelas.items():
        path = OUT_DIR / f"{nome}.csv"
        tabela.to_csv(path, index=False)
        print(f"Tabela salva: {path.relative_to(BASE_DIR)} ({len(tabela)} linhas)")

    for k in TOP_KS:
        t_feaf = export_top_feaf(df, k, OUT_DIR)
        print(f"Tabela salva: reports/tabelas_artigo/top{k}_feaf.csv + .tex ({len(t_feaf)} linhas)")
        t_icl = export_top_icl(df, k, OUT_DIR)
        print(f"Tabela salva: reports/tabelas_artigo/top{k}_icl.csv + .tex ({len(t_icl)} linhas)")
        tabelas[f"top{k}_feaf"] = t_feaf
        tabelas[f"top{k}_icl"] = t_icl

    conferir_com_artigo(tabelas)


if __name__ == "__main__":
    main()
