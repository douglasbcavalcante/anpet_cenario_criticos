"""
Shared OpenSCENARIO XML builder for PRF accident scenarios.
Suporta OpenSCENARIO 1.0 e 1.2 (XML).
Importado pelos scripts 01, 02 e 03 — não executar diretamente.

NOTA: este formato (.xosc) não é consumido pelo simulador Gazebo/ROS2 deste
projeto (que lê apenas OpenSCENARIO 2.0 DSL, ver `_osc2_builder.py`) — é gerado
por completude/interoperabilidade com ferramentas ASAM 1.x (esmini, CARLA
ScenarioRunner etc). A tabela de papéis (causador/vitima/espectador) é a mesma
usada no builder OSC2, importada de `_role_templates.get_actor_layout`, para
manter os dois formatos consistentes.
"""
import re

from _role_templates import get_actor_layout

# ── ODD lookup tables ──────────────────────────────────────────────────────────

GEO_MAP = {
    "Reta":           "Maps/prf_reta_simples.xodr",
    "Curva":          "Maps/prf_curva_r250.xodr",
    "Declive/Aclive": "Maps/prf_declive_5pct.xodr",
    "Interseção":     "Maps/prf_intersecao.xodr",
    "Rotatória":      "Maps/prf_rotatoria.xodr",
    "Obra-de-Arte":   "Maps/prf_viaduto.xodr",
    "Outro":          "Maps/prf_reta_simples.xodr",
}

# (sun_intensity_nom, sun_elevation_nom, illuminance_lux_nom, datetime_str)
LIGHTING_NOMINAL = {
    "Diurno":     (0.95,  45.0, 1000.0, "2026-06-15T10:00:00"),
    "Amanhecer":  (0.25,   3.0,  100.0, "2026-06-15T05:30:00"),
    "Anoitecer":  (0.25,   3.0,  100.0, "2026-06-15T18:30:00"),
    "Noturno":    (0.00, -10.0,   10.0, "2026-06-16T02:00:00"),
    "Outro":      (0.70,  35.0,  500.0, "2026-06-15T14:00:00"),
}

# (sun_intensity_min, sun_intensity_max, sun_elevation_min, sun_elevation_max)
LIGHTING_RANGES = {
    "Diurno":     (0.85, 1.00,  25.0,  70.0),
    "Amanhecer":  (0.10, 0.40,  -5.0,  10.0),
    "Anoitecer":  (0.10, 0.40,  -5.0,  10.0),
    "Noturno":    (0.00, 0.00, -20.0,  -5.0),
    "Outro":      (0.50, 0.85,  15.0,  55.0),
}

# (cloud_state, precip_type, precip_nom, precip_min, precip_max, fog_nom, fog_min, fog_max, friction_nom, friction_min, friction_max)
WEATHER_PARAMS = {
    "Seco":    ("free",     "dry",  0.00, 0.00, 0.00, 800.0, 500.0, 1000.0, 0.85, 0.80, 0.90),
    "Chuva":   ("overcast", "rain", 0.50, 0.25, 0.80, 200.0, 100.0,  350.0, 0.65, 0.55, 0.72),
    "Neblina": ("overcast", "dry",  0.00, 0.00, 0.05,  50.0,  20.0,   80.0, 0.80, 0.75, 0.85),
    "Adverso": ("overcast", "snow", 0.30, 0.10, 0.50, 100.0,  40.0,  160.0, 0.58, 0.48, 0.68),
    "Outro":   ("cloudy",   "dry",  0.00, 0.00, 0.10, 500.0, 300.0,  800.0, 0.78, 0.70, 0.85),
}

# Speed ranges km/h per geometry (min, max, nominal)
SPEED_KMH = {
    "Reta":           (70, 120, 90),
    "Curva":          (50, 100, 70),
    "Declive/Aclive": (50, 100, 75),
    "Interseção":     (30,  80, 50),
    "Rotatória":      (20,  60, 40),
    "Obra-de-Arte":   (40,  80, 60),
    "Outro":          (60, 110, 80),
}

# Trigger distance m (min, max, nominal)
TRIGGER_DIST = {
    "Colisão Frontal":        (100, 220, 160),
    "Colisão Traseira":       ( 30, 100,  60),
    "Atropelamento Pedestre": ( 15,  50,  30),
    "Saída de Pista":         (  5,  20,  10),   # tempo em segundos
    "Capotamento/Tombamento": (  0,   0,   0),
    "Queda de Ocupante":      (  0,   0,   0),
    "Colisão Transversal":    ( 30,  80,  55),
    "Colisão Lateral":        ( 20,  60,  40),
    "Outro":                  ( 50, 150, 100),
}

