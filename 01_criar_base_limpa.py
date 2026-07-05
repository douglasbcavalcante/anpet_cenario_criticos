"""
Detect and catalogue anomalous records in the PRF accident database, then
create a validated VIEW `acidentes_validos` used by all subsequent analyses.

Anomaly types detected:
  1. Chronological inversions  — consequence event (Tombamento/Capotamento/Incêndio)
                                 registered as order-1 when a collision follows as order-2+
  2. Single-vehicle collisions — collision type registered with ≤1 vehicle
  3. Redundant duplicates       — same event type in consecutive sequence positions
"""

import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from db import run_query, execute_sql, get_engine

REPORTS_DIR = Path(__file__).parent / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

# ── SQL: anomaly detection ──────────────────────────────────────────────────

_INVERSOES_SQL = """
SELECT DISTINCT at1.acidente_id,
       'inversao_cronologica' AS tipo_anomalia
FROM   acidente_tipo at1
JOIN   tipos_acidente ta1 ON at1.tipo_id = ta1.id
JOIN   acidente_tipo at2
       ON  at1.acidente_id = at2.acidente_id
       AND at2.ordem_tipo_acidente > at1.ordem_tipo_acidente
JOIN   tipos_acidente ta2 ON at2.tipo_id = ta2.id
WHERE  at1.ordem_tipo_acidente = 1
  AND  ta1.nome IN ('Tombamento', 'Capotamento', 'Incêndio', 'Derramamento de carga')
  AND  ta2.nome LIKE 'Colisão%%'
"""

_VEICULO_UNICO_SQL = """
SELECT DISTINCT a.id AS acidente_id,
       'colisao_veiculo_unico' AS tipo_anomalia
FROM   acidentes a
JOIN   acidente_tipo at ON a.id = at.acidente_id
JOIN   tipos_acidente ta ON at.tipo_id = ta.id
WHERE  ta.nome IN (
         'Colisão traseira', 'Colisão transversal', 'Colisão frontal',
         'Colisão lateral', 'Colisão lateral mesmo sentido',
         'Colisão lateral sentido oposto'
       )
  AND  (
         SELECT COUNT(DISTINCT v.id)
         FROM   veiculos v
         WHERE  v.acidente_id = a.id
       ) <= 1
"""

_DUPLICATAS_SQL = """
SELECT DISTINCT at1.acidente_id,
       'evento_duplicado' AS tipo_anomalia
FROM   acidente_tipo at1
JOIN   acidente_tipo at2
       ON  at1.acidente_id = at2.acidente_id
       AND at1.tipo_id     = at2.tipo_id
       AND at1.ordem_tipo_acidente + 1 = at2.ordem_tipo_acidente
"""

_TOTAL_SQL = "SELECT COUNT(*) FROM acidentes"


def detect_anomalies() -> pd.DataFrame:
    print("Detectando anomalias…")
    dfs = []
    for label, sql in [
        ("Inversões cronológicas", _INVERSOES_SQL),
        ("Colisões veículo único", _VEICULO_UNICO_SQL),
        ("Eventos duplicados", _DUPLICATAS_SQL),
    ]:
        df = run_query(sql)
        print(f"  {label}: {len(df):,}")
        dfs.append(df)
    return pd.concat(dfs).drop_duplicates(subset=["acidente_id"])


def create_anomaly_table(anomalias: pd.DataFrame):
    print("Criando tabela anomalias_prf…")
    execute_sql("DROP TABLE IF EXISTS anomalias_prf")
    execute_sql("""
        CREATE TABLE anomalias_prf (
            acidente_id   INTEGER PRIMARY KEY,
            tipo_anomalia VARCHAR(50)
        )
    """)
    engine = get_engine()
    anomalias.to_sql("anomalias_prf", engine, if_exists="append", index=False,
                     method="multi", chunksize=5000)
    print(f"  {len(anomalias):,} registros inseridos.")


def create_clean_view():
    print("Criando view acidentes_validos…")
    execute_sql("""
        CREATE OR REPLACE VIEW acidentes_validos AS
        SELECT a.*
        FROM   acidentes a
        WHERE  a.id NOT IN (SELECT acidente_id FROM anomalias_prf)
    """)
    n_clean = run_query("SELECT COUNT(*) AS n FROM acidentes_validos").iloc[0]["n"]
    print(f"  Acidentes válidos: {n_clean:,}")
    return int(n_clean)


def build_report(anomalias: pd.DataFrame, n_total: int, n_clean: int):
    counts = anomalias["tipo_anomalia"].value_counts()
    n_anomalias = len(anomalias)
    pct = n_anomalias / n_total * 100

    lines = [
        "# Base de Dados Limpa — Relatório de Validação",
        "",
        "## Resumo",
        "",
        f"| Item | Valor |",
        f"|---|---|",
        f"| Total de acidentes (bruto) | {n_total:,} |",
        f"| Acidentes com anomalia | {n_anomalias:,} ({pct:.2f}%) |",
        f"| **Acidentes válidos** | **{n_clean:,}** |",
        "",
        "## Anomalias por Tipo",
        "",
        "| Tipo | Acidentes | % do total |",
        "|---|---|---|",
    ]
    for tipo, n in counts.items():
        lines.append(f"| {tipo} | {n:,} | {n/n_total*100:.2f}% |")

    lines += [
        "",
        "## Definição das Anomalias",
        "",
        "### 1. Inversão Cronológica",
        "Acidentes onde um evento de **consequência** (Tombamento, Capotamento, Incêndio, "
        "Derramamento de carga) aparece como `ordem_tipo_acidente = 1` e uma Colisão aparece "
        "em ordem superior. Fisicamente, a colisão deveria ser o gatilho do tombamento/capotamento.",
        "",
        "### 2. Colisão com Veículo Único",
        "Registros de colisão interveicular (`Colisão traseira`, `frontal`, `transversal`, "
        "`lateral`) com apenas 1 veículo cadastrado. Uma colisão entre veículos exige no mínimo 2.",
        "",
        "### 3. Evento Duplicado Consecutivo",
        "Mesmo tipo de evento registrado em posições consecutivas de `ordem_tipo_acidente` "
        "(ex: `Colisão traseira → Colisão traseira`). Indica redundância de preenchimento do BO.",
        "",
        "## View Criada",
        "",
        "```sql",
        "CREATE OR REPLACE VIEW acidentes_validos AS",
        "SELECT a.* FROM acidentes a",
        "WHERE  a.id NOT IN (SELECT acidente_id FROM anomalias_prf);",
        "```",
        "",
        "Todos os scripts de análise devem referenciar `acidentes_validos` como fonte canônica.",
    ]

    report_path = REPORTS_DIR / "RELATORIO_BASE_LIMPA.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Relatório salvo em {report_path}")


def main():
    n_total = int(run_query(_TOTAL_SQL).iloc[0, 0])
    print(f"Total de acidentes na base: {n_total:,}")

    anomalias = detect_anomalies()
    create_anomaly_table(anomalias)
    n_clean = create_clean_view()
    build_report(anomalias, n_total, n_clean)
    print("Concluído.")


if __name__ == "__main__":
    main()
