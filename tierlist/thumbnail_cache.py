"""Asynchronous thumbnail decoding with a bounded in-memory QImage cache."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QSize, QThreadPool, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader


class _ThumbnailSignals(QObject):
    loaded = pyqtSignal(str, str, QImage)


class _ThumbnailTask(QRunnable):
    def __init__(self, path: str, cache_key: str) -> None:
        super().__init__()
        self.path = path
        self.cache_key = cache_key
        self.signals = _ThumbnailSignals()

    def run(self) -> None:
        image = QImage()
        try:
            reader = QImageReader(self.path)
            reader.setAutoTransform(True)
            original_size = reader.size()
            if (
                original_size.isValid()
                and original_size.width() * original_size.height() > 80_000_000
            ):
                raise ValueError("La imagen excede el máximo de 80 megapíxeles.")
            if original_size.isValid():
                scale = min(
                    72 / max(1, original_size.width()),
                    54 / max(1, original_size.height()),
                    1.0,
                )
                reader.setScaledSize(
                    QSize(
                        max(1, int(original_size.width() * scale)),
                        max(1, int(original_size.height() * scale)),
                    )
                )
            image = reader.read()
            if not image.isNull() and (
                image.width() > 72 or image.height() > 54
            ):
                image = image.scaled(
                    QSize(72, 54),
                    aspectRatioMode=Qt.AspectRatioMode.KeepAspectRatio,
                    transformMode=Qt.TransformationMode.SmoothTransformation,
                )
        except Exception:
            image = QImage()
        self.signals.loaded.emit(self.path, self.cache_key, image)


class ThumbnailService(QObject):
    """Deduplicate image decoding and cache thumbnails by path and file metadata."""

    thumbnail_ready = pyqtSignal(str, QImage)

    def __init__(
        self,
        parent: QObject | None = None,
        max_entries: int = 512,
    ) -> None:
        super().__init__(parent)
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._pending: set[str] = set()
        self._tasks: dict[str, _ThumbnailTask] = {}
        self._max_entries = max(16, int(max_entries))
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)

    @staticmethod
    def _cache_key(path: str) -> str:
        source = Path(path).expanduser()
        try:
            stat = source.stat()
            return f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|72x54"
        except OSError:
            return f"{source}|missing|72x54"

    def request(self, path: str) -> None:
        path = str(path or "").strip()
        if not path:
            return
        key = self._cache_key(path)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            self.thumbnail_ready.emit(path, cached.copy())
            return
        if key in self._pending:
            return

        task = _ThumbnailTask(path, key)
        task.signals.loaded.connect(self._on_loaded)
        self._pending.add(key)
        self._tasks[key] = task
        self._pool.start(task)

    def _on_loaded(self, path: str, cache_key: str, image: QImage) -> None:
        self._pending.discard(cache_key)
        self._tasks.pop(cache_key, None)
        if not image.isNull():
            self._cache[cache_key] = image.copy()
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)
        self.thumbnail_ready.emit(path, image.copy())

    def invalidate(self, path: str | None = None) -> None:
        if path is None:
            self._cache.clear()
            return
        normalized = str(Path(path).expanduser())
        for key in list(self._cache):
            if key.split("|", 1)[0] == normalized:
                self._cache.pop(key, None)

    def cache_info(self) -> dict[str, int]:
        return {
            "entries": len(self._cache),
            "pending": len(self._pending),
            "max_entries": self._max_entries,
        }