# Lane change duration s (min, max, nominal)
LCDUR = {
    "Reta":       (2.0, 5.0, 3.5),
    "Curva":      (2.5, 6.0, 4.0),
    "Interseção": (1.0, 3.0, 2.0),
    "Outro":      (2.0, 4.5, 3.0),
}

# NPC start distance ahead of ego m (min, max, nominal)
NPC_START_S = {
    "Colisão Frontal":        (350, 600, 500),
    "Colisão Traseira":       ( 40, 120,  80),
    "Colisão Transversal":    ( 10,  40,  25),
    "Colisão Lateral":        ( 20,  60,  40),
    "Outro":                  (100, 300, 200),
}

# ── Utility ────────────────────────────────────────────────────────────────────

def slug(text: str) -> str:
    t = text.lower()
    for a, b in [("ã","a"),("â","a"),("á","a"),("à","a"),("ê","e"),("é","e"),
                 ("í","i"),("ô","o"),("ó","o"),("õ","o"),("ú","u"),("ç","c"),
                 ("/","-"),(" ","_")]:
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9_-]+", "", t).strip("_-")


def parse_odd(nivel2: str):
    """Divide a string do Nível 2 ("Geometria / Iluminação / Clima") nos seus
    três componentes. O separador de campos é " / " (com espaços) -- e não
    apenas "/" -- porque o valor de geometria "Declive/Aclive" contém uma
    barra sem espaços ao redor; usar split("/") quebra esse valor em dois e
    desloca iluminação e clima (bug real: afetava ~18% das células, todas
    com geometria Declive/Aclive)."""
    parts = [p.strip() for p in nivel2.split(" / ")]
    geo   = parts[0] if len(parts) > 0 else "Outro"
    luz   = parts[1] if len(parts) > 1 else "Outro"
    clima = parts[2] if len(parts) > 2 else "Outro"
    return geo, luz, clima


def criticidade(wilson_pct: float) -> str:
    """Classifica a criticidade pelo limite inferior de Wilson (95%) de
    P(acidente fatal) na célula — substitui a taxa bruta (instável em amostra
    pequena) e o P(fatal) do RandomForest (removido; ver
    reports/RELATORIO_INDICADORES_CRITICIDADE.md)."""
    if wilson_pct >= 30:
        return "Crítico"
    if wilson_pct >= 15:
        return "Alto"
    if wilson_pct >= 5:
        return "Médio"
    return "Baixo"


# ── XML section builders ───────────────────────────────────────────────────────

CATALOGS_BLOCK = """\
  <CatalogLocations>
    <VehicleCatalog>
      <Directory path="Catalogs/Vehicles"/>
    </VehicleCatalog>
    <PedestrianCatalog>
      <Directory path="Catalogs/Pedestrians"/>
    </PedestrianCatalog>
    <ControllerCatalog>
      <Directory path="Catalogs/Controllers"/>
    </ControllerCatalog>
  </CatalogLocations>"""


def road_block(geo: str) -> str:
    xodr = GEO_MAP.get(geo, GEO_MAP["Outro"])
    return f"""\
  <RoadNetwork>
    <LogicFile filepath="{xodr}"/>
    <TrafficSignals/>
  </RoadNetwork>"""


def road_block_v10(geo: str) -> str:
    """Road block sem <TrafficSignals/> (OpenSCENARIO 1.0)."""
    xodr = GEO_MAP.get(geo, GEO_MAP["Outro"])
    return f"""\
  <RoadNetwork>
    <LogicFile filepath="{xodr}"/>
  </RoadNetwork>"""


