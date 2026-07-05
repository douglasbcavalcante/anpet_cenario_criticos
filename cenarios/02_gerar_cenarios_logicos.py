#!/usr/bin/env python3
"""
Cenários Lógicos (Nível 2 — Paramétrico)
==========================================
Gera OpenSCENARIO 1.0 (XML) e OpenSCENARIO 2.0 (OSC2 DSL) com valores
nominais e intervalos [min, max] para cada parâmetro.

Roda para as duas categorias definidas em _selecao.py ("criticos" -- top-N
por FEAF, e "cauda_longa" -- top-N por ICL); ver esse módulo para a
justificativa de cada uma.

Saída:
  cenarios/openscenario_1.0/logico/SC{rank:03d}_{categoria}_{evento}_{papel}_logico.xosc
  cenarios/openscenario_2.0/logico/SC{rank:03d}_{categoria}_{evento}_{papel}_logico.osc
"""
import sys
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent))
from _xosc_builder import (
    slug, parse_odd, build_xosc_v10,
    WEATHER_PARAMS, LIGHTING_NOMINAL, LIGHTING_RANGES,
    SPEED_KMH, TRIGGER_DIST, LCDUR, NPC_START_S
)
from _osc2_builder import build_osc2_logical
from _role_templates import ROLES
from _selecao import CATEGORIAS, carregar_categoria

BASE_DIR    = Path(__file__).parent
REPORTS_DIR = BASE_DIR.parent / "reports"
OUT_V10     = BASE_DIR / "openscenario_1.0" / "logico"
OUT_V20     = BASE_DIR / "openscenario_2.0" / "logico"
OUT_V10.mkdir(parents=True, exist_ok=True)
OUT_V20.mkdir(parents=True, exist_ok=True)

TODAY = date.today().isoformat() + "T00:00:00"


def _ms(kmh: float) -> float:
    return round(kmh / 3.6, 3)


