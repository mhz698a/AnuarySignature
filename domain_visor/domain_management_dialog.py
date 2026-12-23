"""Domain metadata editor and aggregated per-year Knowledge browser."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
)

from character_visor.knowledge_wardrobe import (
    KnowledgeWardrobeWidget,
    resolve_marker_knowledge_directories,
)
from domain_visor.theme import Theme
from engines.domain_infrastructure import (
    DOMAIN_CLASSIFICATION_PROPERTIES,
    read_domain_property,
    read_domain_value,
    update_domain_property,
)


class DomainManagementDialog(QDialog):
    """Manage a domain's metadata and its _ndomain Knowledge references."""

    DOMAIN_PROPERTIES = ("g-OS", "g-COM", "g-CTY", "g-MOD")
    EDITABLE_DOMAIN_PROPERTIES = (
        *DOMAIN_PROPERTIES,
        *DOMAIN_CLASSIFICATION_PROPERTIES,
    )

    PROPERTY_PLACEHOLDERS = {
        "g-OS": "Norma BaaS del dominio",
        "g-COM": "Propiedad g-COM",
        "g-CTY": "Propiedad g-CTY",
        "g-MOD": "Propiedad g-MOD",
        "role": "Rol del dominio",
        "interdomain": "Interdomain asignado",
        "hyperdomian": "Hyperdomian asignado",
        "holodomain": "Holodomain asignado",
    }

    def __init__(
        self,
        domain_id: int,
        current_name: str,
        infrastructure_path,
        base_path,
        years: list[int] | tuple[int, ...],
        parent=None,
    ):
        super().__init__(parent)
        self.domain_id = domain_id
        self.current_name = str(current_name)
        self.infrastructure_path = (
            Path(infrastructure_path) if infrastructure_path else None
        )
        self.base_path = Path(base_path).expanduser()
        self.years = sorted({int(year) for year in years})
        self.saved = False
        self.domain_properties = {}
        self.property_inputs = {}
        self.property_save_buttons = {}
        self._property_save_pulse_timers = {}
        self._property_save_end_timers = {}
        self._property_save_feedback_active = {}

        for property_name in self.EDITABLE_DOMAIN_PROPERTIES:
            try:
                reader = (
                    read_domain_value
                    if property_name in DOMAIN_CLASSIFICATION_PROPERTIES
                    else read_domain_property
                )
                value = reader(
                    self.infrastructure_path,
                    self.domain_id,
                    self.current_name,
                    property_name,
                )
            except (OSError, TypeError, ValueError):
                value = None if property_name in DOMAIN_CLASSIFICATION_PROPERTIES else ""
            self.domain_properties[property_name] = value

        self._rename_feedback_active = False
        self._rename_pulse_timer = QTimer(self)
        self._rename_pulse_timer.setInterval(350)
        self._rename_pulse_timer.timeout.connect(self._toggle_rename_feedback)
        self._rename_feedback_end_timer = QTimer(self)
        self._rename_feedback_end_timer.setSingleShot(True)
        self._rename_feedback_end_timer.timeout.connect(
            self._stop_rename_feedback
        )

        self.setWindowTitle("Gestionar Dominio")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(1000, 620)
        self.resize(1120, 680)
        self.setWindowFlags(
            self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint
        )
        self.setStyleSheet(f"""
            QDialog, QWidget {{
                background-color: {Theme.APP_BACKGROUND};
                color: {Theme.TEXT_WHITE};
                font-family: Arial;
                font-size: 11px;
            }}
            QLabel, QGroupBox {{
                color: {Theme.TEXT_WHITE};
                font-weight: bold;
            }}
            QLineEdit {{
                background-color: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px;
                color: {Theme.TEXT_WHITE};
            }}
            QLineEdit:focus {{
                border-color: #85c1e9;
            }}
            QLineEdit:disabled {{
                background-color: #202020;
                border-color: #3d3d3d;
                color: #888888;
            }}
            QPushButton:disabled {{
                background-color: #202020;
                border-color: #3d3d3d;
                color: #777777;
            }}
            QPushButton {{
                background-color: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px 14px;
                color: {Theme.TEXT_WHITE};
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #3e3e42;
                border-color: #85c1e9;
            }}
            QGroupBox {{
                border: 1px solid #555555;
                border-radius: 5px;
                margin-top: 10px;
                padding: 8px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }}
            QTabWidget::pane {{
                border: 1px solid #555555;
                border-radius: 4px;
            }}
            QTabBar::tab {{
                background-color: #252525;
                color: {Theme.TEXT_WHITE};
                border: 1px solid #444444;
                padding: 7px 14px;
            }}
            QTabBar::tab:selected {{
                background-color: #3e3e42;
                border-bottom-color: #85c1e9;
            }}
        """)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(12)

        rename_row = QHBoxLayout()
        rename_row.setSpacing(8)
        rename_row.addWidget(QLabel("Nombre del dominio:"))

        self.txt_name = QLineEdit(self._normalize_name(self.current_name))
        self.txt_name.textChanged.connect(self._normalize_text_in_place)
        rename_row.addWidget(self.txt_name, 1)

        self.btn_rename = QPushButton("Renombrar")
        self.btn_rename.clicked.connect(self.rename_domain)
        rename_row.addWidget(self.btn_rename)

        self.btn_revert = QPushButton("Revertir")
        self.btn_revert.clicked.connect(self.revert_name)
        rename_row.addWidget(self.btn_revert)
        layout.addLayout(rename_row)

        content_row = QHBoxLayout()
        content_row.setSpacing(12)

        self.metadata_group = QGroupBox("Propiedades del dominio", self)
        self.metadata_group.setMinimumWidth(345)
        self.metadata_group.setMaximumWidth(390)
        metadata_layout = QVBoxLayout(self.metadata_group)
        metadata_layout.setContentsMargins(8, 12, 8, 8)
        metadata_layout.setSpacing(9)

        for property_name in self.DOMAIN_PROPERTIES:
            metadata_layout.addLayout(
                self._create_property_row(property_name)
            )

        metadata_layout.addSpacing(6)
        classification_label = QLabel(
            "Clasificación estructural",
            self.metadata_group,
        )
        metadata_layout.addWidget(classification_label)
        for property_name in DOMAIN_CLASSIFICATION_PROPERTIES:
            metadata_layout.addLayout(
                self._create_property_row(property_name)
            )

        metadata_layout.addStretch(1)
        content_row.addWidget(self.metadata_group, 0)

        self.knowledge_group = QGroupBox(
            "Armario y Referencias (Knowledge)",
            self,
        )
        knowledge_layout = QVBoxLayout(self.knowledge_group)
        knowledge_layout.setContentsMargins(8, 12, 8, 8)

        self.year_tabs = QTabWidget(self.knowledge_group)
        knowledge_layout.addWidget(self.year_tabs, 1)
        self._populate_year_tabs()
        content_row.addWidget(self.knowledge_group, 1)

        layout.addLayout(content_row, 1)

        close_row = QHBoxLayout()
        close_row.addStretch()
        self.btn_close = QPushButton("Cerrar")
        self.btn_close.clicked.connect(self.accept)
        close_row.addWidget(self.btn_close)
        layout.addLayout(close_row)

    def _create_property_row(self, property_name: str):
        row = QHBoxLayout()
        row.setSpacing(6)

        label = QLabel(f"{property_name}:")
        label.setFixedWidth(88)
        row.addWidget(label)

        value = self.domain_properties[property_name]
        is_locked = (
            property_name in DOMAIN_CLASSIFICATION_PROPERTIES
            and value is None
        )
        line_edit = QLineEdit(
            "null" if value is None else str(value)
        )
        line_edit.setPlaceholderText(
            self.PROPERTY_PLACEHOLDERS.get(property_name, "")
        )
        line_edit.setMinimumWidth(100)
        line_edit.setEnabled(not is_locked)
        if is_locked:
            line_edit.setToolTip(
                "Campo bloqueado porque su valor en infrastructure.json es null. "
                "Cambia null por un valor o una cadena vacía desde el editor "
                "de infraestructura para habilitarlo."
            )
        line_edit.returnPressed.connect(
            lambda key=property_name: self.save_domain_property(key)
        )
        self.property_inputs[property_name] = line_edit
        row.addWidget(line_edit, 1)

        save_button = QPushButton("Guardar")
        save_button.setFixedWidth(82)
        save_button.setEnabled(not is_locked)
        if is_locked:
            save_button.setToolTip(
                "Desbloquea este campo cambiando null en el editor de infraestructura."
            )
        save_button.clicked.connect(
            lambda checked=False, key=property_name:
                self.save_domain_property(key)
        )
        self.property_save_buttons[property_name] = save_button
        row.addWidget(save_button)

        pulse_timer = QTimer(self)
        pulse_timer.setInterval(350)
        pulse_timer.timeout.connect(
            lambda key=property_name: self._toggle_property_save_feedback(key)
        )
        self._property_save_pulse_timers[property_name] = pulse_timer

        end_timer = QTimer(self)
        end_timer.setSingleShot(True)
        end_timer.timeout.connect(
            lambda key=property_name: self._stop_property_save_feedback(key)
        )
        self._property_save_end_timers[property_name] = end_timer
        self._property_save_feedback_active[property_name] = False

        return row

    @staticmethod
    def _normalize_name(value: str) -> str:
        return str(value).replace(" ", "_").lower()

    def _normalize_text_in_place(self, value: str):
        normalized = self._normalize_name(value)
        if normalized == value:
            return
        cursor_position = self.txt_name.cursorPosition()
        self.txt_name.blockSignals(True)
        self.txt_name.setText(normalized)
        self.txt_name.setCursorPosition(min(cursor_position, len(normalized)))
        self.txt_name.blockSignals(False)

    def revert_name(self):
        self.txt_name.setText(self._normalize_name(self.current_name))

    def _populate_year_tabs(self):
        if not self.years:
            empty = QLabel("El dominio no contiene años configurados.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.year_tabs.addTab(empty, "Sin años")
            return

        for year in self.years:
            knowledge_root, matching_directories = (
                resolve_marker_knowledge_directories(
                    self.base_path,
                    year,
                    "_ndomain",
                )
            )
            prefix = f"{max(0, year - 2003):02d}"
            destination = (
                matching_directories[0]
                if matching_directories
                else knowledge_root / f"{prefix}. _ndomain"
            )
            widget = KnowledgeWardrobeWidget(
                destination,
                parent=self,
                source_directories=(
                    matching_directories
                    if matching_directories
                    else [destination]
                ),
                destination_directory=destination,
                missing_folder_label=(
                    f"carpeta de Knowledge que contiene '_ndomain' para {year}"
                ),
            )
            self.year_tabs.addTab(widget, str(year))

    def save_domain_property(self, property_name: str):
        if (
            property_name in DOMAIN_CLASSIFICATION_PROPERTIES
            and self.domain_properties.get(property_name) is None
        ):
            return

        value = self.property_inputs[property_name].text()
        try:
            update_domain_property(
                self.infrastructure_path,
                self.domain_id,
                self.current_name,
                property_name,
                value,
            )
            self.domain_properties[property_name] = value
            self.saved = True
            self._start_property_save_feedback(property_name)
        except Exception as error:
            self._stop_property_save_feedback(property_name)
            QMessageBox.critical(
                self,
                f"Error al guardar {property_name}",
                (
                    f"No se pudo actualizar infrastructure.json para "
                    f"{property_name}.\n\nDetalle: {error}"
                ),
            )

    def _apply_property_save_feedback_style(
        self,
        property_name: str,
        active: bool,
    ):
        button = self.property_save_buttons[property_name]
        if active:
            button.setStyleSheet(
                "QPushButton {"
                "background-color: #218c3a;"
                "border: 1px solid #70e08a;"
                "color: #ffffff;"
                "}"
            )
        else:
            button.setStyleSheet("")

    def _toggle_property_save_feedback(self, property_name: str):
        active = not self._property_save_feedback_active[property_name]
        self._property_save_feedback_active[property_name] = active
        self._apply_property_save_feedback_style(property_name, active)

    def _start_property_save_feedback(self, property_name: str):
        pulse_timer = self._property_save_pulse_timers[property_name]
        end_timer = self._property_save_end_timers[property_name]

        pulse_timer.stop()
        end_timer.stop()
        self._property_save_feedback_active[property_name] = True
        self._apply_property_save_feedback_style(property_name, True)
        pulse_timer.start()
        end_timer.start(3000)

    def _stop_property_save_feedback(self, property_name: str):
        self._property_save_pulse_timers[property_name].stop()
        self._property_save_end_timers[property_name].stop()
        self._property_save_feedback_active[property_name] = False
        self._apply_property_save_feedback_style(property_name, False)

    def _apply_rename_feedback_style(self, active: bool):
        if active:
            self.btn_rename.setStyleSheet(
                "QPushButton {"
                "background-color: #218c3a;"
                "border: 1px solid #70e08a;"
                "color: #ffffff;"
                "}"
            )
        else:
            self.btn_rename.setStyleSheet("")

    def _toggle_rename_feedback(self):
        self._rename_feedback_active = not self._rename_feedback_active
        self._apply_rename_feedback_style(self._rename_feedback_active)

    def _start_rename_feedback(self):
        self._rename_pulse_timer.stop()
        self._rename_feedback_end_timer.stop()
        self._rename_feedback_active = True
        self._apply_rename_feedback_style(True)
        self._rename_pulse_timer.start()
        self._rename_feedback_end_timer.start(3000)

    def _stop_rename_feedback(self):
        self._rename_pulse_timer.stop()
        self._rename_feedback_end_timer.stop()
        self._rename_feedback_active = False
        self._apply_rename_feedback_style(False)

    def rename_domain(self):
        new_name = self.txt_name.text().strip()
        if not new_name:
            QMessageBox.warning(
                self,
                "Validación",
                "No se pudo renombrar el dominio: el nombre está vacío.",
            )
            return

        if new_name == self.current_name:
            self.revert_name()
            return

        try:
            update_domain_property(
                self.infrastructure_path,
                self.domain_id,
                self.current_name,
                "domain",
                new_name,
            )
        except Exception as error:
            QMessageBox.critical(
                self,
                "Error al renombrar dominio",
                (
                    "No se pudo renombrar el dominio ni actualizar "
                    f"infrastructure.json.\n\nDetalle: {error}"
                ),
            )
            return

        self.current_name = new_name
        self.saved = True
        self.txt_name.setText(new_name)
        self._start_rename_feedback()
