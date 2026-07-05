"""
Tabela central de papéis do ego (causador / vitima / espectador) para os
cenários OpenSCENARIO 2.0 (OSC2 DSL) gerados a partir da taxonomia PRF.

RESTRIÇÃO CHAVE: o ator "ego" é sempre do tipo "car" (é o AV sob teste). O tipo
histórico do modal do acidente (moto/pesado) é atribuído ao(s) ator(es) não-ego.

Papéis:
  - causador:   o ego executa a manobra de risco (pode colidir).
  - vitima:      um NPC executa a manobra de risco sobre o ego (pode sofrer a colisão).
  - espectador: dois outros atores (npc1/npc2) colidem adiante do ego; o ego apenas
                observa, mantendo distância segura, sem estar no raio da colisão.

Cada função de template recebe um dict `v` com os tokens já formatados para o
nível (funcional/lógico/concreto) sendo gerado:
  - v['has_values']: False no nível funcional (sem números, usa placeholders
    estruturais como "any"/"any_elapsed_time"); True nos níveis lógico/concreto.
  - v['env']: bloco de ambiente (road/weather/lighting), indentado a 12 espaços,
    comum aos 3 níveis.
  - demais chaves (ego_speed, npc_speed, npc1_speed, npc2_speed, trigger_dist,
    npc_start, npc1_start, npc2_start, safe_gap, lc_dur, decel_rate, desvio_time,
    lane_offset, ped_speed, sim_duration): strings já formatadas — identificador de
    parâmetro no nível lógico, valor literal com unidade no nível concreto. Só
    precisam existir quando `has_values` é True.

Convenção de indentação (a DSL não é sensível a espaços, mas o parser estruturado
do lado Gazebo assume blocos consistentes): campos do `ego.drive() with:` de topo
(irmão direto de `do parallel():`) usam 12 espaços, casando com o bloco `env`.
Campos de ações aninhadas dentro de `serial():` (ex.: `npc.drive() with:`,
`npc.change_lane() with:`) usam 16 espaços, um nível a mais que `serial():`.

Nota de modelagem (Queda de Ocupante): este evento é historicamente de
motociclistas (o "ocupante" que cai é o piloto da moto). Como o ego é sempre
"car", o papel `causador` é um proxy (ego freia abruptamente, sem "cair" ele
mesmo); os papéis `vitima`/`espectador` usam um NPC motociclista que
freia/cai na pista, à frente do ego, colidindo ou não com ele conforme o papel.

Nota de modelagem (Colisão Traseira): o rótulo refere-se a quem ocupa a posição
de risco de colisão por trás, não a uma "ação" isolada. `causador` = ego está
atrás e não reage a tempo (estrutura nativa, ego trailing/npc leading+brake).
`vitima` = posições invertidas (npc trailing/ego leading+brake).
"""

# ── Atores por (evento, papel) ──────────────────────────────────────────────────
# kind: "ego" (sempre car) | "other" (tipo do modal histórico) | "car" (sempre car,
# usado para o 2º ator observado no papel espectador) | "ped" (pedestrian)

_MULTI_ACTORS = {
    "causador":   [("ego", "ego"), ("npc", "other")],
    "vitima":      [("ego", "ego"), ("npc", "other")],
    "espectador": [("ego", "ego"), ("npc1", "other"), ("npc2", "car")],
}

_SINGLE_ACTORS = {
    "causador":   [("ego", "ego")],
    "vitima":      [("ego", "ego"), ("npc", "other")],
    "espectador": [("ego", "ego"), ("npc", "other")],
}

_PED_ACTORS = {
    "causador":   [("ego", "ego"), ("ped", "ped")],
    "vitima":      [("ego", "ego"), ("npc", "other"), ("ped", "ped")],
    "espectador": [("ego", "ego"), ("npc", "other"), ("ped", "ped")],
}

EVENT_CLASS = {
    "Colisão Frontal":        "multi",
    "Colisão Traseira":       "multi",
    "Colisão Transversal":    "multi",
    "Colisão Lateral":        "multi",
    "Atropelamento Pedestre": "ped",
    "Saída de Pista":         "single",
    "Capotamento/Tombamento": "single",
    "Queda de Ocupante":      "single",
}


def get_actor_layout(evento: str, role: str) -> list:
    cls = EVENT_CLASS.get(evento, "multi")
    table = {"multi": _MULTI_ACTORS, "single": _SINGLE_ACTORS, "ped": _PED_ACTORS}[cls]
    return table[role]


# ── Helpers de formatação condicionada ao nível ─────────────────────────────────
# Sufixo _top  -> 12 espaços (campo do ego.drive() de topo, irmão de env)
# Sufixo _nest -> 16 espaços (campo de ação aninhada dentro de serial())