def entities_block(evento: str, modal: str, role: str) -> str:
    """Entidades a partir da mesma tabela de papéis usada no builder OSC2
    (RESTRIÇÃO CHAVE: ego é sempre 'car_white', nunca moto/caminhão)."""
    layout = get_actor_layout(evento, role)
    other_entry = "truck_semitrailer" if "Pesado" in modal else (
        "motorcycle_01" if "Moto" in modal else "car_white"
    )
    entry_map = {"ego": "car_white", "car": "car_white", "other": other_entry}

    lines = ["  <Entities>"]
    for key, kind in layout:
        name = key.capitalize()
        if kind == "ped":
            lines.append(f"""\
    <ScenarioObject name="{name}">
      <CatalogReference catalogName="PedestrianCatalog" entryName="pedestrian_adult"/>
    </ScenarioObject>""")
        else:
            lines.append(f"""\
    <ScenarioObject name="{name}">
      <CatalogReference catalogName="VehicleCatalog" entryName="{entry_map[kind]}"/>
    </ScenarioObject>""")
    lines.append("  </Entities>")
    return "\n".join(lines)


def _speed_action(entity: str, speed_val: str) -> str:
    return f"""\
        <Private entityRef="{entity}">
          <PrivateAction>
            <LongitudinalAction>
              <SpeedAction>
                <SpeedActionDynamics dynamicsDimension="time" dynamicsShape="step" value="0.0"/>
                <SpeedActionTarget>
                  <AbsoluteTargetSpeed value="{speed_val}"/>
                </SpeedActionTarget>
              </SpeedAction>
            </LongitudinalAction>
          </PrivateAction>
        </Private>"""


def _teleport_lane(entity: str, lane_id: str, s_val: str) -> str:
    return f"""\
        <Private entityRef="{entity}">
          <PrivateAction>
            <TeleportAction>
              <Position>
                <LanePosition roadId="1" laneId="{lane_id}" s="{s_val}" offset="0.0"/>
              </Position>
            </TeleportAction>
          </PrivateAction>
        </Private>"""


def _teleport_world(entity: str, x: str, y: str, heading: str) -> str:
    return f"""\
        <Private entityRef="{entity}">
          <PrivateAction>
            <TeleportAction>
              <Position>
                <WorldPosition x="{x}" y="{y}" z="0.0" h="{heading}"/>
              </Position>
            </TeleportAction>
          </PrivateAction>
        </Private>"""


# Lane onde o(s) ator(es) não-ego iniciam: "1" (faixa oposta/adjacente) para
# eventos em que a manobra de risco cruza para a faixa do ego; "-1" (mesma
# faixa do ego, diferenciado por posição "s") nos demais.
_OTHER_LANE_BY_EVENT = {"Colisão Frontal": "1", "Colisão Lateral": "1"}


def init_block(evento: str, modal: str, role: str, luz: str, clima: str, params: dict) -> str:
    layout = get_actor_layout(evento, role)
    wp = WEATHER_PARAMS.get(clima, WEATHER_PARAMS["Outro"])
    cloud, precip_type = wp[0], wp[1]
    other_lane = _OTHER_LANE_BY_EVENT.get(evento, "-1")

    actions = [f"""\
        <GlobalAction>
          <EnvironmentAction>
            <Environment name="Env">
              <TimeOfDay animation="false" dateTime="{params.get('sim_datetime', '2026-06-15T10:00:00')}"/>
              <Weather cloudState="{cloud}">
                <Sun intensity="{params.get('sun_intensity', '0.9')}" azimuth="180.0" elevation="{params.get('sun_elevation', '45.0')}"/>
                <Fog visualRange="{params.get('fog_range', '800.0')}"/>
                <Precipitation precipitationType="{precip_type}" intensity="{params.get('precip_intensity', '0.0')}"/>
              </Weather>
              <RoadCondition frictionScaleFactor="{params.get('friction', '0.85')}"/>
            </Environment>
          </EnvironmentAction>
        </GlobalAction>"""]

    for key, kind in layout:
        name = key.capitalize()
        if kind == "ped":
            actions.append(_teleport_world(
                name, params.get("ped_start_x", "200.0"), params.get("ped_start_y", "3.5"), "1.5708"))
            continue
        if key == "ego":
            actions.append(_teleport_lane(name, "-1", "10.0"))
            actions.append(_speed_action(name, params.get("ego_speed", "20.0")))
        elif key in ("npc", "npc1"):
            s_val = params.get("npc_start") or params.get("npc1_start") or "80.0"
            speed_val = params.get("npc_speed") or params.get("npc1_speed") or "14.0"
            actions.append(_teleport_lane(name, other_lane, s_val))
            actions.append(_speed_action(name, speed_val))
        elif key == "npc2":
            speed_val = params.get("npc2_speed", "14.0")
            actions.append(_teleport_lane(name, "-1", "60.0"))
            actions.append(_speed_action(name, speed_val))

    inner = "\n".join(actions)
    return f"""\
    <Init>
      <Actions>
{inner}
      </Actions>
    </Init>"""