def logical_param_decls(row: dict, role: str) -> str:
    evento = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])

    s_min, s_max, s_nom = SPEED_KMH.get(geo, SPEED_KMH["Outro"])
    ego_ms = _ms(s_nom)
    ego_min_ms, ego_max_ms = _ms(s_min), _ms(s_max)

    npc_nom = s_nom * 0.85 if evento == "Colisão Traseira" else s_nom
    npc_ms  = _ms(npc_nom)
    npc_min_ms, npc_max_ms = _ms(s_min * 0.7), _ms(s_max)

    td_min, td_max, td_nom = TRIGGER_DIST.get(evento, TRIGGER_DIST["Outro"])
    lcd_min, lcd_max, lcd_nom = LCDUR.get(geo, LCDUR["Outro"])
    npc_s_min, npc_s_max, npc_s_nom = NPC_START_S.get(evento, NPC_START_S["Outro"])

    decel_nom = 5.5 if "Pesado" in row["nivel3_modal"] else 7.0
    decel_min, decel_max = 3.0, 9.0

    ped_nom = 1.2

    li_i_min, li_i_max, li_e_min, li_e_max = LIGHTING_RANGES.get(luz, LIGHTING_RANGES["Outro"])
    li_i_nom, li_e_nom, _, li_dt = LIGHTING_NOMINAL.get(luz, LIGHTING_NOMINAL["Outro"])

    wp = WEATHER_PARAMS.get(clima, WEATHER_PARAMS["Outro"])
    cloud, precip_t = wp[0], wp[1]
    precip_nom, precip_min, precip_max = wp[2], wp[3], wp[4]
    fog_nom,    fog_min,    fog_max    = wp[5], wp[6], wp[7]
    fric_nom,   fric_min,   fric_max  = wp[8], wp[9], wp[10]

    desvio_nom     = 5.0
    lane_offset_nom = 4.0
    ego_max_roll   = _ms(s_nom * 1.25)
    ego_max_roll_max = _ms(s_max * 1.40)
    acel_nom       = 2.0

    return f"""\
  <ParameterDeclarations>

    <!-- ═══ VELOCIDADES (m/s) ════════════════════════════════════════════════
         ODD geometria: {geo}
         Faixa: [{s_min}, {s_max}] km/h = [{ego_min_ms:.2f}, {ego_max_ms:.2f}] m/s  -->
    <ParameterDeclaration name="EgoInitSpeed"       parameterType="double"  value="{ego_ms}"/>
    <!-- range: [{ego_min_ms:.3f}, {ego_max_ms:.3f}] m/s | dist: uniform -->
    <ParameterDeclaration name="NpcInitSpeed"        parameterType="double"  value="{npc_ms:.3f}"/>
    <!-- range: [{npc_min_ms:.3f}, {npc_max_ms:.3f}] m/s | dist: uniform -->

    <!-- ═══ POSIÇÃO INICIAL DO NPC ══════════════════════════════════════════ -->
    <ParameterDeclaration name="NpcStartS"           parameterType="double"  value="{npc_s_nom}"/>
    <!-- range: [{npc_s_min}, {npc_s_max}] m | dist: uniform -->

    <!-- ═══ GATILHO E MANOBRA ═══════════════════════════════════════════════ -->
    <ParameterDeclaration name="TriggerDistance"     parameterType="double"  value="{td_nom}"/>
    <!-- range: [{td_min}, {td_max}] m | dist: uniform -->
    <ParameterDeclaration name="LaneChangeDuration"  parameterType="double"  value="{lcd_nom}"/>
    <!-- range: [{lcd_min}, {lcd_max}] s | dist: uniform -->
    <ParameterDeclaration name="DecelRate"           parameterType="double"  value="{decel_nom}"/>
    <!-- range: [{decel_min}, {decel_max}] m/s² | dist: uniform -->
    <ParameterDeclaration name="DesvioStartTime"     parameterType="double"  value="{desvio_nom}"/>
    <!-- range: [3.0, 10.0] s | dist: uniform -->
    <ParameterDeclaration name="LaneOffset"          parameterType="double"  value="{lane_offset_nom}"/>
    <!-- range: [2.5, 6.0] m | dist: uniform -->
    <ParameterDeclaration name="EgoMaxSpeed"         parameterType="double"  value="{ego_max_roll:.3f}"/>
    <!-- range: [{ego_ms:.3f}, {ego_max_roll_max:.3f}] m/s | dist: uniform -->
    <ParameterDeclaration name="AcelRate"            parameterType="double"  value="{acel_nom}"/>
    <!-- range: [1.0, 4.0] m/s² | dist: uniform -->
    <ParameterDeclaration name="PedSpeed"            parameterType="double"  value="{ped_nom}"/>
    <!-- range: [0.8, 1.8] m/s | dist: uniform -->

    <!-- ═══ ILUMINAÇÃO ═══════════════════════════════════════════════════════
         ODD iluminação: {luz}
         Intensidade: [{li_i_min}, {li_i_max}]  Elevação: [{li_e_min}°, {li_e_max}°]  -->
    <ParameterDeclaration name="SunIntensity"        parameterType="double"  value="{li_i_nom:.3f}"/>
    <!-- range: [{li_i_min}, {li_i_max}] | dist: uniform -->
    <ParameterDeclaration name="SunElevation"        parameterType="double"  value="{li_e_nom:.1f}"/>
    <!-- range: [{li_e_min}, {li_e_max}] degrees | dist: uniform -->
    <ParameterDeclaration name="SimDateTime"         parameterType="string"  value="{li_dt}"/>

    <!-- ═══ CONDIÇÕES CLIMÁTICAS ═════════════════════════════════════════════
         ODD clima: {clima} | Precipitação: {precip_t} | Nuvens: {cloud}  -->
    <ParameterDeclaration name="FogVisualRange"      parameterType="double"  value="{fog_nom:.1f}"/>
    <!-- range: [{fog_min}, {fog_max}] m | dist: uniform -->
    <ParameterDeclaration name="PrecipIntensity"     parameterType="double"  value="{precip_nom:.2f}"/>
    <!-- range: [{precip_min}, {precip_max}] | dist: uniform -->
    <ParameterDeclaration name="RoadFriction"        parameterType="double"  value="{fric_nom:.3f}"/>
    <!-- range: [{fric_min}, {fric_max}] | dist: uniform -->

    <!-- ═══ CONTROLE ══════════════════════════════════════════════════════════ -->
    <ParameterDeclaration name="SimDuration"         parameterType="double"  value="30"/>
    <ParameterDeclaration name="PedStartX"           parameterType="double"  value="200.0"/>
    <ParameterDeclaration name="PedStartY"           parameterType="double"  value="3.5"/>
{"" if role != "espectador" else f'''
    <!-- ═══ PAPEL "ESPECTADOR": 2º NPC E DISTÂNCIA DE OBSERVAÇÃO SEGURA ══════ -->
    <ParameterDeclaration name="Npc2InitSpeed"        parameterType="double"  value="{_ms(npc_nom)}"/>
    <ParameterDeclaration name="SafeGapDistance"      parameterType="double"  value="25.0"/>
    <!-- range: [15.0, 40.0] m | dist: uniform -->'''}
  </ParameterDeclarations>"""


