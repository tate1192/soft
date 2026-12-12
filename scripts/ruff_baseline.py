#!/usr/bin/env python3
"""Ruff borc ratchet'i: mevcut lint borcunu dosya bazinda dondurur.

Amac: lint isi yalnizca *degisen* dosyalari taradigi icin modul borcu sabit
kaliyor ve her PR "taban X -> head X, delta 0" diye geciyor. Bu betik borcu
dosya bazinda `.ruff-baseline.json` icine yazar; CI yalnizca *artisi* kirmizi
sayar. Boylece temizlik PR'lari borcu dusurdukce baseline da dusurulur, yeni
dosyalar ise sifirdan temiz baslamak zorunda kalir.

Kullanim:
    python3 scripts/ruff_baseline.py --write           # baseline'i yenile
    python3 scripts/ruff_baseline.py --check FILE...    # verilen dosyalari denetle
    python3 scripts/ruff_baseline.py --check            # git diff origin/<base>...HEAD

Ruff her zaman `--no-fix` ile cagrilir: ruff.toml'da `fix = true` var, aksi
halde denetim dosyalari kendisi degistirir.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

BASELINE = Path(".ruff-baseline.json")


def ruff_bin() -> str:
    return os.environ.get("RUFF_BIN", "ruff")


def tracked_python_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "*.py"], capture_output=True, text=True, check=True
    )
    return [line for line in out.stdout.splitlines() if line]


def changed_python_files(base: str) -> list[str]:
    out = subprocess.run(
        [
            "git", "diff", "--name-only", "--diff-filter=ACMR",
            f"{base}...HEAD", "--", "*.py",
        ],
        capture_output=True, text=True, check=False,
    )
    return [line for line in out.stdout.splitlines() if line]


def counts(files: list[str]) -> dict[str, int]:
    if not files:
        return {}
    proc = subprocess.run(
        [ruff_bin(), "check", "--no-fix", "--output-format=concise", *files],
        capture_output=True, text=True, check=False,
    )
    result: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        path = line.split(":", 1)[0]
        if path.endswith(".py"):
            result[path] = result.get(path, 0) + 1
    return result


def read_baseline() -> dict[str, int]:
    if not BASELINE.exists():
        return {}
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def write_baseline(files: list[str]) -> int:
    found = counts(files)
    current = {path: n for path, n in sorted(found.items()) if n > 0}
    BASELINE.write_text(
        json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    total = sum(current.values())
    print(f"baseline yazildi: {len(current)} dosya, {total} ihlal -> {BASELINE}")
    return 0


def check(files: list[str]) -> int:
    baseline = read_baseline()
    found = counts(files)
    offenders: list[tuple[str, int, int]] = []
    for path in files:
        current = found.get(path, 0)
        allowed = baseline.get(path, 0)
        if current > allowed:
            offenders.append((path, allowed, current))
    total_now = sum(found.get(path, 0) for path in files)
    total_allowed = sum(baseline.get(path, 0) for path in files)
    print(f"denetlenen dosya: {len(files)}")
    print(f"ihlal: {total_now} (baseline {total_allowed})")
    if not offenders:
        improved = total_allowed - total_now
        if improved > 0:
            print(
                f"borc {improved} azaldi — baseline'i dusurmek icin: "
                "python3 scripts/ruff_baseline.py --write"
            )
        print("ratchet: yeni ihlal yok")
        return 0
    print("ratchet: borc artti — duzeltilmeli")
    for path, allowed, current in sorted(offenders):
        print(f"  {path}: {allowed} -> {current}")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="baseline'i yenile")
    mode.add_argument("--check", action="store_true", help="artisi denetle")
    parser.add_argument("files", nargs="*", help="denetlenecek dosyalar")
    parser.add_argument(
        "--base",
        default=os.environ.get("RUFF_BASELINE_BASE", "origin/19.0"),
        help="--check icin karsilastirma tabani (git diff <base>...HEAD)",
    )
    args = parser.parse_args()

    if args.write:
        return write_baseline(tracked_python_files())
    files = args.files or changed_python_files(args.base)
    if not files:
        print("python degisikligi yok")
        return 0
    return check(files)


if __name__ == "__main__":
    sys.exit(main())