# ── Story genérica (papel-consciente) ───────────────────────────────────────────

def _sim_start_trigger() -> str:
    return """\
        <StartTrigger>
          <ConditionGroup>
            <Condition name="SimStart" delay="0" conditionEdge="none">
              <ByValueCondition>
                <SimulationTimeCondition value="0" rule="greaterThan"/>
              </ByValueCondition>
            </Condition>
          </ConditionGroup>
        </StartTrigger>"""


def _dist_trigger(ref_a: str, ref_b: str, dist: str, dist_type: str = "longitudinal") -> str:
    return f"""\
        <StartTrigger>
          <ConditionGroup>
            <Condition name="DistTrigger" delay="0" conditionEdge="rising">
              <ByEntityCondition>
                <TriggeringEntities triggeringEntitiesRule="any">
                  <EntityRef entityRef="{ref_a}"/>
                </TriggeringEntities>
                <EntityCondition>
                  <RelativeDistanceCondition entityRef="{ref_b}"
                                              relativeDistanceType="{dist_type}"
                                              value="{dist}"
                                              freespace="false"
                                              rule="lessThan"/>
                </EntityCondition>
              </ByEntityCondition>
            </Condition>
          </ConditionGroup>
        </StartTrigger>"""


def _time_trigger(value: str) -> str:
    return f"""\
        <StartTrigger>
          <ConditionGroup>
            <Condition name="TimeTrigger" delay="0" conditionEdge="rising">
              <ByValueCondition>
                <SimulationTimeCondition value="{value}" rule="greaterThan"/>
              </ByValueCondition>
            </Condition>
          </ConditionGroup>
        </StartTrigger>"""


def _action_lane_change(lc_dur: str) -> str:
    return f"""\
            <Action name="ActLaneChange">
              <PrivateAction>
                <LateralAction>
                  <LaneChangeAction>
                    <LaneChangeActionDynamics dynamicsShape="sinusoidal"
                                              value="{lc_dur}"
                                              dynamicsDimension="time"/>
                    <LaneChangeTarget>
                      <AbsoluteTargetLane value="-1"/>
                    </LaneChangeTarget>
                  </LaneChangeAction>
                </LateralAction>
              </PrivateAction>
            </Action>"""


def _action_brake(decel: str) -> str:
    return f"""\
            <Action name="ActBrake">
              <PrivateAction>
                <LongitudinalAction>
                  <SpeedAction>
                    <SpeedActionDynamics dynamicsDimension="rate"
                                        dynamicsShape="linear"
                                        value="{decel}"/>
                    <SpeedActionTarget>
                      <AbsoluteTargetSpeed value="0.0"/>
                    </SpeedActionTarget>
                  </SpeedAction>
                </LongitudinalAction>
              </PrivateAction>
            </Action>"""


def _action_walk(ped_speed: str) -> str:
    return f"""\
            <Action name="ActCaminhar">
              <PrivateAction>
                <LongitudinalAction>
                  <SpeedAction>
                    <SpeedActionDynamics dynamicsDimension="time" dynamicsShape="step" value="0.0"/>
                    <SpeedActionTarget>
                      <AbsoluteTargetSpeed value="{ped_speed}"/>
                    </SpeedActionTarget>
                  </SpeedAction>
                </LongitudinalAction>
              </PrivateAction>
            </Action>"""


def _action_enter_road(npc_speed: str) -> str:
    return f"""\
            <Action name="ActEntrarVia">
              <PrivateAction>
                <LongitudinalAction>
                  <SpeedAction>
                    <SpeedActionDynamics dynamicsDimension="time" dynamicsShape="step" value="0.0"/>
                    <SpeedActionTarget>
                      <AbsoluteTargetSpeed value="{npc_speed}"/>
                    </SpeedActionTarget>
                  </SpeedAction>
                </LongitudinalAction>
              </PrivateAction>
            </Action>"""


def _action_lane_offset(lane_offset: str) -> str:
    return f"""\
            <Action name="ActDesvioLateral">
              <PrivateAction>
                <LateralAction>
                  <LaneOffsetAction continuous="false">
                    <LaneOffsetActionDynamics maxLateralAcc="2.5" dynamicsShape="sinusoidal"/>
                    <LaneOffsetTarget>
                      <AbsoluteTargetLaneOffset value="{lane_offset}"/>
                    </LaneOffsetTarget>
                  </LaneOffsetAction>
                </LateralAction>
              </PrivateAction>
            </Action>"""


