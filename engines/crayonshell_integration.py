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



CRAYONSHELL_VERBOSE_ARCHITECTURE_FILENAME = "verbose_architecture.json"
CRAYONSHELL_VERBOSE_BUSINESS_FILENAME = "verbose_business.json"


def _validate_verbose_resolution_file(path: Path) -> None:
    """Validate that a verbose-resolution JSON file is a string-to-string map."""
    if not path.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de resoluciones verbosas: {path}")

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"El archivo de resoluciones verbosas debe contener un objeto JSON: {path}"
        )

    if any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in data.items()
    ):
        raise ValueError(
            "Las claves y resoluciones de los JSON verbosos deben ser cadenas: "
            f"{path}"
        )


def publish_verbose_resolutions_to_crayonshell(
    architecture_path: str | Path,
    business_path: str | Path,
    crayonshell_root: str | Path,
) -> tuple[Path, Path]:
    """Copy both verbose-resolution maps into the configured CrayonShell/data folder."""
    sources = (
        (
            Path(architecture_path).expanduser(),
            CRAYONSHELL_VERBOSE_ARCHITECTURE_FILENAME,
        ),
        (
            Path(business_path).expanduser(),
            CRAYONSHELL_VERBOSE_BUSINESS_FILENAME,
        ),
    )
    root = Path(crayonshell_root).expanduser()

    if not root.is_dir():
        raise FileNotFoundError(f"No se encontró la carpeta de CrayonShell: {root}")

    # Validate both sources before preparing or replacing either destination.
    for source, _ in sources:
        _validate_verbose_resolution_file(source)

    destination_directory = root / CRAYONSHELL_DATA_DIRECTORY_NAME
    destination_directory.mkdir(exist_ok=True)

    staged: list[tuple[Path, Path]] = []
    try:
        for source, filename in sources:
            destination = destination_directory / filename
            if source.resolve() == destination.resolve():
                raise ValueError(
                    "El archivo de origen y el destino de CrayonShell no pueden ser el mismo."
                )

            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{filename}.",
                suffix=".tmp",
                dir=destination_directory,
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)

            staged.append((temporary_path, destination))
            shutil.copy2(source, temporary_path)

        for temporary_path, destination in staged:
            os.replace(temporary_path, destination)

        return tuple(destination for _, destination in staged)
    finally:
        for temporary_path, _ in staged:
            if temporary_path.exists():
                temporary_path.unlink()
