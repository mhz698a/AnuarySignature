"""Reusable widgets for the Tierlist editor."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPixmap, QImage
from PyQt6.QtWidgets import (
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .flow_layout import FlowLayout
from .models import TierItem, TierRow


class TierItemCard(QFrame):
    """Uniform square item tile used in tiers and the element bank."""

    remove_requested = pyqtSignal(str)

    def __init__(self, item: TierItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setObjectName("tierItemCard")
        self.setFixedSize(88, 88)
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
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        self.image_label = QLabel()
        self.image_label.setFixedSize(62, 50)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.image_label, alignment=Qt.AlignmentFlag.AlignCenter)

        self.text_label = QLabel(self._display_text())
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label.setWordWrap(True)
        self.text_label.setMaximumHeight(20)
        self.text_label.setToolTip(self._tooltip())
        layout.addWidget(self.text_label)

        self._load_preview()

    def _display_text(self) -> str:
        text = self.item.text.strip()
        if text:
            return text if len(text) <= 24 else text[:21] + "…"
        if self.item.image_path:
            return self.item.image_path.replace("\\", "/").rsplit("/", 1)[-1][:18]
        return self.item.kind.title()

    def _tooltip(self) -> str:
        details = [self.item.kind, self.item.text]
        if self.item.image_path:
            details.append(self.item.image_path)
        if self.item.source:
            details.append(f"Origen: {self.item.source}")
        return "\n".join(part for part in details if part)

    def _load_preview(self) -> None:
        # Image decoding is delegated to the asynchronous thumbnail service.
        if self.item.image_path:
            self.image_label.setText("Imagen")
        elif self.item.kind == "year":
            self.image_label.setText("AÑO")
        elif self.item.kind == "character":
            self.image_label.setText("PERSONAJE")
        elif self.item.kind == "infrastructure":
            self.image_label.setText("INFRA")
        elif self.item.kind == "url":
            self.image_label.setText("URL")
        else:
            self.image_label.setText("TEXTO")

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
    """Flexible item surface; drag/drop support is added by the interaction layer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tierDropArea")
        self.setAcceptDrops(False)
        self.setStyleSheet("""
            QFrame#tierDropArea {
                background: #202020;
                border: 1px solid #3e3e42;
                border-radius: 3px;
            }
        """)
        self.flow_layout = FlowLayout(self, margin=7, horizontal_spacing=8, vertical_spacing=8)
        self.setLayout(self.flow_layout)

    def set_cards(self, cards: list[TierItemCard]) -> None:
        while self.flow_layout.count():
            layout_item = self.flow_layout.takeAt(0)
            widget = layout_item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for card in cards:
            self.flow_layout.addWidget(card)
        self.updateGeometry()


class TierRowWidget(QFrame):
    """One full-width tier row with fixed label and a flexible FlowLayout."""

    rename_requested = pyqtSignal(str, str)
    color_requested = pyqtSignal(str)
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
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.row = row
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
        header_layout.addStretch(1)
        outer.addWidget(self.header)

        self.drop_area = TierDropArea()
        self.drop_area.set_cards(cards)
        outer.addWidget(self.drop_area, 1)

        controls = QVBoxLayout()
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

        outer.addLayout(controls)

    def _emit_rename(self) -> None:
        new_title = self.name_edit.text().strip() or "Nuevo nivel"
        self.name_edit.setText(new_title)
        if new_title != self.row.title:
            self.rename_requested.emit(self.row.id, new_title)

    def apply_color(self, color: str) -> None:
        self.header.setStyleSheet(
            f"QFrame {{ background-color: {color}; border-radius: 3px; }}"
        )
