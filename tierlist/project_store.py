"""Atomic local JSON persistence for Tierlist projects."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models import TierListProject


class TierListProjectStore:
    """Read and write portable Tierlist project JSON files."""

    FILE_EXTENSION = ".tierlist.json"

    @staticmethod
    def default_directory() -> Path:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            root = Path(local_app_data)
        else:
            root = Path.home() / ".local" / "share"
        return root / "AnuarySignature" / "Tierlists"

    @classmethod
    def assets_directory(cls, project_id: str) -> Path:
        """Return the managed asset folder shared by all saves of this project."""
        safe_id = "".join(
            character
            for character in str(project_id)
            if character.isalnum() or character in ("-", "_")
        )
        if not safe_id:
            raise ValueError("El proyecto no tiene un identificador válido.")
        return cls.default_directory() / "assets" / safe_id

    @classmethod
    def default_project_path(cls, title: str = "Tierlist") -> Path:
        safe_name = "".join(
            character
            if character.isalnum() or character in ("-", "_")
            else "_"
            for character in str(title)
        ).strip("_") or "Tierlist"
        return cls.default_directory() / f"{safe_name}{cls.FILE_EXTENSION}"

    @staticmethod
    def save(project: TierListProject, path: str | Path) -> Path:
        if not isinstance(project, TierListProject):
            raise TypeError("project debe ser TierListProject.")
        destination = Path(path).expanduser()
        if destination.suffix.lower() != ".json":
            destination = destination.with_name(
                destination.name + TierListProjectStore.FILE_EXTENSION
            )
        destination.parent.mkdir(parents=True, exist_ok=True)

        payload = json.dumps(
            project.to_dict(),
            ensure_ascii=False,
            indent=2,
        ) + "\n"

        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, destination)
            temp_path = None
            return destination
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def load(path: str | Path) -> TierListProject:
        source = Path(path).expanduser()
        with source.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        return TierListProject.from_dict(value)
