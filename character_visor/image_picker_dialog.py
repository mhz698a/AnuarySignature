"""Visual, cancellable image picker with progressive thumbnail loading."""
from __future__ import annotations

import ctypes
import os
import re
import stat
import threading
from functools import cmp_to_key
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from domain_visor.theme import Theme


IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
_ACTIVE_PICKER_WORKERS: set["ImageThumbnailWorker"] = set()


# Use the same logical, case-insensitive comparison as the Windows shell for
# the default Name-ascending view. Numeric runs are compared as numbers.
_SHLWAPI = None
_STR_CMP_LOGICAL_W = None
if os.name == "nt":
    try:
        _SHLWAPI = ctypes.WinDLL("shlwapi", use_last_error=True)
        _STR_CMP_LOGICAL_W = _SHLWAPI.StrCmpLogicalW
        _STR_CMP_LOGICAL_W.argtypes = (
            ctypes.c_wchar_p,
            ctypes.c_wchar_p,
        )
        _STR_CMP_LOGICAL_W.restype = ctypes.c_int
    except (AttributeError, OSError):
        _SHLWAPI = None
        _STR_CMP_LOGICAL_W = None


def _natural_name_key(name: str) -> tuple:
    """Portable fallback matching Windows' numeric, case-insensitive order."""
    return tuple(
        (1, int(part)) if part.isdigit() else (0, part.casefold())
        for part in re.split(r"(\d+)", name)
    )


def _compare_windows_names(left: str, right: str) -> int:
    """Compare names with Windows Explorer-style logical ordering."""
    if _STR_CMP_LOGICAL_W is not None:
        comparison = int(_STR_CMP_LOGICAL_W(left, right))
        if comparison:
            return -1 if comparison < 0 else 1

    left_key = _natural_name_key(left)
    right_key = _natural_name_key(right)
    return (left_key > right_key) - (left_key < right_key)


def _compare_picker_entries(left: tuple, right: tuple) -> int:
    """Sort directories first, then names in Windows logical order.

    Entry shape: (is_file, name, path, is_directory).
    """
    directory_group = int(bool(left[0])) - int(bool(right[0]))
    if directory_group:
        return directory_group
    return _compare_windows_names(str(left[1]), str(right[1]))


