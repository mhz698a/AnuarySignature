"""Publish AnuarySignature infrastructure data for the local CrayonShell profile."""

import json
import os
import shutil
import tempfile
from pathlib import Path

CRAYONSHELL_ROOT_PATH_KEY = "crayonshell_root_path"
CRAYONSHELL_DATA_DIRECTORY_NAME = "data"
CRAYONSHELL_INFRASTRUCTURE_FILENAME = "infrastructure.json"


def publish_infrastructure_to_crayonshell(
    infrastructure_path: str | Path,
    crayonshell_root: str | Path,
) -> Path:
    """Validate and atomically copy infrastructure.json into CrayonShell/data."""
    source = Path(infrastructure_path).expanduser()
    root = Path(crayonshell_root).expanduser()

    if not source.is_file():
        raise FileNotFoundError(f"No se encontró infrastructure.json: {source}")
    if not root.is_dir():
        raise FileNotFoundError(f"No se encontró la carpeta de CrayonShell: {root}")

    destination_directory = root / CRAYONSHELL_DATA_DIRECTORY_NAME
    destination_directory.mkdir(exist_ok=True)
    destination = destination_directory / CRAYONSHELL_INFRASTRUCTURE_FILENAME
    if source.resolve() == destination.resolve():
        raise ValueError("El archivo de origen y el destino de CrayonShell no pueden ser el mismo.")

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".infrastructure.",
            suffix=".tmp",
            dir=destination_directory,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

        shutil.copy2(source, temporary_path)
        with temporary_path.open("r", encoding="utf-8") as file:
            infrastructure = json.load(file)
        if not isinstance(infrastructure, list):
            raise ValueError("La raíz de infrastructure.json debe ser una lista.")

        os.replace(temporary_path, destination)
        temporary_path = None
        return destination
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