def _wait_distance(v: dict, a: str, b: str, key: str = "trigger_dist") -> str:
    val = v[key] if v["has_values"] else "any"
    return f"wait(distance(from: {a}, to: {b}) < {val})"


def _wait_elapsed(v: dict, key: str = "desvio_time") -> str:
    if v["has_values"]:
        return f"wait(elapsed_time() > {v[key]})"
    return "wait(any_elapsed_time: true)"


def _do_open(v: dict) -> str:
    if v["has_values"]:
        return f"    do parallel(duration: {v['sim_duration']}):"
    return "    do parallel():"


def _speed_top(v: dict, key: str) -> str:
    return f"\n            speed({v[key]})" if v["has_values"] else ""


def _line_top(v: dict, key: str, clause: str) -> str:
    return f"\n            {clause.format(v[key])}" if v["has_values"] else ""


def _speed_nest(v: dict, key: str) -> str:
    return f"\n                speed({v[key]})" if v["has_values"] else ""


def _line_nest(v: dict, key: str, clause: str) -> str:
    return f"\n                {clause.format(v[key])}" if v["has_values"] else ""


# ── Colisão Frontal ──────────────────────────────────────────────────────────────

def _tpl_frontal_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: opposite)
            {_wait_distance(v, "ego", "npc")}
            ego.change_lane() with:
                direction(toward_npc: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_frontal_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: opposite){_line_nest(v, 'npc_start', "distance(from: ego, greater_than: {})")}
            {_wait_distance(v, "ego", "npc")}
            npc.change_lane() with:
                direction(toward_ego: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_frontal_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc2, behind_by: {})")}
{v['env']}
        serial():
            npc1.drive() with:{_speed_nest(v, 'npc1_speed')}
                lane(direction: opposite)
            npc2.drive() with:{_speed_nest(v, 'npc2_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_distance(v, "npc1", "npc2")}
            npc1.change_lane() with:
                direction(toward_npc2: true){_line_nest(v, 'lc_dur', "duration({})")}"""


# ── Colisão Traseira ──────────────────────────────────────────────────────────────

def _tpl_traseira_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same){_line_nest(v, 'npc_start', "distance(from: ego, ahead_by: {})")}
            {_wait_distance(v, "ego", "npc")}
            npc.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


def _tpl_traseira_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same){_line_nest(v, 'npc_start', "distance(from: ego, behind_by: {})")}
            {_wait_distance(v, "ego", "npc")}
            ego.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


def _tpl_traseira_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc1, behind_by: {})")}
{v['env']}
        serial():
            npc1.drive() with:{_speed_nest(v, 'npc1_speed')}
                lane(direction: same){_line_nest(v, 'npc1_start', "distance(from: npc2, behind_by: {})")}
            npc2.drive() with:{_speed_nest(v, 'npc2_speed')}
                lane(direction: same)
                position(ahead_of: npc1)
            {_wait_distance(v, "npc1", "npc2")}
            npc2.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


# ── Colisão Transversal ────────────────────────────────────────────────────────

def _tpl_transversal_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_distance(v, "ego", "npc")}
            ego.enter_road() with:
                direction(perpendicular: true)"""


def _tpl_transversal_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_distance(v, "ego", "npc")}
            npc.enter_road() with:{_speed_nest(v, 'npc_speed')}
                direction(perpendicular: true)"""


def _tpl_transversal_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc2, behind_by: {})")}
{v['env']}
        serial():
            npc2.drive() with:{_speed_nest(v, 'npc2_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_distance(v, "npc1", "npc2")}
            npc1.enter_road() with:{_speed_nest(v, 'npc1_speed')}
                direction(perpendicular: true)"""


# ── Colisão Lateral ────────────────────────────────────────────────────────────

def _tpl_lateral_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(adjacent_to: ego)
            {_wait_distance(v, "ego", "npc")}
            ego.change_lane() with:
                direction(toward_npc: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_lateral_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(adjacent_to: ego)
            {_wait_distance(v, "ego", "npc")}
            npc.change_lane() with:
                direction(toward_ego: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_lateral_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc2, behind_by: {})")}
{v['env']}
        serial():
            npc1.drive() with:{_speed_nest(v, 'npc1_speed')}
                lane(adjacent_to: npc2)
            npc2.drive() with:{_speed_nest(v, 'npc2_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_distance(v, "npc1", "npc2")}
            npc1.change_lane() with:
                direction(toward_npc2: true){_line_nest(v, 'lc_dur', "duration({})")}"""


# ── Atropelamento Pedestre ──────────────────────────────────────────────────────

def _tpl_atropelamento_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_distance(v, "ego", "ped")}
            ped.walk() with:{_speed_nest(v, 'ped_speed')}
                direction(across_road: true)"""


def _tpl_atropelamento_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(adjacent_to: ego)
            {_wait_distance(v, "npc", "ped")}
            ped.walk() with:{_speed_nest(v, 'ped_speed')}
                direction(across_road: true)
            npc.change_lane() with:
                direction(toward_ego: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_atropelamento_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc, behind_by: {})")}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_distance(v, "npc", "ped")}
            ped.walk() with:{_speed_nest(v, 'ped_speed')}
                direction(across_road: true)"""


# ── Saída de Pista ──────────────────────────────────────────────────────────────

def _tpl_saida_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_elapsed(v)}
            ego.change_lane() with:{_line_nest(v, 'lane_offset', "offset({})")}
                direction(toward_shoulder: true)"""


def _tpl_saida_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(adjacent_to: ego)
            {_wait_elapsed(v)}
            npc.change_lane() with:
                direction(toward_ego: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_saida_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc, behind_by: {})")}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_elapsed(v)}
            npc.change_lane() with:{_line_nest(v, 'lane_offset', "offset({})")}
                direction(toward_shoulder: true)"""


# ── Capotamento/Tombamento ──────────────────────────────────────────────────────

def _tpl_capotamento_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_elapsed(v)}
            ego.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


def _tpl_capotamento_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(adjacent_to: ego)
            {_wait_elapsed(v)}
            npc.change_lane() with:
                direction(toward_ego: true){_line_nest(v, 'lc_dur', "duration({})")}"""


def _tpl_capotamento_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc, behind_by: {})")}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_elapsed(v)}
            npc.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


# ── Queda de Ocupante ────────────────────────────────────────────────────────────
# NOTA: evento historicamente de motociclistas; ego é sempre "car" (ver módulo docstring).

def _tpl_queda_causador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
{v['env']}
        serial():
            {_wait_elapsed(v)}
            ego.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


def _tpl_queda_vitima(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same)
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_elapsed(v)}
            npc.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


def _tpl_queda_espectador(v):
    return f"""\
{_do_open(v)}
        ego.drive() with:{_speed_top(v, 'ego_speed')}
            lane(direction: same){_line_top(v, 'safe_gap', "distance(from: npc, behind_by: {})")}
{v['env']}
        serial():
            npc.drive() with:{_speed_nest(v, 'npc_speed')}
                lane(direction: same)
                position(ahead_of: ego)
            {_wait_elapsed(v)}
            npc.brake() with:{_line_nest(v, 'decel_rate', "rate({})")}"""


# ── Dispatcher ───────────────────────────────────────────────────────────────────

ROLE_TEMPLATES = {
    "Colisão Frontal": {
        "causador": _tpl_frontal_causador,
        "vitima": _tpl_frontal_vitima,
        "espectador": _tpl_frontal_espectador,
    },
    "Colisão Traseira": {
        "causador": _tpl_traseira_causador,
        "vitima": _tpl_traseira_vitima,
        "espectador": _tpl_traseira_espectador,
    },
    "Colisão Transversal": {
        "causador": _tpl_transversal_causador,
        "vitima": _tpl_transversal_vitima,
        "espectador": _tpl_transversal_espectador,
    },
    "Colisão Lateral": {
        "causador": _tpl_lateral_causador,
        "vitima": _tpl_lateral_vitima,
        "espectador": _tpl_lateral_espectador,
    },
    "Atropelamento Pedestre": {
        "causador": _tpl_atropelamento_causador,
        "vitima": _tpl_atropelamento_vitima,
        "espectador": _tpl_atropelamento_espectador,
    },
    "Saída de Pista": {
        "causador": _tpl_saida_causador,
        "vitima": _tpl_saida_vitima,
        "espectador": _tpl_saida_espectador,
    },
    "Capotamento/Tombamento": {
        "causador": _tpl_capotamento_causador,
        "vitima": _tpl_capotamento_vitima,
        "espectador": _tpl_capotamento_espectador,
    },
    "Queda de Ocupante": {
        "causador": _tpl_queda_causador,
        "vitima": _tpl_queda_vitima,
        "espectador": _tpl_queda_espectador,
    },
}

ROLES = ("causador", "vitima", "espectador")


def build_do_block(evento: str, role: str, v: dict) -> str:
    table = ROLE_TEMPLATES.get(evento, ROLE_TEMPLATES["Saída de Pista"])
    fn = table.get(role, table["causador"])
    return fn(v)
