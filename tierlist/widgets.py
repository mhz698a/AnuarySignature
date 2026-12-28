"""Reusable widgets for the Tierlist editor."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal, QMimeData
from PyQt6.QtGui import QColor, QPixmap, QImage, QDrag, QPainter, QFont, QFontMetrics
from PyQt6.QtWidgets import (
    QApplication,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from .flow_layout import FlowLayout
from .models import TierItem, TierRow


class TierItemCard(QFrame):
    """Adaptive card for image, year, text and infrastructure items."""

    remove_requested = pyqtSignal(str)

    def __init__(
        self,
        item: TierItem,
        thumbnail_service=None,
        parent: QWidget | None = None,
        show_image_label: bool = True,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.thumbnail_service = thumbnail_service
        self._drag_start_pos = None
        self._has_image = bool(item.image_path)
        self._show_image_label = bool(show_image_label)
        self._label_text = self._full_label_text()
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setObjectName("tierItemCard")

        self._main_font = QFont(self.font())
        self._caption_font = QFont(self.font())
        self._caption_font.setPointSize(max(8, self._caption_font.pointSize() - 1))

        if self._has_image:
            if self._show_image_label:
                label_metrics = QFontMetrics(self._caption_font)
                natural_width = label_metrics.horizontalAdvance(self._label_text) + 24
                card_width = max(120, min(230, natural_width))
                label_height = self._wrapped_height(
                    self._label_text,
                    self._caption_font,
                    card_width - 14,
                )
                self._caption_height = max(label_metrics.height() + 5, label_height + 7)
                self.setFixedSize(card_width, 12 + 68 + 4 + self._caption_height + 7)
            else:
                self._caption_height = 0
                self.setFixedSize(112, 88)
            self._image_size = (self.width() - 14, 68 if self._show_image_label else 72)
        elif item.kind in {"year", "text"}:
            self._main_font.setBold(True)
            self._main_font.setPointSize(27 if item.kind == "year" else 15)
            main_metrics = QFontMetrics(self._main_font)
            natural_width = main_metrics.horizontalAdvance(self._label_text) + 28
            card_width = max(128, min(230, natural_width))
            main_height = self._wrapped_height(
                self._label_text,
                self._main_font,
                card_width - 16,
            )
            main_height = max(42 if item.kind == "year" else 48, main_height + 10)
            self._main_height = main_height
            self.setFixedSize(card_width, 8 + main_height + 3 + 19 + 7)
            self._image_size = (card_width - 14, main_height)
        elif item.kind == "infrastructure":
            self._main_font.setPointSize(10)
            self._main_font.setBold(True)
            label_metrics = QFontMetrics(self._main_font)
            natural_width = label_metrics.horizontalAdvance(self._label_text) + 28
            card_width = max(120, min(230, natural_width))
            label_height = self._wrapped_height(
                self._label_text,
                self._main_font,
                card_width - 16,
            )
            self._main_height = max(36, label_height + 18)
            self.setFixedSize(card_width, self._main_height + 12)
            self._image_size = (card_width - 14, self._main_height)
        else:
            self._main_font.setPointSize(14)
            self._main_font.setBold(True)
            card_width = max(
                124,
                min(
                    210,
                    QFontMetrics(self._caption_font).horizontalAdvance(self._label_text) + 24,
                ),
            )
            label_height = self._wrapped_height(
                self._label_text,
                self._caption_font,
                card_width - 16,
            )
            self._caption_height = max(20, label_height + 6)
            self.setFixedSize(card_width, 8 + 48 + 3 + self._caption_height + 7)
            self._image_size = (card_width - 14, 48)

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("""
            QFrame#tierItemCard {
                background: #292929;
                border: 1px solid #555555;
                border-radius: 5px;
            }
            QFrame#tierItemCard:hover {
                border: 1px solid #85c1e9;
                background: #333333;
            }
            QLabel {
                color: #eeeeee;
                background: transparent;
                border: none;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(3)

        self.image_label = QLabel()
        self.image_label.setFixedSize(*self._image_size)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setWordWrap(True)
        self.image_label.setFont(self._main_font)
        self.image_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        self.text_label = QLabel(self._display_text())
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        self.text_label.setWordWrap(True)
        self.text_label.setFont(self._caption_font)
        self.text_label.setToolTip(self._tooltip())

        if item.kind == "infrastructure" and not self._has_image:
            self.image_label.hide()
            self.text_label.setFont(self._main_font)
            self.text_label.setMinimumHeight(self._main_height)
            self.text_label.setMaximumHeight(self._main_height)
            layout.addWidget(self.text_label, 1)
        else:
            layout.addWidget(
                self.image_label,
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
            layout.addWidget(self.text_label)
            if self._has_image and not self._show_image_label:
                self.text_label.hide()

        if self.thumbnail_service is not None and self._has_image:
            self.thumbnail_service.thumbnail_ready.connect(self._on_thumbnail_ready)
        self._load_preview()

    @staticmethod
    def _wrapped_height(text: str, font: QFont, width: int) -> int:
        metrics = QFontMetrics(font)
        rect = metrics.boundingRect(
            0,
            0,
            max(40, width),
            100000,
            Qt.TextFlag.TextWordWrap,
            text or " ",
        )
        return max(metrics.height(), rect.height())

    def _full_label_text(self) -> str:
        text = self.item.text.strip()
        if text:
            return text
        if self.item.image_path:
            return self.item.image_path.replace("\\", "/").rsplit("/", 1)[-1]
        return self.item.kind.title()

    def _display_text(self) -> str:
        if self.item.kind == "year":
            return "AÑO"
        if self.item.kind == "text":
            return "TEXTO"
        return self._label_text

    def _tooltip(self) -> str:
        details = [self.item.kind, self.item.text]
        if self.item.image_path:
            details.append(self.item.image_path)
        if self.item.source:
            details.append(f"Origen: {self.item.source}")
        return "\n".join(part for part in details if part)

    def _load_preview(self) -> None:
        if self._has_image:
            self.image_label.setText("Imagen")
            if self.thumbnail_service is not None:
                self.thumbnail_service.request(self.item.image_path)
        elif self.item.kind in {"year", "text"}:
            self.image_label.setText(self._label_text)
        elif self.item.kind == "character":
            self.image_label.setText("PERSONAJE")
        elif self.item.kind == "infrastructure":
            return
        elif self.item.kind == "url":
            self.image_label.setText("URL")
        else:
            self.image_label.setText("ELEMENTO")

    def _on_thumbnail_ready(self, path: str, image: QImage) -> None:
        if str(path) == self.item.image_path and not image.isNull():
            self.set_thumbnail(image)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (
            self._drag_start_pos is None
            or not (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            super().mouseMoveEvent(event)
            return
        current_pos = event.position().toPoint()
        if (
            current_pos - self._drag_start_pos
        ).manhattanLength() < QApplication.startDragDistance():
            return

        self._drag_start_pos = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(
            "application/x-anuary-tierlist-item",
            self.item.id.encode("utf-8"),
        )
        drag.setMimeData(mime)

        preview = self.grab()
        faded = QPixmap(preview.size())
        faded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(faded)
        painter.setOpacity(0.68)
        painter.drawPixmap(0, 0, preview)
        painter.end()
        drag.setPixmap(faded)
        drag.setHotSpot(faded.rect().center())
        drag.exec(Qt.DropAction.MoveAction)

    def set_thumbnail(self, image: QImage) -> None:
        """Apply an already-decoded image on the Qt GUI thread."""
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image)
        self.image_label.setText("")
        self.image_label.setPixmap(
            pixmap.scaled(
                self.image_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )


class TierDropArea(QFrame):
    """Flow-layout drop target with a live insertion placeholder."""

    item_dropped = pyqtSignal(str, str, int)
    MIME_TYPE = "application/x-anuary-tierlist-item"

    def __init__(
        self,
        parent: QWidget | None = None,
        target_row_id: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.target_row_id = target_row_id
        self._placeholder: QFrame | None = None
        self.setObjectName("tierDropArea")
        self.setAcceptDrops(True)
        self.setStyleSheet("""
            QFrame#tierDropArea {
                background: #202020;
                border: 1px solid #3e3e42;
                border-radius: 3px;
            }
        """)
        self.flow_layout = FlowLayout(
            self,
            margin=7,
            horizontal_spacing=8,
            vertical_spacing=8,
        )
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

    def set_cards(self, cards: list[TierItemCard]) -> None:
        self._remove_placeholder()
        while self.flow_layout.count():
            layout_item = self.flow_layout.takeAt(0)
            widget = layout_item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for card in cards:
            self.flow_layout.addWidget(card)
        self.flow_layout.activate()
        self.updateGeometry()

    def _placeholder_widget(self) -> QFrame:
        placeholder = QFrame()
        placeholder.setObjectName("tierDropPlaceholder")
        placeholder.setFixedSize(80, 80)
        placeholder.setStyleSheet("""
            QFrame#tierDropPlaceholder {
                background: rgba(133, 193, 233, 35);
                border: 2px dashed #85c1e9;
                border-radius: 5px;
            }
        """)
        return placeholder

    def _remove_placeholder(self) -> None:
        if self._placeholder is None:
            return
        for index in range(self.flow_layout.count()):
            item = self.flow_layout.itemAt(index)
            if item is not None and item.widget() is self._placeholder:
                self.flow_layout.takeAt(index)
                break
        placeholder = self._placeholder
        self._placeholder = None
        placeholder.hide()
        placeholder.setParent(None)
        placeholder.deleteLater()
        self.flow_layout.activate()
        self.updateGeometry()

    def _insertion_index(self, position) -> int:
        self.flow_layout.activate()
        cards: list[TierItemCard] = []
        for index in range(self.flow_layout.count()):
            item = self.flow_layout.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, TierItemCard):
                cards.append(widget)

        for index, card in enumerate(cards):
            rect = card.geometry()
            center = rect.center()
            same_visual_line = abs(position.y() - center.y()) <= rect.height() // 2
            if position.y() < center.y() or (
                same_visual_line and position.x() < center.x()
            ):
                return index
        return len(cards)

    def _update_placeholder(self, position) -> None:
        if self._placeholder is not None:
            for index in range(self.flow_layout.count()):
                item = self.flow_layout.itemAt(index)
                if item is not None and item.widget() is self._placeholder:
                    self.flow_layout.takeAt(index)
                    break
        else:
            self._placeholder = self._placeholder_widget()

        index = self._insertion_index(position)
        self.flow_layout.insertWidget(index, self._placeholder)
        self._placeholder.show()
        self.flow_layout.activate()
        self.updateGeometry()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(self.MIME_TYPE):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not event.mimeData().hasFormat(self.MIME_TYPE):
            event.ignore()
            return
        self._update_placeholder(event.position().toPoint())
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()

    def dragLeaveEvent(self, event) -> None:
        self._remove_placeholder()
        event.accept()

    def dropEvent(self, event) -> None:
        if not event.mimeData().hasFormat(self.MIME_TYPE):
            event.ignore()
            return
        raw_id = bytes(event.mimeData().data(self.MIME_TYPE))
        try:
            item_id = raw_id.decode("utf-8")
        except UnicodeDecodeError:
            self._remove_placeholder()
            event.ignore()
            return

        insertion_index = None
        if self._placeholder is not None:
            placeholder_index = next(
                (
                    index
                    for index in range(self.flow_layout.count())
                    if self.flow_layout.itemAt(index).widget()
                    is self._placeholder
                ),
                None,
            )
            if placeholder_index is not None:
                insertion_index = sum(
                    1
                    for index in range(placeholder_index)
                    if isinstance(
                        self.flow_layout.itemAt(index).widget(),
                        TierItemCard,
                    )
                )
        if insertion_index is None:
            insertion_index = self._insertion_index(
                event.position().toPoint()
            )
        target_id = self.target_row_id or ""
        self._remove_placeholder()
        self.item_dropped.emit(item_id, target_id, insertion_index)
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()


class TierRowWidget(QFrame):
    """One full-width tier row with fixed label and a flexible FlowLayout."""

    rename_requested = pyqtSignal(str, str)
    color_requested = pyqtSignal(str)
    image_requested = pyqtSignal(str)
    move_requested = pyqtSignal(str, int)
    add_requested = pyqtSignal(str, str)
    clear_requested = pyqtSignal(str)
    remove_requested = pyqtSignal(str)

    def __init__(
        self,
        row: TierRow,
        cards: list[TierItemCard],
        can_move_up: bool,
        can_move_down: bool,
        thumbnail_service=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.row = row
        self.thumbnail_service = thumbnail_service
        self.setObjectName("tierRow")
        self.setMinimumHeight(106)
        self.setStyleSheet("""
            QFrame#tierRow {
                background: #191919;
                border: 1px solid #414141;
                border-radius: 4px;
            }
            QLineEdit#tierName {
                color: #151515;
                font-size: 18px;
                font-weight: 700;
                border: none;
                background: transparent;
                selection-background-color: #555555;
            }
            QPushButton {
                color: #eeeeee;
                background: #303030;
                border: 1px solid #555555;
                border-radius: 3px;
                padding: 2px 5px;
                min-width: 22px;
                min-height: 21px;
            }
            QPushButton:hover { background: #454545; }
            QPushButton:disabled { color: #777777; }
        """)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(5, 5, 5, 5)
        outer.setSpacing(7)

        self.header = QFrame()
        self.header.setFixedWidth(112)
        self.header.setStyleSheet(
            f"QFrame {{ background-color: {row.color}; border-radius: 3px; }}"
        )
        header_layout = QVBoxLayout(self.header)
        header_layout.setContentsMargins(5, 4, 5, 4)
        header_layout.setSpacing(3)

        self.header_image = QLabel()
        self.header_image.setFixedSize(72, 36)
        self.header_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header_image.setStyleSheet(
            "QLabel { background: rgba(0, 0, 0, 35); border-radius: 3px; }"
        )
        header_layout.addWidget(
            self.header_image,
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        if row.image_path:
            self.header_image.setText("Imagen")
            if self.thumbnail_service is not None:
                self.thumbnail_service.thumbnail_ready.connect(
                    self._on_header_thumbnail_ready
                )
                self.thumbnail_service.request(row.image_path)
        else:
            self.header_image.setText("Sin imagen")

        self.name_edit = QLineEdit(row.title)
        self.name_edit.setObjectName("tierName")
        self.name_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_edit.setToolTip("Editar nombre del nivel")
        self.name_edit.editingFinished.connect(self._emit_rename)
        header_layout.addStretch(1)
        header_layout.addWidget(self.name_edit)
        self.color_button = QPushButton("Color")
        self.color_button.setToolTip("Cambiar color del nivel")
        self.color_button.clicked.connect(
            lambda: self.color_requested.emit(self.row.id)
        )
        header_layout.addWidget(self.color_button)
        self.image_button = QPushButton("Imagen")
        self.image_button.setToolTip("Asignar imagen a la cabecera del nivel")
        self.image_button.clicked.connect(
            lambda: self.image_requested.emit(self.row.id)
        )
        header_layout.addWidget(self.image_button)
        header_layout.addStretch(1)
        outer.addWidget(self.header)

        self.drop_area = TierDropArea(target_row_id=row.id)
        self.drop_area.set_cards(cards)
        outer.addWidget(self.drop_area, 1)

        self.control_panel = QWidget()
        controls = QVBoxLayout(self.control_panel)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(3)
        self.up_button = QPushButton("↑")
        self.up_button.setToolTip("Subir nivel")
        self.up_button.setEnabled(can_move_up)
        self.up_button.clicked.connect(
            lambda: self.move_requested.emit(self.row.id, -1)
        )
        controls.addWidget(self.up_button)

        self.down_button = QPushButton("↓")
        self.down_button.setToolTip("Bajar nivel")
        self.down_button.setEnabled(can_move_down)
        self.down_button.clicked.connect(
            lambda: self.move_requested.emit(self.row.id, 1)
        )
        controls.addWidget(self.down_button)

        self.add_above_button = QPushButton("+↑")
        self.add_above_button.setToolTip("Agregar un nivel arriba")
        self.add_above_button.clicked.connect(
            lambda: self.add_requested.emit(self.row.id, "above")
        )
        controls.addWidget(self.add_above_button)

        self.add_below_button = QPushButton("+↓")
        self.add_below_button.setToolTip("Agregar un nivel abajo")
        self.add_below_button.clicked.connect(
            lambda: self.add_requested.emit(self.row.id, "below")
        )
        controls.addWidget(self.add_below_button)

        self.clear_button = QPushButton("Vaciar")
        self.clear_button.setToolTip("Devolver todos los elementos al banco")
        self.clear_button.clicked.connect(
            lambda: self.clear_requested.emit(self.row.id)
        )
        controls.addWidget(self.clear_button)

        self.remove_button = QPushButton("×")
        self.remove_button.setToolTip("Eliminar nivel y devolver sus elementos al banco")
        self.remove_button.clicked.connect(
            lambda: self.remove_requested.emit(self.row.id)
        )
        controls.addWidget(self.remove_button)

        outer.addWidget(self.control_panel)

    def _emit_rename(self) -> None:
        new_title = self.name_edit.text().strip() or "Nuevo nivel"
        self.name_edit.setText(new_title)
        if new_title != self.row.title:
            self.rename_requested.emit(self.row.id, new_title)

    def _on_header_thumbnail_ready(
        self,
        path: str,
        image: QImage,
    ) -> None:
        if path != self.row.image_path or image.isNull():
            return
        pixmap = QPixmap.fromImage(image)
        self.header_image.setText("")
        self.header_image.setPixmap(
            pixmap.scaled(
                self.header_image.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def apply_color(self, color: str) -> None:
        self.header.setStyleSheet(
            f"QFrame {{ background-color: {color}; border-radius: 3px; }}"
        )