def logical_params(row: dict, role: str) -> dict:
    evento = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])

    s_min, s_max, s_nom = SPEED_KMH.get(geo, SPEED_KMH["Outro"])
    npc_nom = s_nom * 0.85 if evento == "Colisão Traseira" else s_nom

    td_min, td_max, td_nom = TRIGGER_DIST.get(evento, TRIGGER_DIST["Outro"])
    lcd_min, lcd_max, lcd_nom = LCDUR.get(geo, LCDUR["Outro"])
    npc_s_min, npc_s_max, npc_s_nom = NPC_START_S.get(evento, NPC_START_S["Outro"])

    decel_nom = 5.5 if "Pesado" in row["nivel3_modal"] else 7.0
    ego_max_roll = _ms(s_nom * 1.25)

    wp = WEATHER_PARAMS.get(clima, WEATHER_PARAMS["Outro"])
    li_i_nom, li_e_nom, _, li_dt = LIGHTING_NOMINAL.get(luz, LIGHTING_NOMINAL["Outro"])

    params = {
        "ego_speed":        str(_ms(s_nom)),
        "npc_speed":        str(_ms(npc_nom)),
        "npc_start":        str(npc_s_nom),
        "npc1_start":       str(npc_s_nom),
        "trigger_dist":     str(td_nom),
        "lc_dur":           str(lcd_nom),
        "decel":            str(decel_nom),
        "desvio_time":      "5.0",
        "lane_offset":      "4.0",
        "ego_max_speed":    str(ego_max_roll),
        "acel_rate":        "2.0",
        "ped_speed":        "1.2",
        "sun_intensity":    str(round(li_i_nom, 3)),
        "sun_elevation":    str(round(li_e_nom, 1)),
        "fog_range":        str(wp[5]),
        "precip_intensity": str(wp[2]),
        "friction":         str(wp[8]),
        "sim_datetime":     li_dt,
        "sim_duration":     "30",
    }
    if role == "espectador":
        params["npc1_speed"] = str(_ms(npc_nom))
        params["npc2_speed"] = str(_ms(npc_nom))
        params["safe_gap"] = "25.0"
    return params


def gerar_categoria(csv_path: Path, categoria: str) -> int:
    df = carregar_categoria(csv_path, categoria)
    total = len(df) * len(ROLES)
    print(f"\n=== Categoria: {categoria} -- {CATEGORIAS[categoria]['descricao']} ===")
    print(f"Gerando {total} cenários lógicos ({len(ROLES)} papéis/cenário, v1.0 + v2.0) em:\n"
          f"  {OUT_V10}\n  {OUT_V20}\n")

    for row in df.to_dict("records"):
        rank = row["rank"]
        evt_slug = slug(row["nivel1_evento"])
        geo, luz, clima = parse_odd(row["nivel2_odd"])
        v_ego = _ms(SPEED_KMH.get(geo, SPEED_KMH["Outro"])[2])
        print(f"  [{rank:02d}] {row['nivel1_evento']}")
        print(f"        Geo: {geo} | Luz: {luz} | Clima: {clima} | v_ego nominal: {v_ego:.1f} m/s")

        for role in ROLES:
            param_decls = logical_param_decls(row, role)
            params      = logical_params(row, role)

            # OpenSCENARIO 1.0 XML
            xml_v10 = build_xosc_v10(rank, row, param_decls, params, TODAY, role=role)
            fname10 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_logico.xosc"
            (OUT_V10 / fname10).write_text(xml_v10, encoding="utf-8")

            # OpenSCENARIO 2.0 OSC2
            osc2    = build_osc2_logical(rank, row, TODAY, role=role)
            fname20 = f"SC{rank:03d}_{categoria}_{evt_slug}_{role}_logico.osc"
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
