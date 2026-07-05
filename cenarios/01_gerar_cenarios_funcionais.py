#!/usr/bin/env python3
"""
Cenários Funcionais (Nível 1 — Abstrato)
=========================================
Gera OpenSCENARIO 1.0 (XML) e OpenSCENARIO 2.0 (OSC2 DSL) com parâmetros
simbólicos / sem valores numéricos — descreve O QUE acontece, não como.

Roda para as duas categorias definidas em _selecao.py ("criticos" -- top-N
por FEAF, e "cauda_longa" -- top-N por ICL); ver esse módulo para a
justificativa de cada uma.

Saída:
  cenarios/openscenario_1.0/funcional/SC{rank:03d}_{categoria}_{evento}_{papel}_funcional.xosc
  cenarios/openscenario_2.0/funcional/SC{rank:03d}_{categoria}_{evento}_{papel}_funcional.osc
"""
import sys
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent))
from _xosc_builder import (
    slug, parse_odd, build_xosc_v10,
    WEATHER_PARAMS, LIGHTING_NOMINAL, GEO_MAP,
    TRIGGER_DIST, LCDUR, SPEED_KMH, NPC_START_S
)
from _osc2_builder import build_osc2_functional
from _role_templates import ROLES
from _selecao import CATEGORIAS, carregar_categoria

BASE_DIR    = Path(__file__).parent
REPORTS_DIR = BASE_DIR.parent / "reports"
OUT_V10     = BASE_DIR / "openscenario_1.0" / "funcional"
OUT_V20     = BASE_DIR / "openscenario_2.0" / "funcional"
OUT_V10.mkdir(parents=True, exist_ok=True)
OUT_V20.mkdir(parents=True, exist_ok=True)

TODAY = date.today().isoformat() + "T00:00:00"


def functional_param_decls(row: dict, role: str) -> str:
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    wp = WEATHER_PARAMS.get(clima, WEATHER_PARAMS["Outro"])
    precip_type = wp[1]

    extra = ""
    if role == "espectador":
        extra = """
    <!-- ── Papel "espectador": 2º NPC e distância de observação segura ──────── -->
    <ParameterDeclaration name="Npc2InitSpeed"       parameterType="double"  value="0"/>
    <ParameterDeclaration name="SafeGapDistance"     parameterType="double"  value="0"/>"""

    return f"""\
  <ParameterDeclarations>
    <!-- ── Velocidades (m/s) — valores resolvidos no nível Concreto ─────────── -->
    <ParameterDeclaration name="EgoInitSpeed"       parameterType="double"  value="0"/>
    <ParameterDeclaration name="NpcInitSpeed"        parameterType="double"  value="0"/>
    <!-- ── Posição inicial do NPC (m ao longo da via) ──────────────────────── -->
    <ParameterDeclaration name="NpcStartS"           parameterType="double"  value="0"/>
    <!-- ── Condições de gatilho ─────────────────────────────────────────────── -->
    <ParameterDeclaration name="TriggerDistance"     parameterType="double"  value="0"/>
    <ParameterDeclaration name="LaneChangeDuration"  parameterType="double"  value="0"/>
    <ParameterDeclaration name="DecelRate"           parameterType="double"  value="0"/>
    <ParameterDeclaration name="DesvioStartTime"     parameterType="double"  value="0"/>
    <ParameterDeclaration name="LaneOffset"          parameterType="double"  value="0"/>
    <ParameterDeclaration name="EgoMaxSpeed"         parameterType="double"  value="0"/>
    <ParameterDeclaration name="AcelRate"            parameterType="double"  value="0"/>
    <ParameterDeclaration name="PedSpeed"            parameterType="double"  value="0"/>
    <!-- ── Ambiente: Iluminação ({luz}) ─────────────────────────────────────── -->
    <ParameterDeclaration name="SunIntensity"        parameterType="double"  value="0"/>
    <ParameterDeclaration name="SunElevation"        parameterType="double"  value="0"/>
    <ParameterDeclaration name="SimDateTime"         parameterType="string"  value=""/>
    <!-- ── Ambiente: Clima ({clima}) | Precipitação: {precip_type} ─────────── -->
    <ParameterDeclaration name="FogVisualRange"      parameterType="double"  value="0"/>
    <ParameterDeclaration name="PrecipIntensity"     parameterType="double"  value="0"/>
    <ParameterDeclaration name="RoadFriction"        parameterType="double"  value="0"/>
    <!-- ── Controle de simulação ─────────────────────────────────────────────── -->
    <ParameterDeclaration name="SimDuration"         parameterType="double"  value="30"/>
    <!-- ── Posição do pedestre (se aplicável) ───────────────────────────────── -->
    <ParameterDeclaration name="PedStartX"           parameterType="double"  value="0"/>
    <ParameterDeclaration name="PedStartY"           parameterType="double"  value="0"/>{extra}
  </ParameterDeclarations>"""


