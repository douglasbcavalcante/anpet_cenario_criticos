"""
Seleção das células da taxonomia usadas como base para a geração de
cenários, organizadas em duas categorias com propósitos complementares
(ver dados_acidentes/prf/analise_acidentes_claude/README.md e o artigo em
artigo-latex/artigo.tex, §3.2, para a justificativa estatística completa):

  - "criticos"     -- top N por FEAF (score_av = n_acidentes × wilson_lower).
                       Cenários que combinam volume alto e severidade alta:
                       o "grosso" do risco observado na malha rodoviária.
  - "cauda_longa"  -- top N por ICL (score_cauda_longa = wilson_lower / ln(1+n_acidentes)),
                       restrito a células raras (n_acidentes <= N_MAX_CAUDA_LONGA).
                       Cenários estatisticamente confiáveis mas raros, que o
                       FEAF tende a subestimar por ter baixo volume absoluto.

Os dois conjuntos NÃO se sobrepõem por construção -- ver feaf_icl_overlap.csv
em reports/tabelas_artigo/ (0% de sobreposição nos cortes top-10/20/50).

Cada script de geração (01/02/03_gerar_cenarios_*.py) itera sobre as duas
categorias e gera o mesmo conjunto de artefatos (cenário funcional, lógico,
5 concretos via LHS, × 3 papéis do ego) para cada uma.
"""
from pathlib import Path

import pandas as pd

N_POR_CATEGORIA = 50
N_MAX_CAUDA_LONGA = 30  # mesmo corte da Figura 2 do artigo e de 07_exportar_tabelas_artigo.py

CATEGORIAS = {
    "criticos": {
        "coluna_score": "score_av",
        "filtro": None,
        "descricao": f"Top {N_POR_CATEGORIA} por FEAF (volume × severidade)",
    },
    "cauda_longa": {
        "coluna_score": "score_cauda_longa",
        "filtro": lambda df: df["n_acidentes"] <= N_MAX_CAUDA_LONGA,
        "descricao": f"Top {N_POR_CATEGORIA} por ICL, raros (n_acidentes <= {N_MAX_CAUDA_LONGA})",
    },
}


def carregar_categoria(csv_path: Path, categoria: str, n: int = N_POR_CATEGORIA) -> pd.DataFrame:
    """Carrega taxonomia_completa.csv e retorna as `n` células da `categoria`
    pedida, já ordenadas por rank (1..n) na coluna `rank`."""
    if categoria not in CATEGORIAS:
        raise ValueError(f"Categoria desconhecida: {categoria!r} (opções: {list(CATEGORIAS)})")

    cfg = CATEGORIAS[categoria]
    df = pd.read_csv(csv_path)
    if cfg["filtro"] is not None:
        df = df[cfg["filtro"](df)]

    top = df.sort_values(cfg["coluna_score"], ascending=False).head(n).reset_index(drop=True)
    top.insert(0, "rank", range(1, len(top) + 1))
    return top
