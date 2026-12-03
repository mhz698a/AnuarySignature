"""Fast image-picker location handling for character asset selection.

Never default to a character folder on the dependent drive: Windows Shell may
enumerate every image and its metadata before showing the native picker.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


IMAGE_PICKER_LAST_DIRECTORY_KEY = "character_image_picker_last_directory"


def _normalised_absolute_path(value: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.path.expanduser(os.fspath(value))))


def _is_within_directory(path: Path, directory: Path | None) -> bool:
    if directory is None:
        return False
    try:
        candidate = _normalised_absolute_path(path)
        root = _normalised_absolute_path(directory)
        return os.path.commonpath((candidate, root)) == root
    except (OSError, ValueError):
        return False


def get_image_picker_start_directory(
    settings: Any,
    pictures_directory: str | Path | None = None,
    home_directory: str | Path | None = None,
    dependent_root: str | Path | None = None,
) -> str:
    """Choose a safe starting path without performing filesystem enumeration."""
    remembered = str(
        settings.value(IMAGE_PICKER_LAST_DIRECTORY_KEY, "") or ""
    ).strip()
    system_drive = os.environ.get("SystemDrive", "C:")
    candidates = (
        remembered,
        str(pictures_directory or "").strip(),
        str(home_directory or Path.home()).strip(),
        str(Path(os.environ.get("TEMP", ""))).strip(),
        str(Path(system_drive) / os.sep),
    )

    for raw_path in candidates:
        if not raw_path:
            continue
        candidate = Path(raw_path).expanduser()
        if _is_within_directory(
            candidate, Path(dependent_root) if dependent_root else None
        ):
            continue
        return str(candidate)

    return str(Path(system_drive) / os.sep)


def remember_image_picker_directory(
    settings: Any,
    selected_file: str | Path,
    dependent_root: str | Path | None = None,
) -> bool:
    """Remember an external image folder; never persist a dependent-drive folder."""
    selected_path = Path(selected_file).expanduser()
    directory = selected_path if selected_path.is_dir() else selected_path.parent
    if _is_within_directory(
        directory, Path(dependent_root) if dependent_root else None
    ):
        return False

    settings.setValue(IMAGE_PICKER_LAST_DIRECTORY_KEY, str(directory))
    return True
