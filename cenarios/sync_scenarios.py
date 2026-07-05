#!/usr/bin/env python3
"""
Sincroniza os cenários gerados (openscenario_2.0/{funcional,logico,concreto})
para o workspace do simulador Gazebo/ROS2:

  simulador/workspace/scenarios/{abstract,logical,concrete}/<categoria>/<evento>/<papel>/

onde <categoria> ∈ {criticos, cauda_longa} (ver _selecao.py).

Os 6 arquivos escritos manualmente hoje em workspace/scenarios/concrete/
(emergency_braking/, overtaking/) NÃO são gerados por este pipeline PRF e
ficam FORA do sync — nunca são tocados/removidos por este script.

Uso:
  python3 sync_scenarios.py [--dry-run] [--clean] [--formats osc,xosc]
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent
SRC_ROOT = BASE_DIR / "openscenario_2.0"
DST_ROOT = Path("/home/douglas/git/simulador-vac/simulador/workspace/scenarios")

LEVEL_DIR_MAP = {"funcional": "abstract", "logico": "logical", "concreto": "concrete"}

# Nomenclatura produzida pelos scripts 01/02/03:
#   SC{rank}_{categoria}_{evento_slug}_{papel}_funcional.osc
#   SC{rank}_{categoria}_{evento_slug}_{papel}_logico.osc
#   SC{rank}_{categoria}_{evento_slug}_{papel}_concreto_{instancia:02d}.osc
FILENAME_RE = re.compile(
    r"^SC(?P<rank>\d+)_(?P<categoria>criticos|cauda_longa)_(?P<evento>[a-z0-9_-]+?)_"
    r"(?P<role>causador|vitima|espectador)_"
    r"(?P<nivel>funcional|logico|concreto)(?:_(?P<inst>\d+))?\.(?P<ext>osc|xosc)$"
)

# Diretórios manuais que nunca são tocados por --clean, mesmo que não tenham
# uma origem correspondente no pipeline PRF. Ficam no mesmo nível de
# <categoria>, já que antecedem essa convenção.
MANUAL_DIRS = {"emergency_braking", "overtaking"}


def iter_source_files(formats):
    for nivel_dir_name, dst_level in LEVEL_DIR_MAP.items():
        nivel_dir = SRC_ROOT / nivel_dir_name
        if not nivel_dir.is_dir():
            continue
        for ext in formats:
            for f in sorted(nivel_dir.glob(f"*.{ext}")):
                m = FILENAME_RE.match(f.name)
                if not m:
                    print(f"AVISO: nome fora do padrão, ignorado: {f}")
                    continue
                yield f, m.groupdict()


def dest_dir(info: dict) -> Path:
    dst_level = LEVEL_DIR_MAP[info["nivel"]]
    return DST_ROOT / dst_level / info["categoria"] / info["evento"] / info["role"]


def sync(formats, dry_run: bool) -> tuple[int, int, set]:
    copied, unchanged = 0, 0
    touched_dirs = set()

    for src, info in iter_source_files(formats):
        ddir = dest_dir(info)
        touched_dirs.add(ddir)
        dst = ddir / src.name
        if dry_run:
            print(f"[dry-run] {src} -> {dst}")
            continue
        ddir.mkdir(parents=True, exist_ok=True)
        if dst.exists() and dst.read_bytes() == src.read_bytes():
            unchanged += 1
            continue
        shutil.copy2(src, dst)
        copied += 1

    return copied, unchanged, touched_dirs


def clean(formats, touched_dirs: set, dry_run: bool) -> int:
    """Remove do destino qualquer arquivo cujo nome-fonte não exista mais na
    origem, dentro das pastas <categoria>/<evento>/<papel>/ geradas pelo
    pipeline (nunca toca em MANUAL_DIRS, que ficam no nível de <categoria>,
    nem em pastas fora desse padrão)."""
    expected_names = {f.name for f, _ in iter_source_files(formats)}
    removed = 0

    for level_dir_name in LEVEL_DIR_MAP.values():
        level_root = DST_ROOT / level_dir_name
        if not level_root.is_dir():
            continue
        for categoria_dir in level_root.iterdir():
            if not categoria_dir.is_dir() or categoria_dir.name in MANUAL_DIRS:
                continue
            for evento_dir in categoria_dir.iterdir():
                if not evento_dir.is_dir():
                    continue
                for role_dir in evento_dir.iterdir():
                    if not role_dir.is_dir():
                        continue
                    for f in role_dir.iterdir():
                        if f.is_file() and f.name not in expected_names:
                            if dry_run:
                                print(f"[dry-run] removeria (obsoleto): {f}")
                            else:
                                f.unlink()
                            removed += 1
    return removed


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="não escreve nada, só mostra o plano")
    ap.add_argument("--clean", action="store_true",
                     help="remove do destino arquivos obsoletos (nome não existe mais na origem)")
    ap.add_argument("--formats", default="osc",
                     help="formatos a sincronizar, separados por vírgula (padrão: osc; use 'osc,xosc' para incluir OpenSCENARIO 1.0)")
    args = ap.parse_args()

    formats = [f.strip() for f in args.formats.split(",") if f.strip()]

    if not SRC_ROOT.exists():
        print(f"ERRO: {SRC_ROOT} não existe — rode 01/02/03_gerar_cenarios_*.py antes.")
        sys.exit(1)

    print(f"Sincronizando {', '.join(formats)} de:\n  {SRC_ROOT}\npara:\n  {DST_ROOT}\n")

    copied, unchanged, touched_dirs = sync(formats, args.dry_run)
    print(f"\nCopiados: {copied}  |  Inalterados: {unchanged}")

    if args.clean:
        removed = clean(formats, touched_dirs, args.dry_run)
        print(f"Removidos (obsoletos): {removed}")

    print(f"\nPastas manuais preservadas (fora do sync): {sorted(MANUAL_DIRS)}")


if __name__ == "__main__":
    main()