# (ator_que_age, ref_a, ref_b, tipo_de_ação) por (evento, papel) — mesma
# semântica de causador/vitima/espectador do builder OSC2 (`_role_templates`).
# ref_a/ref_b None => gatilho por tempo (elapsed) em vez de distância.
_XOSC_ACTION = {
    ("Colisão Frontal", "causador"):        ("ego",  "ego",  "npc",  "lane_change"),
    ("Colisão Frontal", "vitima"):           ("npc",  "ego",  "npc",  "lane_change"),
    ("Colisão Frontal", "espectador"):      ("npc1", "npc1", "npc2", "lane_change"),

    ("Colisão Traseira", "causador"):        ("npc",  "ego",  "npc",  "brake"),
    ("Colisão Traseira", "vitima"):           ("ego",  "ego",  "npc",  "brake"),
    ("Colisão Traseira", "espectador"):      ("npc2", "npc1", "npc2", "brake"),

    ("Colisão Transversal", "causador"):     ("ego",  "ego",  "npc",  "enter_road"),
    ("Colisão Transversal", "vitima"):        ("npc",  "ego",  "npc",  "enter_road"),
    ("Colisão Transversal", "espectador"):   ("npc1", "npc1", "npc2", "enter_road"),

    ("Colisão Lateral", "causador"):         ("ego",  "ego",  "npc",  "lane_change"),
    ("Colisão Lateral", "vitima"):            ("npc",  "ego",  "npc",  "lane_change"),
    ("Colisão Lateral", "espectador"):       ("npc1", "npc1", "npc2", "lane_change"),

    ("Atropelamento Pedestre", "causador"):  ("ped", "ego", "ped", "walk"),
    ("Atropelamento Pedestre", "vitima"):     ("ped", "npc", "ped", "walk"),
    ("Atropelamento Pedestre", "espectador"): ("ped", "npc", "ped", "walk"),

    ("Saída de Pista", "causador"):          ("ego", None, None, "lane_offset"),
    ("Saída de Pista", "vitima"):              ("npc", None, None, "lane_change"),
    ("Saída de Pista", "espectador"):        ("npc", None, None, "lane_offset"),

    ("Capotamento/Tombamento", "causador"):  ("ego", None, None, "brake"),
    ("Capotamento/Tombamento", "vitima"):     ("npc", None, None, "lane_change"),
    ("Capotamento/Tombamento", "espectador"): ("npc", None, None, "brake"),

    ("Queda de Ocupante", "causador"):       ("ego", None, None, "brake"),
    ("Queda de Ocupante", "vitima"):          ("npc", None, None, "brake"),
    ("Queda de Ocupante", "espectador"):     ("npc", None, None, "brake"),
}


def build_story(evento: str, modal: str, role: str, params: dict) -> str:
    actor, ref_a, ref_b, action = _XOSC_ACTION.get(
        (evento, role), ("ego", None, None, "lane_offset"))
    actor_name = actor.capitalize()

    if action == "lane_change":
        action_xml = _action_lane_change(params.get("lc_dur", "3.5"))
    elif action == "brake":
        action_xml = _action_brake(params.get("decel", "4.0"))
    elif action == "walk":
        action_xml = _action_walk(params.get("ped_speed", "1.2"))
    elif action == "enter_road":
        action_xml = _action_enter_road(params.get("npc_speed") or params.get("npc1_speed", "14.0"))
    else:  # lane_offset
        action_xml = _action_lane_offset(params.get("lane_offset", "4.0"))

    if ref_a and ref_b:
        trigger_xml = _dist_trigger(
            ref_a.capitalize(), ref_b.capitalize(), params.get("trigger_dist", "150.0"),
            dist_type="cartesianDistance" if action in ("walk", "enter_road") else "longitudinal")
    else:
        trigger_xml = _time_trigger(params.get("desvio_time", "5.0"))

    story_name = f"{slug(evento).title().replace('_', '')}Story"
    return f"""\
  <Story name="{story_name}">
    <Act name="Act1">
      <ManeuverGroup name="Mgr" maximumExecutionCount="1">
        <Actors selectTriggeringEntities="false">
          <EntityRef entityRef="{actor_name}"/>
        </Actors>
        <Maneuver name="Maneuver1">
          <Event name="Evt1" priority="overwrite">
{action_xml}
{trigger_xml}
          </Event>
        </Maneuver>
      </ManeuverGroup>
{_sim_start_trigger()}
    </Act>
  </Story>"""


