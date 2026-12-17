"""Content pack loader, validator, deduplicator, and manager (Phase 8 & Phase 14)."""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Any

from .schema import PackManifest, PromptEntry, TriviaEntry


def normalize_prompt(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


class ContentManager:
    def __init__(self, packs_dir: Path) -> None:
        self.packs_dir = packs_dir
        self.packs_dir.mkdir(parents=True, exist_ok=True)
        self.prompts: dict[str, list[PromptEntry]] = {}
        self.manifests: dict[str, PackManifest] = {}
        self.trivia: list[TriviaEntry] = []
        self.load_all()

    def load_all(self) -> None:
        self.prompts.clear()
        self.manifests.clear()
        self.trivia.clear()

        for path in sorted(self.packs_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if path.name == "trivia.json":
                for item in data.get("entries", []):
                    self.trivia.append(
                        TriviaEntry(
                            id=str(item["id"]),
                            question=str(item["question"]),
                            correct_answer=str(item["correct_answer"]),
                            decoy_hints=list(item.get("decoy_hints", [])),
                            category=str(item.get("category", "general")),
                            rating=str(item.get("rating", "family")),
                            verified=bool(item.get("verified", True)),
                        )
                    )
                continue

            pack_id = str(data.get("id", path.stem))
            entries = [PromptEntry.from_dict(e) for e in data.get("entries", []) if e.get("text")]
            self.prompts[pack_id] = entries
            self.manifests[pack_id] = PackManifest(
                schema_version=int(data.get("schema_version", 1)),
                id=pack_id,
                name=str(data.get("name", path.stem.replace("_", " ").title())),
                version=str(data.get("version", "1.0.0")),
                author=str(data.get("author", "Quippy")),
                license=str(data.get("license", "CC0-1.0")),
                description=str(data.get("description", "")),
                modes=list(data.get("modes", ["classic"])),
                rating=str(data.get("rating", "family")),
                entries_count=len(entries),
            )

    def list_packs(self, include_mature: bool = False) -> list[dict[str, Any]]:
        out = []
        for pid, m in self.manifests.items():
            if not include_mature and m.rating == "mature":
                continue
            active = sum(
                1
                for e in self.prompts.get(pid, [])
                if e.enabled and e.mode == "classic" and (include_mature or e.rating != "mature")
            )
            out.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "rating": m.rating,
                    "active": active,
                    "total": len(self.prompts.get(pid, [])),
                    "license": m.license,
                    "description": m.description,
                }
            )
        mixed = self.get_prompts_for_pack("all", include_mature)
        if mixed:
            out.insert(0, {"id": "all", "name": "All Classic themes", "rating": "family",
                           "active": len(mixed), "total": len(mixed),
                           "description": "A shuffled, deduplicated mix of every eligible Classic prompt pack."})
        return out

    def get_prompts_for_pack(
        self, pack_id: str, include_mature: bool = False, mode: str = "classic"
    ) -> list[str]:
        pool: list[PromptEntry] = []
        for pid in (self.prompts if pack_id == "all" else [pack_id]):
            manifest = self.manifests.get(pid)
            if manifest and manifest.rating == "mature" and not include_mature:
                continue
            pool.extend(self.prompts.get(pid, []))
        seen = set()
        result = []
        for e in pool:
            if not e.enabled or (not include_mature and e.rating == "mature") or (e.mode != mode and mode != "any"):
                continue
            key = " ".join(e.text.casefold().split())
            if key and key not in seen:
                seen.add(key)
                result.append(e.text)
        return result

    def total_prompt_count(self) -> int:
        return sum(len(v) for v in self.prompts.values())

    def find_duplicates(self) -> list[tuple[str, str]]:
        seen: dict[str, str] = {}
        dups: list[tuple[str, str]] = []
        for pid, entries in self.prompts.items():
            for e in entries:
                norm = normalize_prompt(e.text)
                if norm in seen:
                    dups.append((seen[norm], f"{pid}:{e.id}"))
                else:
                    seen[norm] = f"{pid}:{e.id}"
        return dups

    def add_prompt(self, pack_id: str, text: str, rating: str = "family") -> PromptEntry:
        clean = " ".join(text.strip().split())[:120]
        if not clean:
            raise ValueError("Prompt text cannot be empty")
        entries = self.prompts.setdefault(pack_id, [])
        entry = PromptEntry(
            id=f"{pack_id}_custom_{len(entries) + 1:05d}",
            mode="classic",
            text=clean,
            category=pack_id,
            rating=rating,
        )
        entries.insert(0, entry)
        self._save_pack(pack_id)
        return entry

    def toggle_prompt(self, pack_id: str, index: int) -> bool:
        entries = self.prompts.get(pack_id, [])
        if not (0 <= index < len(entries)):
            return False
        entries[index].enabled = not entries[index].enabled
        self._save_pack(pack_id)
        return True

    def delete_prompt(self, pack_id: str, index: int) -> bool:
        entries = self.prompts.get(pack_id, [])
        if not (0 <= index < len(entries)):
            return False
        entries.pop(index)
        self._save_pack(pack_id)
        return True

    def _save_pack(self, pack_id: str) -> None:
        m = self.manifests.get(pack_id)
        entries = self.prompts.get(pack_id, [])
        payload = {
            "schema_version": m.schema_version if m else 1,
            "id": pack_id,
            "name": m.name if m else pack_id.replace("_", " ").title(),
            "version": m.version if m else "1.0.0",
            "author": m.author if m else "Custom",
            "license": m.license if m else "CC0-1.0",
            "rating": m.rating if m else "family",
            "entries": [e.to_dict() for e in entries],
        }
        (self.packs_dir / f"{pack_id}.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )

    def import_legacy_txt(self, txt_path: Path, pack_id: str = "legacy_import") -> int:
        lines = txt_path.read_text(encoding="utf-8").splitlines()
        added = 0
        entries = self.prompts.setdefault(pack_id, [])
        seen = {normalize_prompt(e.text) for e in entries}
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            enabled = True
            if line.startswith("[OFF]"):
                enabled = False
                line = line[5:].strip()
            norm = normalize_prompt(line)
            if not line or norm in seen:
                continue
            seen.add(norm)
            entries.append(
                PromptEntry(
                    id=f"{pack_id}_{len(entries) + 1:05d}",
                    mode="classic",
                    text=line,
                    category=pack_id,
                    enabled=enabled,
                )
            )
            added += 1
        if added:
            self._save_pack(pack_id)
        return added

    def import_mod_zip(self, zip_path: Path, max_bytes: int = 5 * 1024 * 1024) -> dict[str, Any]:
        """Safely validate and import a declarative Phase 14 mod pack (.zip)."""
        if zip_path.stat().st_size > max_bytes:
            raise ValueError("Mod pack archive exceeds maximum allowed size (5 MB)")

        with zipfile.ZipFile(zip_path, "r") as zf:
            total_uncompressed = 0
            for info in zf.infolist():
                # Reject path traversal
                if info.filename.startswith("/") or ".." in Path(info.filename).parts:
                    raise ValueError(f"Unsafe archive path: {info.filename}")
                # Reject executable/script files
                if Path(info.filename).suffix.lower() in (".py", ".js", ".sh", ".exe", ".bat", ".dll"):
                    raise ValueError(f"Executable scripts not allowed in mod packs: {info.filename}")
                total_uncompressed += info.file_size
                if total_uncompressed > max_bytes * 2:
                    raise ValueError("Decompressed mod pack exceeds safety limit")

            if "manifest.json" not in zf.namelist():
                raise ValueError("Missing manifest.json in mod pack")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            pack_id = re.sub(r"[^a-z0-9_-]+", "", str(manifest.get("id", "")).lower())
            if not pack_id:
                raise ValueError("Invalid pack id in manifest.json")

            imported_entries: list[PromptEntry] = []
            for name in zf.namelist():
                if name.startswith("prompts/") and name.endswith(".json"):
                    pdata = json.loads(zf.read(name).decode("utf-8"))
                    for raw_e in pdata.get("entries", []):
                        imported_entries.append(PromptEntry.from_dict(raw_e))

            self.manifests[pack_id] = PackManifest(
                schema_version=int(manifest.get("schema_version", 1)),
                id=pack_id,
                name=str(manifest.get("name", pack_id)),
                version=str(manifest.get("version", "1.0.0")),
                author=str(manifest.get("author", "Community")),
                license=str(manifest.get("license", "CC-BY-4.0")),
                description=str(manifest.get("description", "")),
                rating=str(manifest.get("rating", "family")),
                entries_count=len(imported_entries),
            )
            self.prompts[pack_id] = imported_entries
            self._save_pack(pack_id)
            return {"id": pack_id, "name": self.manifests[pack_id].name, "entries": len(imported_entries)}
