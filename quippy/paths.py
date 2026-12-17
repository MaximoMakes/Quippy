"""Resolve bundled resources separately from mutable game data."""
from __future__ import annotations

import os
from pathlib import Path
from shutil import copyfile


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def runtime_root() -> Path:
    override = os.environ.get("QUIPPY_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    checkout = package_dir().parent
    if (checkout / "pyproject.toml").is_file() and (checkout / "quippy").is_dir():
        return checkout
    # Installed wheels must not write data into site-packages.
    return Path.cwd()


def prepare_packs(root: Path, *, seed: bool = True) -> Path:
    """Seed a writable directory with missing built-ins, preserving local edits."""
    target = root / "packs"
    target.mkdir(parents=True, exist_ok=True)
    if seed:
        for source in sorted((package_dir() / "packs").glob("*.json")):
            dest = target / source.name
            if not dest.exists():
                copyfile(source, dest)
    return target
