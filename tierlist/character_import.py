"""Read the full character collection for Tierlist without modifying credentials."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal


class CharacterScanSignals(QObject):
    completed = pyqtSignal(object, str)


class CharacterResourceScanTask(QRunnable):
    """Enumerate all on-disk character folders and resolve one selected icon field."""

    def __init__(
        self,
        base_path: str,
        icon_field: str,
        assets_directory: str | None = None,
    ) -> None:
        super().__init__()
        self.base_path = Path(base_path).expanduser()
        self.assets_directory = (
            Path(assets_directory).expanduser()
            if assets_directory
            else None
        )
        self.icon_field = (
            "icon_snd_path" if icon_field == "icon_snd_path" else "icon_path"
        )
        self.signals = CharacterScanSignals()

    def run(self) -> None:
        try:
            characters = self._scan()
        except Exception as error:
            self.signals.completed.emit([], str(error))
            return
        self.signals.completed.emit(characters, "")

    def _scan(self) -> list[dict]:
        if not self.base_path.is_dir():
            raise FileNotFoundError(
                f"No existe la carpeta dependiente: {self.base_path}"
            )

        found: list[dict] = []
        year_dirs = sorted(
            (
                path
                for path in self.base_path.iterdir()
                if path.is_dir() and path.name.isdigit() and len(path.name) == 4
            ),
            key=lambda path: int(path.name),
        )
        for year_dir in year_dirs:
            year = int(year_dir.name)
            prefix = f"{max(0, year - 2003):02d}"
            album_dir = year_dir / f"{prefix}. album"
            if not album_dir.is_dir():
                continue

            try:
                character_dirs = sorted(
                    (
                        path
                        for path in album_dir.iterdir()
                        if path.is_dir() and path.name.startswith(f"{prefix}. ")
                    ),
                    key=lambda path: path.name.casefold(),
                )
            except OSError:
                continue

            for character_dir in character_dirs:
                raw_name = character_dir.name[len(prefix) + 2:]
                if raw_name.count(";") != 4:
                    continue
                parts = raw_name.split(";")
                try:
                    position = int(parts[0])
                except ValueError:
                    position = 0
                folder_alterego = parts[1].strip()
                folder_name = parts[2].strip()

                credential_path = self._find_credential(
                    character_dir,
                    folder_name,
                )
                credential_data: dict = {}
                if credential_path is not None:
                    try:
                        payload = json.loads(
                            credential_path.read_text(encoding="utf-8")
                        )
                        if isinstance(payload, dict):
                            candidate = payload.get("character_data", {})
                            if isinstance(candidate, dict):
                                credential_data = candidate
                    except (OSError, ValueError, json.JSONDecodeError):
                        credential_data = {}

                name = str(credential_data.get("name") or folder_name).strip()
                alterego = str(
                    credential_data.get("alterego") or folder_alterego
                ).strip()
                raw_icon = str(
                    credential_data.get(self.icon_field) or ""
                ).strip()
                image_path = ""
                if raw_icon:
                    candidate = Path(raw_icon).expanduser()
                    if not candidate.is_absolute():
                        candidate = character_dir / candidate
                    if candidate.is_file():
                        source_image = candidate.resolve()
                        if self.assets_directory is not None:
                            self.assets_directory.mkdir(
                                parents=True,
                                exist_ok=True,
                            )
                            stable_key = (
                                f"{year}:{character_dir.name}:{self.icon_field}"
                            )
                            digest = hashlib.sha256(
                                stable_key.encode("utf-8")
                            ).hexdigest()[:24]
                            target_image = (
                                self.assets_directory
                                / f"character-{digest}{source_image.suffix.lower()}"
                            )
                            shutil.copy2(source_image, target_image)
                            image_path = str(target_image.resolve())
                        else:
                            image_path = str(source_image)

                found.append(
                    {
                        "year": year,
                        "position": position,
                        "name": name,
                        "alterego": alterego,
                        "folder_name": character_dir.name,
                        "character_json_path": (
                            str(credential_path.resolve())
                            if credential_path is not None
                            else ""
                        ),
                        "image_path": image_path,
                        "icon_field": self.icon_field,
                    }
                )

        found.sort(
            key=lambda item: (
                item["year"],
                item["position"],
                item["name"].casefold(),
                item["folder_name"].casefold(),
            )
        )
        return found

    @staticmethod
    def _find_credential(
        character_dir: Path,
        character_name: str,
    ) -> Path | None:
        expected = character_dir / f"__{character_name}__.json"
        if expected.is_file():
            return expected
        candidates = sorted(
            path
            for path in character_dir.glob("__*.json")
            if path.is_file()
        )
        return candidates[0] if candidates else None
