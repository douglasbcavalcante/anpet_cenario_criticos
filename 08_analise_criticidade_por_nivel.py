"""
Resume FEAF e ICL agregados por cada nível da taxonomia (Nível 1 — Classe de
Evento; Nível 2 — ODD, decomposto em Geometria/Iluminação/Clima; Nível 3 —
Perfil Modal), em duas bases distintas:

  (a) "gerados"  -- só as 100 células selecionadas para geração de cenários
                     (50 "criticos" por FEAF + 50 "cauda_longa" por ICL, ver
                     cenarios/_selecao.py). Responde: "que níveis da
                     taxonomia estão representados nos cenários que de fato
                     viram arquivos OpenSCENARIO, e com que criticidade?"
  (b) "completo" -- as 10.212 células ativas da taxonomia inteira. Responde
                     a mesma pergunta, mas para a base toda, servindo de
                     referência para saber o que NÃO foi coberto pela
                     seleção de 100 células.

Saída (uma tabela .csv + .tex por nível × base, em reports/tabelas_artigo/):
  criticidade_nivel1_{gerados,completo}.csv/.tex   -- por Classe de Evento
  criticidade_nivel2_{geo,luz,clima}_{gerados,completo}.csv/.tex -- por componente do ODD
  criticidade_nivel3_{gerados,completo}.csv/.tex   -- por Perfil Modal
"""
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).parent
CSV_PATH = BASE_DIR / "reports" / "taxonomia_completa.csv"
OUT_DIR = BASE_DIR / "reports" / "tabelas_artigo"
OUT_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(BASE_DIR / "cenarios"))
from _selecao import CATEGORIAS, carregar_categoria  # noqa: E402
from _xosc_builder import parse_odd  # noqa: E402


def carregar_gerados(csv_path: Path) -> pd.DataFrame:
    """As 100 células selecionadas para geração de cenários, com a coluna
    `categoria_origem` indicando de qual categoria (criticos/cauda_longa)
    cada uma veio."""
    partes = []
    for categoria in CATEGORIAS:
        df = carregar_categoria(csv_path, categoria)
        df["categoria_origem"] = categoria
        partes.append(df)
    return pd.concat(partes, ignore_index=True)


def agregar_por_grupo(df: pd.DataFrame, coluna_grupo: str, com_categoria: bool) -> pd.DataFrame:
    linhas = []
    for grupo, sub in df.groupby(coluna_grupo):
        linha = {
            "grupo": grupo,
            "n_celulas": len(sub),
            "feaf_mediana": round(sub["score_av"].median(), 2),
            "feaf_max": round(sub["score_av"].max(), 2),
            "icl_mediana": round(sub["score_cauda_longa"].median(), 4),
            "icl_max": round(sub["score_cauda_longa"].max(), 4),
        }
        if com_categoria:
            linha["n_criticos"] = int((sub["categoria_origem"] == "criticos").sum())
            linha["n_cauda_longa"] = int((sub["categoria_origem"] == "cauda_longa").sum())
        linhas.append(linha)

    tabela = pd.DataFrame(linhas).sort_values("n_celulas", ascending=False).reset_index(drop=True)
    return tabela


def _fmt_pt(x, decimals: int = 0) -> str:
    s = f"{x:,.{decimals}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def to_latex_table(df: pd.DataFrame, headers: list, colspec: str, caption: str, label: str,
                    int_cols=(), dec_cols=()) -> str:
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
            if col in int_cols:
                cells.append(_fmt_pt(val, 0))
            elif col in dec_cols:
                cells.append(_fmt_pt(val, dec_cols[col]))
            else:
                cells.append(str(val))
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines)


def exportar(tabela: pd.DataFrame, nome: str, titulo_grupo: str, base_label: str, com_categoria: bool):
    tabela.to_csv(OUT_DIR / f"{nome}.csv", index=False)

    headers = [titulo_grupo, "N", "FEAF (mediana)", "FEAF (máx.)", "ICL (mediana)", "ICL (máx.)"]
    colspec = "X r r r r r"
    int_cols = {"n_celulas"}
    dec_cols = {"feaf_mediana": 2, "feaf_max": 2, "icl_mediana": 4, "icl_max": 4}
    if com_categoria:
        headers += ["Críticos", "Cauda longa"]
        colspec += " r r"
        int_cols |= {"n_criticos", "n_cauda_longa"}

    latex = to_latex_table(
        tabela, headers=headers, colspec=colspec,
        caption=f"Criticidade FEAF/ICL por {titulo_grupo} -- {base_label}.",
        label=f"tab:{nome}", int_cols=int_cols, dec_cols=dec_cols,
    )
    (OUT_DIR / f"{nome}.tex").write_text(latex, encoding="utf-8")
    print(f"Tabela salva: reports/tabelas_artigo/{nome}.csv + .tex ({len(tabela)} linhas)")


def main():
    df_completo = pd.read_csv(CSV_PATH)
    df_gerados  = carregar_gerados(CSV_PATH)

    geo, luz, clima = zip(*df_completo["nivel2_odd"].map(parse_odd))
    df_completo = df_completo.assign(geo=geo, luz=luz, clima=clima)
    geo, luz, clima = zip(*df_gerados["nivel2_odd"].map(parse_odd))
    df_gerados = df_gerados.assign(geo=geo, luz=luz, clima=clima)

    bases = [
        ("gerados",  df_gerados,  "cenários selecionados p/ geração (50 críticos + 50 cauda longa)", True),
        ("completo", df_completo, "toda a base de 10.212 células ativas", False),
    ]

    for sufixo, df, label, com_categoria in bases:
        t1 = agregar_por_grupo(df, "nivel1_evento", com_categoria)
        exportar(t1, f"criticidade_nivel1_{sufixo}", "Evento (L1)", label, com_categoria)

        for comp, nome_comp in [("geo", "Geometria"), ("luz", "Iluminação"), ("clima", "Clima")]:
            t2 = agregar_por_grupo(df, comp, com_categoria)
            exportar(t2, f"criticidade_nivel2_{comp}_{sufixo}", f"{nome_comp} (L2)", label, com_categoria)

        t3 = agregar_por_grupo(df, "nivel3_modal", com_categoria)
        exportar(t3, f"criticidade_nivel3_{sufixo}", "Modal (L3)", label, com_categoria)


if __name__ == "__main__":
    main()
