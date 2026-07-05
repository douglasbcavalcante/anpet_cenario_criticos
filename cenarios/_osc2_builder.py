"""
OpenSCENARIO 2.0 (OSC2 DSL) builder for PRF accident scenarios.
Extensão de saída: .osc
Importado pelos scripts 01, 02 e 03 — não executar diretamente.

Cada cenário é gerado em 3 papéis (ego sempre "car", é o AV sob teste):
  - causador:   o ego executa a manobra de risco.
  - vitima:      um NPC executa a manobra de risco sobre o ego.
  - espectador: dois outros atores colidem adiante do ego, que apenas observa.

A tabela de decisão evento×papel (quem faz o quê, quais atores existem) vive em
`_role_templates.py` — este módulo só resolve tipos/velocidades/ambiente e monta
o dict `v` (tokens já formatados para o nível) consumido pelos templates.

Referência: ASAM OpenSCENARIO 2.0 — DSL (Open Scenario Community)
"""
from _xosc_builder import (
    slug, parse_odd, criticidade,
    SPEED_KMH, TRIGGER_DIST, LCDUR, NPC_START_S,
    WEATHER_PARAMS, LIGHTING_NOMINAL, LIGHTING_RANGES,
)
from _role_templates import build_do_block, get_actor_layout, EVENT_CLASS, ROLE_TEMPLATES, ROLES

# ── ODD → OSC2 string mappings ─────────────────────────────────────────────────

WEATHER_OSC2 = {
    "Seco":    "dry",
    "Chuva":   "rain",
    "Neblina": "fog",
    "Adverso": "snow",
    "Outro":   "dry",
}

LIGHT_OSC2 = {
    "Diurno":     "daylight",
    "Noturno":    "night",
    "Amanhecer":  "dawn",
    "Anoitecer":  "dusk",
    "Outro":      "daylight",
}

ROAD_OSC2 = {
    "Reta":           "straight",
    "Curva":          "curved",
    "Declive/Aclive": "sloped",
    "Interseção":     "intersection",
    "Rotatória":      "roundabout",
    "Obra-de-Arte":   "bridge",
    "Outro":          "straight",
}

# ── Necessidades de parâmetros por evento (união causador/vitima/espectador,
#    exceto a doubling npc->npc1/npc2, tratada separadamente para espectador
#    em eventos multi-ator) ──────────────────────────────────────────────────────

_EVENT_NEEDS_WITH_OTHER = {
    "Colisão Frontal":        {"npc_speed", "npc_start", "trigger_dist", "lc_dur"},
    "Colisão Traseira":       {"npc_speed", "npc_start", "trigger_dist", "decel_rate"},
    "Colisão Transversal":    {"npc_speed", "trigger_dist"},
    "Colisão Lateral":        {"npc_speed", "trigger_dist", "lc_dur"},
    "Atropelamento Pedestre": {"npc_speed", "trigger_dist", "ped_speed", "lc_dur"},
    "Saída de Pista":         {"npc_speed", "desvio_time", "lane_offset", "lc_dur"},
    "Capotamento/Tombamento": {"npc_speed", "desvio_time", "decel_rate", "lc_dur"},
    "Queda de Ocupante":      {"npc_speed", "desvio_time", "decel_rate"},
}

_EVENT_NEEDS_EGO_ONLY = {
    "Saída de Pista":         {"desvio_time", "lane_offset"},
    "Capotamento/Tombamento": {"desvio_time", "decel_rate"},
    "Queda de Ocupante":      {"desvio_time", "decel_rate"},
}


def _resolve_needs(evento: str, role: str):
    """Retorna (needs: set[str], multi_spectator: bool, ego_only: bool).

    Eventos sem mapeamento dedicado em EVENT_CLASS/_EVENT_NEEDS_* (ex.:
    Incêndio, Colisão com Objeto, Atropelamento Animal, Derramamento de
    Carga, Engavetamento, Outro -- 6 das 14 classes L1 canônicas não têm
    ROLE_TEMPLATES próprio) precisam resolver `needs` a partir do MESMO
    evento de fallback usado por build_do_block() em _role_templates.py
    ("Saída de Pista"), ou o template selecionado ali espera uma chave
    (ex. "desvio_time") que este dict `v` nunca recebeu -- KeyError.
    """
    if evento not in ROLE_TEMPLATES:
        evento = "Saída de Pista"
    cls = EVENT_CLASS.get(evento, "multi")
    ego_only = cls == "single" and role == "causador"
    multi_spectator = cls == "multi" and role == "espectador"
    needs = _EVENT_NEEDS_EGO_ONLY.get(evento, {"desvio_time"}) if ego_only \
        else _EVENT_NEEDS_WITH_OTHER.get(evento, set())
    return needs, multi_spectator, ego_only


# ── Actor type helpers ─────────────────────────────────────────────────────────

def _ego_type(modal: str, evento: str) -> str:
    """RESTRIÇÃO CHAVE: o ego é sempre 'car' (Prius Hybrid) — é o AV sob teste.
    O tipo histórico do modal (moto/pesado) vai para o(s) ator(es) não-ego."""
    return "car"


