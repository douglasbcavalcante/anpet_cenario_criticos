#!/usr/bin/env python3
"""
Cenários Concretos (Nível 3 — Executável)
==========================================
Amostra N_INSTANCES instâncias concretas por cenário lógico via Latin Hypercube,
gerando OpenSCENARIO 1.0 (XML) e OpenSCENARIO 2.0 (OSC2 DSL).

Roda para as duas categorias definidas em _selecao.py ("criticos" -- top-N
por FEAF, e "cauda_longa" -- top-N por ICL); ver esse módulo para a
justificativa de cada uma. Também gera CRITICIDADE_CENARIOS.md, cobrindo
as duas categorias.

Saída:
  cenarios/openscenario_1.0/concreto/SC{rank:03d}_{categoria}_{evento}_{papel}_concreto_{i:02d}.xosc
  cenarios/openscenario_2.0/concreto/SC{rank:03d}_{categoria}_{evento}_{papel}_concreto_{i:02d}.osc
  cenarios/CRITICIDADE_CENARIOS.md
"""
import sys
from pathlib import Path
from datetime import date

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from _xosc_builder import (
    slug, parse_odd, build_xosc_v10, criticidade,
    WEATHER_PARAMS, LIGHTING_NOMINAL, LIGHTING_RANGES,
    SPEED_KMH, TRIGGER_DIST, LCDUR, NPC_START_S
)
from _osc2_builder import build_osc2_concrete
from _role_templates import ROLES
from _selecao import CATEGORIAS, carregar_categoria

BASE_DIR    = Path(__file__).parent
REPORTS_DIR = BASE_DIR.parent / "reports"
OUT_V10     = BASE_DIR / "openscenario_1.0" / "concreto"
OUT_V20     = BASE_DIR / "openscenario_2.0" / "concreto"
OUT_V10.mkdir(parents=True, exist_ok=True)
OUT_V20.mkdir(parents=True, exist_ok=True)

TODAY       = date.today().isoformat() + "T00:00:00"
TODAY_LABEL = date.today().isoformat()
N_INSTANCES = 5
BASE_SEED   = 20260630
# Deslocamento de seed por categoria, para que "criticos" rank=N e
# "cauda_longa" rank=N (duas células distintas) nunca amostrem com o mesmo
# gerador de números aleatórios, mesmo compartilhando o mesmo rank local.
CATEGORIA_SEED_OFFSET = {"criticos": 0, "cauda_longa": 500_000}

CRIT_EMOJI = {"Crítico": "🔴", "Alto": "🟠", "Médio": "🟡", "Baixo": "🟢"}


def _ms(kmh: float) -> float:
    return kmh / 3.6


def lhs_sample(rng: np.random.Generator, lo: float, hi: float, i: int, n: int) -> float:
    if lo == hi:
        return lo
    step = (hi - lo) / n
    return round(lo + step * i + rng.uniform(0, step), 4)


