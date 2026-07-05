#!/usr/bin/env python3
"""
Roda a ferramenta scenario_quality_checker (ika-rwth-aachen) sobre TODOS os
arquivos OpenSCENARIO 1.0 (.xosc) gerados por 01/02/03_gerar_cenarios_*.py, e
resume os achados numa tabela por nível de abstração e categoria.

A ferramenta (https://github.com/ika-rwth-aachen/scenario_quality_checker)
não é instalada via pip -- foi clonada localmente em SQC_REPO_PATH (ver
constante abaixo; ajuste se clonar em outro caminho) e é usada aqui como
biblioteca Python (classe FileQualityChecker), não via CLI, porque a CLI em
lote (quality_check_multiple) aborta o processamento inteiro no primeiro
arquivo que gera uma excecão não tratada -- e isso acontece sistematicamente
para cenários do nível FUNCIONAL, cujo campo `SimDateTime` é uma string
vazia por design (parâmetro simbólico, sem valor numérico/data real). Rodar
arquivo a arquivo com try/except isola essas falhas sem perder o restante do
lote.

Uso:
  python3 09_checar_qualidade_openscenario.py [--sqc-repo /caminho/para/scenario_quality_checker]

Saída:
  ../reports/tabelas_artigo/sqc_detalhado.csv   -- uma linha por arquivo .xosc
  ../reports/tabelas_artigo/sqc_resumo.csv/.tex -- agregado por nível × categoria
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).parent
OUT_DIR = BASE_DIR.parent / "reports" / "tabelas_artigo"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SQC_REPO_DEFAULT = Path("/tmp/scenario_quality_checker")

FILENAME_RE = re.compile(
    r"^SC(?P<rank>\d+)_(?P<categoria>criticos|cauda_longa)_(?P<evento>[a-z0-9_-]+?)_"
    r"(?P<role>causador|vitima|espectador)_"
    r"(?P<nivel>funcional|logico|concreto)(?:_(?P<inst>\d+))?\.xosc$"
)


def iter_xosc_files():
    for nivel_dir in ("funcional", "logico", "concreto"):
        d = BASE_DIR / "openscenario_1.0" / nivel_dir
        yield from sorted(d.glob("*.xosc"))


def checar_arquivo(FileQualityChecker, path: Path, schema_path: Path) -> dict:
    m = FILENAME_RE.match(path.name)
    info = m.groupdict() if m else {"rank": None, "categoria": None, "evento": None, "role": None, "nivel": None}

    linha = {
        "arquivo": path.name,
        "nivel": info["nivel"],
        "categoria": info["categoria"],
        "evento": info["evento"],
        "papel": info["role"],
        "xml_loadable": None,
        "xsd_valid": None,
        "n_file_errors": None,
        "n_dynamic_errors": None,
        "n_position_warnings": None,
        "excecao": "",
    }

    try:
        fqc = FileQualityChecker(str(path), str(schema_path))
        linha["xml_loadable"] = fqc.xml_loadable
        linha["xsd_valid"] = fqc.xsd_valid
        if fqc.xsd_valid and fqc.scenario is not None:
            linha["n_file_errors"] = sum(len(g) for g in fqc.file_errors)
            linha["n_dynamic_errors"] = sum(len(g) for g in (fqc.dynamic_errors or ([], [], [], [])))
            linha["n_position_warnings"] = len(fqc.position_resolution_warnings)
    except Exception as e:  # noqa: BLE001 -- isolar falhas por arquivo é o objetivo aqui
        linha["excecao"] = f"{type(e).__name__}: {e}"

    return linha


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqc-repo", type=Path, default=SQC_REPO_DEFAULT)
    args = ap.parse_args()

    sys.path.insert(0, str(args.sqc_repo))
    try:
        from quality_checker.quality_checker import FileQualityChecker
    except ImportError:
        print(f"ERRO: não foi possível importar quality_checker de {args.sqc_repo}. "
              f"Clone https://github.com/ika-rwth-aachen/scenario_quality_checker e "
              f"instale as dependências (requirements.txt) antes de rodar este script.")
        sys.exit(1)

    schema_path = args.sqc_repo / "schemas"
    arquivos = list(iter_xosc_files())
    print(f"Checando {len(arquivos)} arquivos .xosc...")

    linhas = []
    for i, path in enumerate(arquivos, 1):
        linhas.append(checar_arquivo(FileQualityChecker, path, schema_path))
        if i % 200 == 0:
            print(f"  {i}/{len(arquivos)}...")

    detalhado = pd.DataFrame(linhas)
    detalhado.to_csv(OUT_DIR / "sqc_detalhado.csv", index=False)
    print(f"Tabela salva: reports/tabelas_artigo/sqc_detalhado.csv ({len(detalhado)} linhas)")

    resumo = gerar_resumo(detalhado)
    resumo.to_csv(OUT_DIR / "sqc_resumo.csv", index=False)
    latex = to_latex_resumo(resumo)
    (OUT_DIR / "sqc_resumo.tex").write_text(latex, encoding="utf-8")
    print(f"Tabela salva: reports/tabelas_artigo/sqc_resumo.csv + .tex ({len(resumo)} linhas)")

    print("\n=== Resumo ===")
    print(resumo.to_string(index=False))


def gerar_resumo(detalhado: pd.DataFrame) -> pd.DataFrame:
    linhas = []
    for (nivel, categoria), sub in detalhado.groupby(["nivel", "categoria"]):
        n = len(sub)
        n_excecao = (sub["excecao"] != "").sum()
        avaliados = sub[sub["excecao"] == ""]
        n_xsd_valido = (avaliados["xsd_valid"] == True).sum()  # noqa: E712
        n_xsd_invalido = (avaliados["xsd_valid"] == False).sum()  # noqa: E712
        com_file_err = (avaliados["n_file_errors"].fillna(0) > 0).sum()
        com_dyn_err = (avaliados["n_dynamic_errors"].fillna(0) > 0).sum()
        linhas.append({
            "nivel": nivel,
            "categoria": categoria,
            "n_arquivos": n,
            "n_nao_avaliavel": n_excecao,
            "n_xsd_valido": n_xsd_valido,
            "n_xsd_invalido": n_xsd_invalido,
            "n_com_erro_arquivo": com_file_err,
            "n_com_erro_dinamico": com_dyn_err,
            "n_com_aviso_posicao": int((avaliados["n_position_warnings"].fillna(0) > 0).sum()),
        })
    return pd.DataFrame(linhas).sort_values(["nivel", "categoria"]).reset_index(drop=True)


def to_latex_resumo(resumo: pd.DataFrame) -> str:
    lines = [
        r"\begin{table}[!ht]",
        r"\centering",
        r"\caption{Checagem de qualidade dos cenários OpenSCENARIO 1.0 gerados, via scenario\_quality\_checker (ika-rwth-aachen).}",
        r"\label{tab:sqc_resumo}",
        r"\scriptsize",
        r"\begin{tabularx}{\textwidth}{l l r r r r r r r}",
        r"\toprule",
        r"\textbf{Nível} & \textbf{Categoria} & \textbf{Arquivos} & \textbf{Não avaliável} & "
        r"\textbf{XSD válido} & \textbf{XSD inválido} & \textbf{c/ erro de arquivo} & \textbf{c/ erro dinâmico} & "
        r"\textbf{c/ aviso posição} \\",
        r"\midrule",
    ]
    for _, row in resumo.iterrows():
        categoria = str(row["categoria"]).replace("_", r"\_")
        lines.append(
            f"{row['nivel']} & {categoria} & {row['n_arquivos']} & {row['n_nao_avaliavel']} & "
            f"{row['n_xsd_valido']} & {row['n_xsd_invalido']} & {row['n_com_erro_arquivo']} & "
            f"{row['n_com_erro_dinamico']} & {row['n_com_aviso_posicao']} \\\\"
        )
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