def _other_type(modal: str) -> str:
    """Tipo do ator não-ego que carrega o modal histórico do acidente."""
    if "Moto" in modal:
        return "motorcycle"
    if "Pesado" in modal:
        return "truck"
    return "car"


# ── Unit conversion helpers ────────────────────────────────────────────────────

def _kph(ms_val) -> str:
    try:
        return f"{float(ms_val) * 3.6:.1f}kph"
    except Exception:
        return "90.0kph"


# ── File header ────────────────────────────────────────────────────────────────

def _header(rank: int, row: dict, level: str, role: str, today: str) -> str:
    evento = row["nivel1_evento"]
    score  = row.get("score_av", 0)
    taxa   = row.get("taxa_obito_pct", 0)
    wilson = float(row.get("wilson_lower", 0) or 0)
    crit   = criticidade(wilson * 100)
    role_label = {"causador": "Causador", "vitima": "Vítima", "espectador": "Espectador"}[role]
    return f"""\
# ═══════════════════════════════════════════════════════════════════════════════
# SC{rank:03d} — {evento} [{level}] — Papel do ego: {role_label}
# ODD      : {row['nivel2_odd']}
# Modal    : {row['nivel3_modal']}
# Acidentes: {int(row.get('n_acidentes', 0)):,}  Óbitos: {int(row.get('n_obitos', 0)):,}  Taxa: {taxa:.1f}%
# FEAF     : {score:,.1f}  Wilson (95%): {wilson*100:.1f}%  Criticidade: {crit}
# Gerado   : {today}
# Padrão   : ASAM OpenSCENARIO 2.0 (OSC2 DSL)
# ═══════════════════════════════════════════════════════════════════════════════

import osc.standard.base
import osc.driving_library
"""


# ── Bloco de ambiente (comum aos 3 níveis) ──────────────────────────────────────

def _env_block(geo: str, luz: str, clima: str) -> str:
    road_t  = ROAD_OSC2.get(geo, "straight")
    weather = WEATHER_OSC2.get(clima, "dry")
    light   = LIGHT_OSC2.get(luz, "daylight")
    return (
        f"            road(type: {road_t})\n"
        f"            weather(condition: {weather})\n"
        f"            lighting(condition: {light})"
    )


def _env_block_concrete(geo: str, luz: str, clima: str, params: dict) -> str:
    road_t  = ROAD_OSC2.get(geo, "straight")
    weather = WEATHER_OSC2.get(clima, "dry")
    light   = LIGHT_OSC2.get(luz, "daylight")
    fog_m   = f"{params['fog_range']}m"
    fric    = params["friction"]
    prec    = params["precip_intensity"]
    return (
        f"            road(type: {road_t})\n"
        f"            weather(condition: {weather}, fog_range: {fog_m}, "
        f"precipitation: {prec}, friction: {fric})\n"
        f"            lighting(condition: {light})"
    )


# ── Atores por (evento, papel) ──────────────────────────────────────────────────

def _actors(evento: str, modal: str, role: str) -> str:
    layout = get_actor_layout(evento, role)
    type_map = {"ego": "car", "other": _other_type(modal), "car": "car", "ped": "pedestrian"}
    return "\n".join(f"    {name}: {type_map[kind]}" for name, kind in layout)


# ── Declarações de parâmetro (nível lógico) ─────────────────────────────────────

def _logical_param_decls(evento: str, role: str, geo: str) -> str:
    needs, multi_spectator, _ego_only = _resolve_needs(evento, role)
    s_min, s_max, _     = SPEED_KMH.get(geo, SPEED_KMH["Outro"])
    td_min, td_max, _   = TRIGGER_DIST.get(evento, TRIGGER_DIST["Outro"])
    lcd_min, lcd_max, _ = LCDUR.get(geo, LCDUR["Outro"])
    ns_min, ns_max, _   = NPC_START_S.get(evento, NPC_START_S["Outro"])

    lines = ["    ego_speed: speed", f"    keep(ego_speed in [{s_min}kph..{s_max}kph])"]

    def add_speed(name):
        lines.append(f"    {name}: speed")
        lines.append(f"    keep({name} in [{s_min}kph..{s_max}kph])")

    def add_length(name, lo, hi):
        lines.append(f"    {name}: length")
        lines.append(f"    keep({name} in [{lo}m..{hi}m])")

    def add_time(name, lo, hi):
        lines.append(f"    {name}: time")
        lines.append(f"    keep({name} in [{lo}s..{hi}s])")

    def add_accel(name, lo, hi):
        lines.append(f"    {name}: acceleration")
        lines.append(f"    keep({name} in [{lo}mps2..{hi}mps2])")

    if "npc_speed" in needs:
        if multi_spectator:
            add_speed("npc1_speed")
            add_speed("npc2_speed")
        else:
            add_speed("npc_speed")
    if "npc_start" in needs:
        name = "npc1_start" if multi_spectator else "npc_start"
        add_length(name, ns_min, ns_max)
    if "trigger_dist" in needs:
        add_length("trigger_dist", td_min, td_max)
    if "lc_dur" in needs:
        add_time("lc_dur", lcd_min, lcd_max)
    if "decel_rate" in needs:
        add_accel("decel_rate", 3.0, 9.0)
    if "desvio_time" in needs:
        add_time("desvio_time", 3.0, 10.0)
    if "lane_offset" in needs:
        add_length("lane_offset", 2.5, 6.0)
    if "ped_speed" in needs:
        lines.append("    ped_speed: speed")
        lines.append("    keep(ped_speed in [0.8mps..1.8mps])")
    if role == "espectador":
        add_length("safe_gap", 15.0, 40.0)

    return "\n".join(lines)