def sample_params(row: dict, instance_idx: int, rank: int, categoria: str, role: str = "causador") -> dict:
    evento = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])

    seed = BASE_SEED + CATEGORIA_SEED_OFFSET[categoria] + rank * 100 + instance_idx
    rng  = np.random.default_rng(seed)
    n    = N_INSTANCES

    s_min, s_max, _ = SPEED_KMH.get(geo, SPEED_KMH["Outro"])
    ego_ms = lhs_sample(rng, _ms(s_min), _ms(s_max), instance_idx, n)
    npc_ratio = 0.85 if evento == "Colisão Traseira" else 1.0
    npc_ms = lhs_sample(rng, _ms(s_min * 0.70), _ms(s_max * npc_ratio), instance_idx, n)
    npc2_ms = lhs_sample(rng, _ms(s_min * 0.70), _ms(s_max * npc_ratio), instance_idx, n)

    ns_min, ns_max, _ = NPC_START_S.get(evento, NPC_START_S["Outro"])
    npc_s = lhs_sample(rng, ns_min, ns_max, instance_idx, n)
    safe_gap = lhs_sample(rng, 15.0, 40.0, instance_idx, n)

    td_min, td_max, _ = TRIGGER_DIST.get(evento, TRIGGER_DIST["Outro"])
    trig_d = lhs_sample(rng, td_min, td_max, instance_idx, n)

    lcd_min, lcd_max, _ = LCDUR.get(geo, LCDUR["Outro"])
    lc_dur = lhs_sample(rng, lcd_min, lcd_max, instance_idx, n)

    decel      = lhs_sample(rng, 3.0, 9.0, instance_idx, n)
    desvio_t   = lhs_sample(rng, 3.0, 10.0, instance_idx, n)
    lane_offs  = lhs_sample(rng, 2.5, 6.0, instance_idx, n)
    ego_max_ms = lhs_sample(rng, ego_ms, _ms(s_max * 1.40), instance_idx, n)
    acel_rate  = lhs_sample(rng, 1.0, 4.0, instance_idx, n)
    ped_spd    = lhs_sample(rng, 0.8, 1.8, instance_idx, n)

    li_i_min, li_i_max, li_e_min, li_e_max = LIGHTING_RANGES.get(luz, LIGHTING_RANGES["Outro"])
    sun_i = lhs_sample(rng, li_i_min, li_i_max, instance_idx, n)
    sun_e = lhs_sample(rng, li_e_min, li_e_max, instance_idx, n)
    _, _, _, sim_dt = LIGHTING_NOMINAL.get(luz, LIGHTING_NOMINAL["Outro"])

    wp   = WEATHER_PARAMS.get(clima, WEATHER_PARAMS["Outro"])
    fog  = lhs_sample(rng, wp[6], wp[7], instance_idx, n)
    prec = lhs_sample(rng, wp[3], wp[4], instance_idx, n)
    fric = lhs_sample(rng, wp[9], wp[10], instance_idx, n)

    params = {
        "ego_speed":        f"{ego_ms:.3f}",
        "npc_speed":        f"{npc_ms:.3f}",
        "npc_start":        f"{max(npc_s, 1.0):.1f}",
        "npc1_start":       f"{max(npc_s, 1.0):.1f}",
        "trigger_dist":     f"{max(trig_d, 1.0):.1f}",
        "lc_dur":           f"{lc_dur:.2f}",
        "decel":            f"{decel:.2f}",
        "desvio_time":      f"{desvio_t:.2f}",
        "lane_offset":      f"{lane_offs:.2f}",
        "ego_max_speed":    f"{ego_max_ms:.3f}",
        "acel_rate":        f"{acel_rate:.2f}",
        "ped_speed":        f"{ped_spd:.2f}",
        "sun_intensity":    f"{max(0.0, sun_i):.3f}",
        "sun_elevation":    f"{sun_e:.2f}",
        "fog_range":        f"{max(fog, 5.0):.1f}",
        "precip_intensity": f"{max(0.0, prec):.3f}",
        "friction":         f"{fric:.3f}",
        "sim_datetime":     sim_dt,
        "sim_duration":     "30",
    }
    if role == "espectador":
        params["npc1_speed"] = f"{npc_ms:.3f}"
        params["npc2_speed"] = f"{npc2_ms:.3f}"
        params["safe_gap"] = f"{max(safe_gap, 5.0):.1f}"
    return params