def stop_trigger(sim_duration: str) -> str:
    return f"""\
  <StopTrigger>
    <ConditionGroup>
      <Condition name="FimSimulacao" delay="0" conditionEdge="rising">
        <ByValueCondition>
          <SimulationTimeCondition value="{sim_duration}" rule="greaterThan"/>
        </ByValueCondition>
      </Condition>
    </ConditionGroup>
  </StopTrigger>"""


# ── Full document assembler ────────────────────────────────────────────────────

def build_xosc_v10(rank: int, row: dict, param_decls: str,
                    params: dict, today: str, role: str = "causador") -> str:
    """Gera OpenSCENARIO 1.0 XML (raiz <OpenScenario>, revMajor=1 revMinor=0)."""
    evento = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    modal   = row["nivel3_modal"]
    score   = row.get("score_av", 0)
    taxa    = row.get("taxa_obito_pct", 0)
    n_acc   = row.get("n_acidentes", 0)
    wilson  = row.get("wilson_lower", 0) or 0
    adas    = row.get("adas_functions", "—")
    crit    = criticidade(float(wilson) * 100)
    role_label = {"causador": "Causador", "vitima": "Vítima", "espectador": "Espectador"}[role]

    story = build_story(evento, modal, role, params)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  SC{rank:03d} — {evento} — Papel do ego: {role_label}
  ODD      : {row['nivel2_odd']}
  Modal    : {modal}
  ADAS     : {adas}
  Acidentes: {int(n_acc):,}  |  Óbitos: {int(row.get('n_obitos', 0)):,}  |  Taxa fatal: {taxa:.1f}%
  FEAF     : {score:,.1f}     |  Wilson (95%): {float(wilson)*100:.1f}%
  Criticidade: {crit}
  Padrão   : ASAM OpenSCENARIO 1.0
-->
<OpenScenario>
  <FileHeader description="SC{rank:03d} {evento} — {row['nivel2_odd']} — {modal} — {role_label}"
              author="PRF-AV-Pipeline"
              date="{today}"
              revMajor="1" revMinor="0"/>

{param_decls}

{CATALOGS_BLOCK}

{road_block_v10(geo)}

{entities_block(evento, modal, role)}

  <Storyboard>
{init_block(evento, modal, role, luz, clima, params)}

{story}

{stop_trigger(params.get("sim_duration", "30"))}
  </Storyboard>
</OpenScenario>
"""


def build_xosc(rank: int, row: dict, param_decls: str,
               params: dict, today: str, role: str = "causador") -> str:
    evento = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    modal   = row["nivel3_modal"]
    score   = row.get("score_av", 0)
    taxa    = row.get("taxa_obito_pct", 0)
    n_acc   = row.get("n_acidentes", 0)
    wilson  = row.get("wilson_lower", 0) or 0
    adas    = row.get("adas_functions", "—")
    crit    = criticidade(float(wilson) * 100)
    role_label = {"causador": "Causador", "vitima": "Vítima", "espectador": "Espectador"}[role]

    story = build_story(evento, modal, role, params)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  SC{rank:03d} — {evento} — Papel do ego: {role_label}
  ODD      : {row['nivel2_odd']}
  Modal    : {modal}
  ADAS     : {adas}
  Acidentes: {int(n_acc):,}  |  Óbitos: {int(row.get('n_obitos', 0)):,}  |  Taxa fatal: {taxa:.1f}%
  FEAF     : {score:,.1f}     |  Wilson (95%): {float(wilson)*100:.1f}%
  Criticidade: {crit}
-->
<OpenSCENARIO>
  <FileHeader description="SC{rank:03d} {evento} — {row['nivel2_odd']} — {modal} — {role_label}"
              author="PRF-AV-Pipeline"
              date="{today}"
              revMinor="2" revMajor="1"/>

{param_decls}

{CATALOGS_BLOCK}

{road_block(geo)}

{entities_block(evento, modal, role)}

  <Storyboard>
{init_block(evento, modal, role, luz, clima, params)}

{story}

{stop_trigger(params.get("sim_duration", "30"))}
  </Storyboard>
</OpenSCENARIO>
"""