def functional_params(row: dict, role: str) -> dict:
    params = {
        "ego_speed":        "$EgoInitSpeed",
        "npc_speed":        "$NpcInitSpeed",
        "npc_start":        "$NpcStartS",
        "npc1_start":       "$NpcStartS",
        "trigger_dist":     "$TriggerDistance",
        "lc_dur":           "$LaneChangeDuration",
        "decel":            "$DecelRate",
        "desvio_time":      "$DesvioStartTime",
        "lane_offset":      "$LaneOffset",
        "ego_max_speed":    "$EgoMaxSpeed",
        "acel_rate":        "$AcelRate",
        "ped_speed":        "$PedSpeed",
        "sun_intensity":    "$SunIntensity",
        "sun_elevation":    "$SunElevation",
        "fog_range":        "$FogVisualRange",
        "precip_intensity": "$PrecipIntensity",
        "friction":         "$RoadFriction",
        "sim_datetime":     "$SimDateTime",
        "sim_duration":     "$SimDuration",
    }
    if role == "espectador":
        params["npc1_speed"] = "$NpcInitSpeed"
        params["npc2_speed"] = "$Npc2InitSpeed"
        params["safe_gap"] = "$SafeGapDistance"
    return params


def gerar_categoria(csv_path: Path, categoria: str) -> int:
    df = carregar_categoria(csv_path, categoria)
    total = len(df) * len(ROLES)
    print(f"\n=== Categoria: {categoria} -- {CATEGORIAS[categoria]['descricao']} ===")
    print(f"Gerando {total} cenários funcionais ({len(ROLES)} papéis/cenário, v1.0 + v2.0) em:\n"
          f"  {OUT_V10}\n  {OUT_V20}\n")

    for row in df.to_dict("records"):
        rank = row["rank"]
        evt_slug = slug(row["nivel1_evento"])
        print(f"  [{rank:02d}] {row['nivel1_evento']}")
        print(f"        ODD: {row['nivel2_odd']}  |  Modal: {row['nivel3_modal']}")
        print(f"        Acidentes: {int(row.get('n_acidentes', 0)):,}  |  Taxa fatal: {row.get('taxa_obito_pct', 0):.1f}%")

        for role in ROLES:
            param_decls = functional_param_decls(row, role)
            params      = functional_params(row, role)

            # OpenSCENARIO 1.0 XML
            xml_v10 = build_xosc_v10(rank, row, param_decls, params, TODAY, role=role)
            fname10 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_funcional.xosc"
            (OUT_V10 / fname10).write_text(xml_v10, encoding="utf-8")

            # OpenSCENARIO 2.0 OSC2
            osc2    = build_osc2_functional(rank, row, TODAY, role=role)
            fname20 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_funcional.osc"
            (OUT_V20 / fname20).write_text(osc2, encoding="utf-8")

            print(f"        [{role}] → {fname10}  |  {fname20}")
        print()

    return total


def main():
    csv_path = REPORTS_DIR / "taxonomia_completa.csv"
    if not csv_path.exists():
        print("ERRO: execute 03_taxonomia_av.py antes deste script.")
        return

    total_geral = sum(gerar_categoria(csv_path, categoria) for categoria in CATEGORIAS)
    print(f"\nConcluído: {total_geral} cenários × 2 formatos = {total_geral*2} arquivos "
          f"({len(CATEGORIAS)} categorias).")


if __name__ == "__main__":
    main()