def concrete_param_decls(row: dict, params: dict, role: str = "causador") -> str:
    extra = ""
    if role == "espectador":
        extra = f"""
    <!-- Papel "espectador": 2º NPC e distância de observação segura -->
    <ParameterDeclaration name="Npc2InitSpeed"        parameterType="double"  value="{params.get('npc2_speed', params['npc_speed'])}"/>
    <ParameterDeclaration name="SafeGapDistance"      parameterType="double"  value="{params.get('safe_gap', '25.0')}"/>"""
    return f"""\
  <ParameterDeclarations>
    <!-- Instância concreta — valores amostrados por Latin Hypercube -->
    <ParameterDeclaration name="EgoInitSpeed"       parameterType="double"  value="{params['ego_speed']}"/>
    <ParameterDeclaration name="NpcInitSpeed"        parameterType="double"  value="{params['npc_speed']}"/>
    <ParameterDeclaration name="NpcStartS"           parameterType="double"  value="{params['npc_start']}"/>{extra}
    <ParameterDeclaration name="TriggerDistance"     parameterType="double"  value="{params['trigger_dist']}"/>
    <ParameterDeclaration name="LaneChangeDuration"  parameterType="double"  value="{params['lc_dur']}"/>
    <ParameterDeclaration name="DecelRate"           parameterType="double"  value="{params['decel']}"/>
    <ParameterDeclaration name="DesvioStartTime"     parameterType="double"  value="{params['desvio_time']}"/>
    <ParameterDeclaration name="LaneOffset"          parameterType="double"  value="{params['lane_offset']}"/>
    <ParameterDeclaration name="EgoMaxSpeed"         parameterType="double"  value="{params['ego_max_speed']}"/>
    <ParameterDeclaration name="AcelRate"            parameterType="double"  value="{params['acel_rate']}"/>
    <ParameterDeclaration name="PedSpeed"            parameterType="double"  value="{params['ped_speed']}"/>
    <ParameterDeclaration name="SunIntensity"        parameterType="double"  value="{params['sun_intensity']}"/>
    <ParameterDeclaration name="SunElevation"        parameterType="double"  value="{params['sun_elevation']}"/>
    <ParameterDeclaration name="SimDateTime"         parameterType="string"  value="{params['sim_datetime']}"/>
    <ParameterDeclaration name="FogVisualRange"      parameterType="double"  value="{params['fog_range']}"/>
    <ParameterDeclaration name="PrecipIntensity"     parameterType="double"  value="{params['precip_intensity']}"/>
    <ParameterDeclaration name="RoadFriction"        parameterType="double"  value="{params['friction']}"/>
    <ParameterDeclaration name="SimDuration"         parameterType="double"  value="{params['sim_duration']}"/>
    <ParameterDeclaration name="PedStartX"           parameterType="double"  value="200.0"/>
    <ParameterDeclaration name="PedStartY"           parameterType="double"  value="3.5"/>
  </ParameterDeclarations>"""


# ── Criticality report ─────────────────────────────────────────────────────────

CRIT_THRESHOLDS = """
| Nível | Limite inferior de Wilson (95%) — P(acidente fatal) |
|---|---|
| 🔴 **Crítico** | ≥ 30% |
| 🟠 **Alto**    | ≥ 15% |
| 🟡 **Médio**   | ≥ 5%  |
| 🟢 **Baixo**   | < 5%  |
"""


def bar(value: float, max_value: float, width: int = 20) -> str:
    filled = round(value / max_value * width) if max_value > 0 else 0
    return "█" * filled + "░" * (width - filled)


SCORE_COL   = {"criticos": "score_av", "cauda_longa": "score_cauda_longa"}
SCORE_LABEL = {"criticos": "FEAF", "cauda_longa": "ICL"}


