"""Background import and validation for Tierlist image assets."""

from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from PyQt6.QtCore import QBuffer, QIODevice, QObject, QRunnable, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader


MAX_REMOTE_IMAGE_BYTES = 20 * 1024 * 1024
ALLOWED_IMAGE_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"
}


class ImageImportSignals(QObject):
    completed = pyqtSignal(str, str, str, str)


class ImageImportTask(QRunnable):
    """Copy or download an image, validate it and publish an app-owned asset."""

    def __init__(
        self,
        task_id: str,
        source: str,
        destination_directory: str,
        source_kind: str,
    ) -> None:
        super().__init__()
        self.task_id = task_id
        self.source = source
        self.destination_directory = Path(destination_directory)
        self.source_kind = source_kind
        self.signals = ImageImportSignals()

    def run(self) -> None:
        destination: Path | None = None
        try:
            self.destination_directory.mkdir(parents=True, exist_ok=True)
            if self.source_kind == "external":
                destination = self._copy_external_file()
            elif self.source_kind == "url":
                destination = self._download_remote_image()
            else:
                raise ValueError("Tipo de importación de imagen desconocido.")

            reader = QImageReader(str(destination))
            reader.setAutoTransform(True)
            dimensions = reader.size()
            if (
                dimensions.isValid()
                and dimensions.width() * dimensions.height() > 80_000_000
            ):
                raise ValueError("La imagen excede el máximo de 80 megapíxeles.")
            validated = reader.read()
            if validated.isNull():
                raise ValueError("El archivo no contiene una imagen compatible.")
        except Exception as error:
            if destination is not None:
                try:
                    destination.unlink(missing_ok=True)
                except OSError:
                    pass
            self.signals.completed.emit(
                self.task_id,
                "",
                self.source,
                str(error),
            )
            return

        self.signals.completed.emit(
            self.task_id,
            str(destination.resolve()),
            self.source,
            "",
        )

    def _copy_external_file(self) -> Path:
        source_path = Path(self.source).expanduser()
        if not source_path.is_file():
            raise FileNotFoundError(f"No existe la imagen: {source_path}")
        suffix = source_path.suffix.lower()
        if suffix not in ALLOWED_IMAGE_SUFFIXES:
            raise ValueError("La extensión del archivo no está admitida.")
        target = self.destination_directory / f"{uuid4().hex}{suffix}"
        shutil.copy2(source_path, target)
        return target

    def _download_remote_image(self) -> Path:
        parsed = urlparse(self.source.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Solo se admiten direcciones HTTP o HTTPS.")

        request = urllib.request.Request(
            self.source.strip(),
            headers={"User-Agent": "AnuarySignature-Tierlist/1.0"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            final_url = urlparse(response.geturl())
            if final_url.scheme.lower() not in {"http", "https"}:
                raise ValueError("La redirección terminó en un protocolo no admitido.")

            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_REMOTE_IMAGE_BYTES:
                    raise ValueError("La imagen supera el límite de 20 MB.")
                chunks.append(chunk)

        image_data = b"".join(chunks)
        buffer = QBuffer()
        buffer.setData(image_data)
        if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
            raise OSError("No se pudo leer el contenido de la imagen.")
        reader = QImageReader(buffer)
        reader.setAutoTransform(True)
        dimensions = reader.size()
        if (
            dimensions.isValid()
            and dimensions.width() * dimensions.height() > 80_000_000
        ):
            raise ValueError("La imagen excede el máximo de 80 megapíxeles.")
        image = reader.read()
        buffer.close()
        if image.isNull():
            raise ValueError("La URL no devolvió una imagen compatible.")

        target = self.destination_directory / f"{uuid4().hex}.png"
        if not image.save(str(target), "PNG"):
            raise OSError("No se pudo guardar la imagen descargada.")
        return target