def _is_plain_directory(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return False
    if getattr(info, "st_file_attributes", 0) & 0x400:
        return False
    return stat.S_ISDIR(info.st_mode)


def _read_preview(path: Path, limit: int = 512) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    source_size = reader.size()
    if source_size.isValid():
        target = source_size.scaled(
            QSize(limit, limit),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        reader.setScaledSize(target)
    return reader.read()


class ImageThumbnailWorker(QThread):
    # Item placeholders are emitted in final Explorer order before thumbnails.
    item_found = pyqtSignal(int, str, bool)
    thumbnail_found = pyqtSignal(int, str, object)
    item_removed = pyqtSignal(int, str)
    scan_progress = pyqtSignal(int, int, int)
    scan_finished = pyqtSignal(int, int, str)

    def __init__(self, directory: Path, generation: int):
        super().__init__()
        self.directory = Path(directory)
        self.generation = int(generation)
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        count = 0
        error_message = ""
        try:
            # Only inspect the current directory. No recursive traversal.
            if not _is_plain_directory(self.directory):
                raise NotADirectoryError(str(self.directory))
            entries = []
            for path in self.directory.iterdir():
                if self._cancel.is_set():
                    return
                try:
                    info = path.lstat()
                except OSError:
                    continue
                if stat.S_ISLNK(info.st_mode):
                    continue
                if getattr(info, "st_file_attributes", 0) & 0x400:
                    continue
                is_directory = stat.S_ISDIR(info.st_mode)
                is_regular_file = stat.S_ISREG(info.st_mode)
                if is_directory or (
                    is_regular_file
                    and path.suffix.lower() in IMAGE_EXTENSIONS
                ):
                    entries.append(
                        (not is_directory, path.name.casefold(), path, is_directory)
                    )

            # Match Explorer's visual progression: first publish every name
            # and its stable grid position in final order, then decode image
            # previews independently. A slow thumbnail can never move later
            # entries ahead of an earlier name.
            entries.sort(key=cmp_to_key(_compare_picker_entries))
            total = len(entries)
            completed = 0
            self.scan_progress.emit(self.generation, completed, total)
            image_entries = []
            for _file_sort, _name_sort, path, is_directory in entries:
                if self._cancel.is_set():
                    return
                self.item_found.emit(
                    self.generation, str(path), bool(is_directory)
                )
                if is_directory:
                    count += 1
                    completed += 1
                    self.scan_progress.emit(
                        self.generation, completed, total
                    )
                else:
                    image_entries.append(path)

            # Thumbnail decoding starts only after the ordered placeholders
            # have all reached the GUI. The GUI updates the existing item.
            for path in image_entries:
                if self._cancel.is_set():
                    return
                try:
                    image = _read_preview(path)
                except OSError:
                    image = QImage()
                if image.isNull():
                    self.item_removed.emit(self.generation, str(path))
                else:
                    self.thumbnail_found.emit(
                        self.generation, str(path), image
                    )
                    count += 1
                completed += 1
                self.scan_progress.emit(
                    self.generation, completed, total
                )
        except OSError as error:
            error_message = str(error)
        if not self._cancel.is_set():
            self.scan_finished.emit(self.generation, count, error_message)


class CharacterImagePickerDialog(QDialog):
    """Browse images as thumbnails, with a larger preview before selection."""

    def __init__(
        self,
        parent: QWidget | None = None,
        title: str = "Elegir imagen",
        start_directory: str | Path | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(920, 620)
        self.resize(1080, 720)
        self.selected_path: Path | None = None
        self._generation = 0
        self._workers: set[ImageThumbnailWorker] = set()
        self._preview_images: dict[str, QImage] = {}
        self._items_by_path: dict[str, QListWidgetItem] = {}
        self._directory_icons: dict[str, QIcon] = {}

        self.setStyleSheet(f"""
            QDialog, QWidget {{
                background-color: {Theme.APP_BACKGROUND};
                color: {Theme.TEXT_WHITE};
                font-family: Arial;
                font-size: 11px;
            }}
            QLineEdit {{
                background: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px;
                color: #ffffff;
            }}
            QPushButton {{
                background: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px 12px;
                color: #ffffff;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background: #3e3e42;
                border-color: #85c1e9;
            }}
            QListWidget {{
                background: #202020;
                border: 1px solid #444444;
                color: #ffffff;
                outline: 0;
            }}
            QListWidget::item {{
                padding: 5px;
                border: 1px solid transparent;
            }}
            QListWidget::item:selected {{
                background: #303b48;
                border: 1px solid #85c1e9;
            }}
            QLabel#imagePreview {{
                background: #151515;
                border: 1px solid #444444;
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        navigation = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(self._navigate_from_text)
        self.up_button = QPushButton("Arriba")
        self.up_button.clicked.connect(self._navigate_up)
        self.browse_button = QPushButton("Elegir carpeta")
        self.browse_button.clicked.connect(self._browse_directory)
        self.reload_button = QPushButton("Recargar")
        self.reload_button.clicked.connect(lambda: self.load_directory(self.current_directory))
        navigation.addWidget(self.path_edit, 1)
        navigation.addWidget(self.up_button)
        navigation.addWidget(self.browse_button)
        navigation.addWidget(self.reload_button)
        root.addLayout(navigation)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.image_list = QListWidget(splitter)
        self.image_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.image_list.setMovement(QListWidget.Movement.Static)
        self.image_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.image_list.setFlow(QListWidget.Flow.LeftToRight)
        self.image_list.setWrapping(True)
        self.image_list.setIconSize(QSize(92, 92))
        self.image_list.setGridSize(QSize(128, 132))
        self.image_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.image_list.currentItemChanged.connect(self._selection_changed)
        self.image_list.itemDoubleClicked.connect(self._item_double_clicked)

        preview_panel = QWidget(splitter)
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(10, 6, 6, 6)
        self.preview = QLabel("Selecciona una imagen para ver la vista previa")
        self.preview.setObjectName("imagePreview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(300, 300)
        self.preview.setWordWrap(True)
        self.preview_name = QLabel("")
        self.preview_name.setWordWrap(True)
        self.preview_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_layout_status = QLabel("Las miniaturas se cargan progresivamente.")
        self.preview_layout_status.setWordWrap(True)
        preview_layout.addWidget(self.preview, 1)
        preview_layout.addWidget(self.preview_name)
        preview_layout.addWidget(self.preview_layout_status)
        splitter.addWidget(self.image_list)
        splitter.addWidget(preview_panel)
        splitter.setSizes([650, 380])
        root.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.status_label = QLabel("Preparando carpeta…")
        self.status_label.setWordWrap(True)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.reject)
        self.choose_button = QPushButton("Seleccionar imagen")
        self.choose_button.setEnabled(False)
        self.choose_button.clicked.connect(self._accept_selection)
        footer.addWidget(self.status_label, 1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.choose_button)
        root.addLayout(footer)

        self.current_directory = Path(start_directory or Path.home()).expanduser()
        self.load_directory(self.current_directory)

    def load_directory(self, directory: str | Path) -> None:
        # Resolve the path lexically only; directory checks and enumeration
        # run in ImageThumbnailWorker, never in the GUI thread.
        target = Path(os.path.abspath(str(Path(directory).expanduser())))

        self._generation += 1
        generation = self._generation
        for worker in tuple(self._workers):
            worker.cancel()

        self.current_directory = target
        self.path_edit.setText(str(target))
        self.image_list.clear()
        self._preview_images.clear()
        self._items_by_path.clear()
        self.selected_path = None
        self.preview.clear()
        self.preview.setText("Cargando miniaturas…")
        self.preview_name.clear()
        self.choose_button.setEnabled(False)
        self.status_label.setText("Leyendo únicamente esta carpeta…")
        self.up_button.setEnabled(target.parent != target)

        worker = ImageThumbnailWorker(target, generation)
        self._workers.add(worker)
        _ACTIVE_PICKER_WORKERS.add(worker)
        worker.item_found.connect(self._on_item_found)
        worker.thumbnail_found.connect(self._on_thumbnail_found)
        worker.item_removed.connect(self._on_item_removed)
        worker.scan_progress.connect(self._on_scan_progress)
        worker.scan_finished.connect(self._on_scan_finished)
        worker.finished.connect(self._worker_finished)
        worker.finished.connect(
            lambda current=worker: _ACTIVE_PICKER_WORKERS.discard(current)
        )
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _worker_finished(self) -> None:
        worker = self.sender()
        if worker is not None:
            self._workers.discard(worker)

    def _on_item_found(
        self,
        generation: int,
        path_value: str,
        is_directory: bool,
    ) -> None:
        if generation != self._generation:
            return
        path = Path(path_value)
        item = QListWidgetItem(path.name)
        item.setData(Qt.ItemDataRole.UserRole, path_value)
        item.setData(Qt.ItemDataRole.UserRole + 1, bool(is_directory))
        if is_directory:
            icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
            item.setIcon(icon)
            item.setToolTip("Abrir carpeta")
        else:
            # A neutral file icon keeps the cell visible while the real
            # thumbnail is still being decoded in the worker thread.
            icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
            item.setIcon(icon)
            item.setToolTip(path.name)
        self._items_by_path[path_value] = item
        self.image_list.addItem(item)

    def _on_thumbnail_found(
        self,
        generation: int,
        path_value: str,
        image: QImage,
    ) -> None:
        if generation != self._generation or image.isNull():
            return
        item = self._items_by_path.get(path_value)
        if item is None:
            return

        preview = QImage(image)
        self._preview_images[path_value] = preview
        thumb = preview.scaled(
            QSize(92, 92),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        item.setIcon(QIcon(QPixmap.fromImage(thumb)))
        if self.image_list.currentItem() is item:
            self._selection_changed(item, None)

    def _on_item_removed(self, generation: int, path_value: str) -> None:
        if generation != self._generation:
            return
        item = self._items_by_path.pop(path_value, None)
        if item is None:
            return
        self._preview_images.pop(path_value, None)
        row = self.image_list.row(item)
        if row >= 0:
            self.image_list.takeItem(row)

    def _on_scan_progress(
        self,
        generation: int,
        completed: int,
        total: int,
    ) -> None:
        if generation != self._generation:
            return
        self.status_label.setText(
            f"[{completed}/{total}] Leyendo únicamente esta carpeta…"
        )

    def _on_scan_finished(self, generation: int, count: int, error: str) -> None:
        if generation != self._generation:
            return
        if error:
            self.status_label.setText(f"No se pudo leer la carpeta: {error}")
        elif count:
            self.status_label.setText(
                f"{count} elementos visibles. Doble clic en una carpeta para entrar."
            )
        else:
            self.status_label.setText("No hay imágenes compatibles en esta carpeta.")
        if self.image_list.currentItem() is None:
            self.preview.setText("Selecciona una imagen para ver la vista previa")

    def _selection_changed(self, current, _previous) -> None:
        self.selected_path = None
        self.choose_button.setEnabled(False)
        if current is None:
            self.preview.clear()
            self.preview_name.clear()
            self.preview.setText("Selecciona una imagen para ver la vista previa")
            return

        raw_path = str(current.data(Qt.ItemDataRole.UserRole) or "")
        if current.data(Qt.ItemDataRole.UserRole + 1):
            self.preview.clear()
            self.preview.setText("Carpeta. Doble clic para abrir.")
            self.preview_name.setText(raw_path)
            return

        image = self._preview_images.get(raw_path)
        if image is None or image.isNull():
            return
        self.selected_path = Path(raw_path)
        pixmap = QPixmap.fromImage(image)
        self.preview.setPixmap(
            pixmap.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.preview_name.setText(Path(raw_path).name)
        self.choose_button.setEnabled(True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        current = self.image_list.currentItem()
        if current is not None and not current.data(Qt.ItemDataRole.UserRole + 1):
            self._selection_changed(current, None)

    def _item_double_clicked(self, item: QListWidgetItem) -> None:
        path_value = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if item.data(Qt.ItemDataRole.UserRole + 1):
            self.load_directory(path_value)
        else:
            self._accept_selection()

    def _accept_selection(self) -> None:
        if self.selected_path is None:
            return
        self.accept()

    def _navigate_from_text(self) -> None:
        self.load_directory(self.path_edit.text().strip())

    def _navigate_up(self) -> None:
        parent = self.current_directory.parent
        if parent != self.current_directory:
            self.load_directory(parent)

    def _browse_directory(self) -> None:
        dialog = QFileDialog(self, "Elegir carpeta", str(self.current_directory))
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            folders = dialog.selectedFiles()
            if folders:
                self.load_directory(folders[0])

    def done(self, result: int) -> None:
        for worker in tuple(self._workers):
            worker.cancel()
        super().done(result)

    def closeEvent(self, event) -> None:
        for worker in tuple(self._workers):
            worker.cancel()
        super().closeEvent(event)