def _secao_categoria(categoria: str, df: pd.DataFrame) -> list[str]:
    """Monta as seções 'Tabela de Cenários', 'Comparativo Visual' e
    'Detalhamento por Nível de Criticidade' para uma única categoria."""
    score_col   = SCORE_COL[categoria]
    score_label = SCORE_LABEL[categoria]
    max_score   = df[score_col].max()
    by_crit     = {"Crítico": [], "Alto": [], "Médio": [], "Baixo": []}

    lines = [
        f"## {CATEGORIAS[categoria]['descricao']} (categoria `{categoria}`)",
        "",
        f"### Tabela de Cenários — ranqueados por {score_label}",
        "",
        f"| Rank | Crit. | Evento | ODD | Modal | Acidentes | Óbitos | Taxa fatal | Wilson (95%) | {score_label} |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]

    for row in df.to_dict("records"):
        rank   = row["rank"]
        taxa   = row.get("taxa_obito_pct", 0)
        wilson = float(row.get("wilson_lower", 0) or 0)
        crit   = criticidade(wilson * 100)
        em     = CRIT_EMOJI[crit]
        by_crit[crit].append(row)
        lines.append(
            f"| {rank} | {em} {crit} | {row['nivel1_evento']} | {row['nivel2_odd']} "
            f"| {row['nivel3_modal']} | {int(row.get('n_acidentes', 0)):,} "
            f"| {int(row.get('n_obitos', 0)):,} | {taxa:.1f}% | {wilson*100:.1f}% "
            f"| {row.get(score_col, 0):,.4g} |"
        )

    lines += ["", f"### {score_label} — Comparativo Visual", "", "```"]
    for row in df.to_dict("records"):
        rank   = row["rank"]
        wilson = float(row.get("wilson_lower", 0) or 0)
        crit   = criticidade(wilson * 100)
        sc     = row.get(score_col, 0)
        b      = bar(sc, max_score, 26)
        evt    = row["nivel1_evento"][:22].ljust(22)
        lines.append(f"SC{rank:03d} {CRIT_EMOJI[crit]} {evt} {b} {sc:>10,.4g}")
    lines.append("```")

    lines += ["", "### Detalhamento por Nível de Criticidade", ""]
    for label in ["Crítico", "Alto", "Médio", "Baixo"]:
        items = by_crit[label]
        lines.append(f"#### {CRIT_EMOJI[label]} {label} — {len(items)} cenário(s)")
        lines.append("")
        if not items:
            lines += ["_Nenhum cenário neste nível._", ""]
            continue
        for row in items:
            rank   = row["rank"]
            taxa   = row.get("taxa_obito_pct", 0)
            wilson = float(row.get("wilson_lower", 0) or 0)
            lines += [
                f"**SC{rank:03d}_{categoria} — {row['nivel1_evento']}**  ",
                f"ODD: `{row['nivel2_odd']}` | Modal: `{row['nivel3_modal']}`  ",
                f"Acidentes: {int(row.get('n_acidentes', 0)):,} | Óbitos: {int(row.get('n_obitos', 0)):,} | Taxa: {taxa:.1f}% | Wilson (95%): {wilson*100:.1f}%  ",
                f"{score_label}: {row.get(score_col, 0):,.4g} | ADAS: {row.get('adas_functions', '—')}",
                "",
            ]

    return lines


def generate_criticality_report(dfs: dict) -> None:
    """dfs: {"criticos": DataFrame, "cauda_longa": DataFrame}, cada uma já
    com `n` linhas (N_POR_CATEGORIA) e a coluna `rank` (1..n)."""
    n_por_categoria = len(next(iter(dfs.values())))
    n_categorias    = len(dfs)
    papeis          = len(ROLES)

    lines = [
        "# Criticidade dos Cenários — Pipeline PRF AV/CAV",
        "",
        f"> **Data de geração:** {TODAY_LABEL}  ",
        f"> **Fonte:** `taxonomia_completa.csv` — {n_categorias} categorias "
        f"× top {n_por_categoria} cenários cada (ver `_selecao.py`)  ",
        f"> **Formatos gerados:** OpenSCENARIO 1.0 (`.xosc`) e OpenSCENARIO 2.0 (`.osc`)  ",
        f"> **Instâncias concretas:** {N_INSTANCES} por cenário lógico  ",
        "",
        "---",
        "",
        "## 1. Critérios de Classificação",
        "",
        CRIT_THRESHOLDS,
        "",
        "---",
        "",
        "## 2. Cenários por Categoria",
        "",
    ]

    for categoria, df in dfs.items():
        lines += _secao_categoria(categoria, df)
        lines += ["", "---", ""]

    total_funcional_logico = n_por_categoria * papeis  # por categoria, por nível
    total_concreto          = n_por_categoria * papeis * N_INSTANCES  # por categoria
    lines += [
        "## 3. Estrutura de Arquivos Gerados",
        "",
        "```",
        "cenarios/",
        "├── openscenario_1.0/",
        f"│   ├── funcional/   # {total_funcional_logico * n_categorias} arquivos .xosc  "
        f"({n_categorias} categorias × {n_por_categoria} cenários × {papeis} papéis, simbólicos)",
        f"│   ├── logico/      # {total_funcional_logico * n_categorias} arquivos .xosc  "
        f"(idem, nominais + intervalos)",
        f"│   └── concreto/    # {total_concreto * n_categorias} arquivos .xosc "
        f"({n_categorias} categorias × {n_por_categoria} × {papeis} papéis × {N_INSTANCES} instâncias LHS)",
        "└── openscenario_2.0/",
        f"    ├── funcional/   # {total_funcional_logico * n_categorias} arquivos .osc  (abstract scenario DSL)",
        f"    ├── logico/      # {total_funcional_logico * n_categorias} arquivos .osc  (keep + ranges DSL)",
        f"    └── concreto/    # {total_concreto * n_categorias} arquivos .osc (valores específicos DSL)",
        "```",
        "",
        "Nomenclatura: `SC{rank:03d}_{categoria}_{evento}_{papel}_{nivel}[_concreto_{i:02d}].osc`, ",
        "onde `categoria` ∈ {criticos, cauda_longa} (ver `_selecao.py`), `rank` é a posição "
        "(1.." + str(n_por_categoria) + ") dentro da categoria, e `papel` ∈ {causador, vitima, "
        "espectador} — ver `_role_templates.py` para a tabela de decisão evento×papel (quem "
        "executa a manobra de risco em cada um).",
        "",
        "**OpenSCENARIO 1.0** — Formato XML, compatível com esmini, CARLA ScenarioRunner,",
        "IPG CarMaker, dSPACE AURELION e ferramentas ASAM 1.x.",
        "",
        "**OpenSCENARIO 2.0** — Formato DSL (OSC2), compatível com ASAM OSC2 toolchains,",
        "Foretellix Foretify, AVL SCENARIO e simuladores com suporte a OSC2.",
    ]

    out = BASE_DIR / "CRITICIDADE_CENARIOS.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Relatório: {out}")