# ── Montagem do dict `v` por nível ──────────────────────────────────────────────

def _functional_v(geo: str, luz: str, clima: str) -> dict:
    return {"has_values": False, "env": _env_block(geo, luz, clima)}


def _logical_v(evento: str, role: str, geo: str, luz: str, clima: str) -> dict:
    needs, multi_spectator, _ego_only = _resolve_needs(evento, role)
    v = {
        "has_values": True,
        "env": _env_block(geo, luz, clima),
        "sim_duration": "30s",
        "ego_speed": "ego_speed",
    }
    if "npc_speed" in needs:
        if multi_spectator:
            v["npc1_speed"] = "npc1_speed"
            v["npc2_speed"] = "npc2_speed"
        else:
            v["npc_speed"] = "npc_speed"
    if "npc_start" in needs:
        v["npc1_start" if multi_spectator else "npc_start"] = \
            "npc1_start" if multi_spectator else "npc_start"
    for key in ("trigger_dist", "lc_dur", "decel_rate", "desvio_time", "lane_offset", "ped_speed"):
        if key in needs:
            v[key] = key
    if role == "espectador":
        v["safe_gap"] = "safe_gap"
    return v


def _concrete_v(evento: str, role: str, geo: str, luz: str, clima: str, params: dict) -> dict:
    needs, multi_spectator, _ego_only = _resolve_needs(evento, role)
    v = {
        "has_values": True,
        "env": _env_block_concrete(geo, luz, clima, params),
        "sim_duration": f"{params['sim_duration']}s",
        "ego_speed": _kph(params["ego_speed"]),
    }
    if "npc_speed" in needs:
        if multi_spectator:
            v["npc1_speed"] = _kph(params["npc1_speed"])
            v["npc2_speed"] = _kph(params["npc2_speed"])
        else:
            v["npc_speed"] = _kph(params["npc_speed"])
    if "npc_start" in needs:
        key = "npc1_start" if multi_spectator else "npc_start"
        v[key] = f"{params[key]}m"
    if "trigger_dist" in needs:
        v["trigger_dist"] = f"{params['trigger_dist']}m"
    if "lc_dur" in needs:
        v["lc_dur"] = f"{params['lc_dur']}s"
    if "decel_rate" in needs:
        v["decel_rate"] = f"{params['decel']}mps2"
    if "desvio_time" in needs:
        v["desvio_time"] = f"{params['desvio_time']}s"
    if "lane_offset" in needs:
        v["lane_offset"] = f"{params['lane_offset']}m"
    if "ped_speed" in needs:
        v["ped_speed"] = f"{params['ped_speed']}mps"
    if role == "espectador":
        v["safe_gap"] = f"{params['safe_gap']}m"
    return v


# ── Public API ─────────────────────────────────────────────────────────────────

def build_osc2_functional(rank: int, row: dict, today: str, role: str = "causador") -> str:
    evento  = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    modal   = row["nivel3_modal"]
    evt_s   = slug(evento)

    actors_str = _actors(evento, modal, role)
    v          = _functional_v(geo, luz, clima)
    do_str     = build_do_block(evento, role, v)

    return f"""{_header(rank, row, "Funcional", role, today)}
abstract scenario sc{rank:03d}_{evt_s}_{role}_funcional:

{actors_str}

{do_str}
"""


def build_osc2_logical(rank: int, row: dict, today: str, role: str = "causador") -> str:
    evento  = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    modal   = row["nivel3_modal"]
    evt_s   = slug(evento)

    actors_str = _actors(evento, modal, role)
    pars_str   = _logical_param_decls(evento, role, geo)
    v          = _logical_v(evento, role, geo, luz, clima)
    do_str     = build_do_block(evento, role, v)

    return f"""{_header(rank, row, "Lógico", role, today)}
scenario sc{rank:03d}_{evt_s}_{role}_logico:

{actors_str}

{pars_str}

{do_str}
"""


def build_osc2_concrete(rank: int, row: dict, params: dict,
                         instance_idx: int, today: str, role: str = "causador") -> str:
    evento  = row["nivel1_evento"]
    geo, luz, clima = parse_odd(row["nivel2_odd"])
    modal   = row["nivel3_modal"]
    evt_s   = slug(evento)

    actors_str = _actors(evento, modal, role)
    v          = _concrete_v(evento, role, geo, luz, clima, params)
    do_str     = build_do_block(evento, role, v)

    return f"""{_header(rank, row, f"Concreto {instance_idx:02d}", role, today)}
scenario sc{rank:03d}_{evt_s}_{role}_concreto_{instance_idx:02d}:

{actors_str}

{do_str}
"""