# ── Main ───────────────────────────────────────────────────────────────────────

def gerar_categoria(csv_path: Path, categoria: str) -> tuple[int, pd.DataFrame]:
    df    = carregar_categoria(csv_path, categoria)
    total = len(df) * len(ROLES) * N_INSTANCES
    print(f"\n=== Categoria: {categoria} -- {CATEGORIAS[categoria]['descricao']} ===")
    print(f"Gerando {total} cenários concretos ({len(ROLES)} papéis × {N_INSTANCES} instâncias/cenário, "
          f"v1.0 + v2.0) em:\n  {OUT_V10}\n  {OUT_V20}\n")

    for row in df.to_dict("records"):
        rank     = row["rank"]
        evt_slug = slug(row["nivel1_evento"])
        wilson   = float(row.get("wilson_lower", 0) or 0)
        crit     = criticidade(wilson * 100)
        print(f"  [{rank:02d}] {CRIT_EMOJI[crit]} {row['nivel1_evento']} — {row['nivel2_odd']}")

        for role in ROLES:
            for i in range(1, N_INSTANCES + 1):
                params      = sample_params(row, i - 1, rank, categoria, role=role)
                param_decls = concrete_param_decls(row, params, role=role)

                # OpenSCENARIO 1.0 XML
                xml_v10 = build_xosc_v10(rank, row, param_decls, params, TODAY, role=role)
                fname10 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_concreto_{i:02d}.xosc"
                (OUT_V10 / fname10).write_text(xml_v10, encoding="utf-8")

                # OpenSCENARIO 2.0 OSC2
                osc2    = build_osc2_concrete(rank, row, params, i, TODAY, role=role)
                fname20 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_concreto_{i:02d}.osc"
                (OUT_V20 / fname20).write_text(osc2, encoding="utf-8")

                ego_kmh = float(params["ego_speed"]) * 3.6
                print(f"        [{role}/{i}] v={ego_kmh:.1f}km/h μ={params['friction']} "
                      f"vis={params['fog_range']}m → .xosc + .osc")

        print()

    return total, df


def main():
    csv_path = REPORTS_DIR / "taxonomia_completa.csv"
    if not csv_path.exists():
        print("ERRO: execute 03_taxonomia_av.py antes deste script.")
        return

    total_geral = 0
    dfs = {}
    for categoria in CATEGORIAS:
        total, df = gerar_categoria(csv_path, categoria)
        total_geral += total
        dfs[categoria] = df

    print("Gerando relatório de criticidade…")
    generate_criticality_report(dfs)
    print(f"\nConcluído: {total_geral} cenários × 2 formatos = {total_geral*2} arquivos "
          f"({len(CATEGORIAS)} categorias) + relatório.")


if __name__ == "__main__":
    main()
