"""Integrated Tierlist editor window."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import Qt, QThreadPool, QSettings
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QColorDialog,
    QCheckBox,
)

from .models import TierItem, TierListProject
from .project_store import TierListProjectStore
from .widgets import TierDropArea, TierItemCard, TierRowWidget
from .thumbnail_cache import ThumbnailService
from .image_import import ImageImportTask
from .character_import import CharacterResourceScanTask


class TierListWindow(QMainWindow):
    """A reusable, non-modal Tierlist tool hosted by AnuarySignature."""

    def __init__(self, character_manager=None):
        # A parentless Qt.Window receives its own Windows taskbar entry.
        super().__init__(None, Qt.WindowType.Window)
        self.character_manager = character_manager
        self.project = TierListProject.create_default()
        self.current_path: Path | None = None
        self.dirty = False
        self._building_ui = False
        self._thumbnail_service = ThumbnailService(self)
        self._pending_asset_imports = {}
        self._character_scan_task = None
        self._character_scan_project_id = ""
        self._character_scan_icon_field = ""
        self._show_image_labels = True
        self.settings = QSettings("etudetools", "year_struct_vasculum")
        self._metadata_panel_visible = self.settings.value(
            "tierlist/metadata_panel_visible",
            True,
            type=bool,
        )
        self._bank_dock_visible = self.settings.value(
            "tierlist/bank_dock_visible",
            True,
            type=bool,
        )

        self.setWindowTitle("Tierlist — AnuarySignature")
        self.setMinimumSize(980, 680)
        self.resize(1180, 820)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self.setStyleSheet("""
            QMainWindow, QWidget#tierlistCentral {
                background: #1e1e1e;
                color: #eeeeee;
            }
            QLabel { color: #eeeeee; }
            QLineEdit, QTextEdit {
                color: #eeeeee;
                background: #252525;
                border: 1px solid #484848;
                border-radius: 4px;
                padding: 5px;
                selection-background-color: #385d7a;
            }
            QPushButton {
                color: #eeeeee;
                background: #303030;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 5px 9px;
            }
            QPushButton:hover {
                background: #414141;
                border-color: #85c1e9;
            }
            QPushButton:pressed { background: #252525; }
            QScrollArea {
                background: #171717;
                border: 1px solid #3d3d3d;
            }
        """)

        self._build_ui()
        self._render_project()
        self.statusBar().showMessage("Tierlist lista", 3000)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("tierlistCentral")
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        toolbar = QToolBar("Tierlist")
        toolbar.setObjectName("tierlistMainToolbar")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.main_toolbar = toolbar
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

        actions = [
            ("Nuevo", self.new_project),
            ("Abrir", self.open_project),
            ("Guardar", self.save_project),
            ("Guardar como", self.save_project_as),
            ("Añadir nivel", lambda: self._add_row_at(None)),
            ("Vaciar banco", self.clear_bank),
            ("Exportar PNG", self.export_png),
        ]
        for label, callback in actions:
            action = toolbar.addAction(label)
            action.triggered.connect(lambda _checked=False, cb=callback: cb())

        self.metadata_panel = QWidget()
        metadata_layout = QVBoxLayout(self.metadata_panel)
        metadata_layout.setContentsMargins(0, 0, 0, 0)
        metadata_layout.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("Título"))
        self.title_edit = QLineEdit(self.project.title)
        self.title_edit.setPlaceholderText("Título de la Tierlist")
        self.title_edit.textChanged.connect(self._metadata_changed)
        title_row.addWidget(self.title_edit, 1)
        metadata_layout.addLayout(title_row)

        metadata_layout.addWidget(QLabel("Descripción"))
        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("Descripción opcional")
        self.description_edit.setMaximumHeight(66)
        self.description_edit.textChanged.connect(self._metadata_changed)
        metadata_layout.addWidget(self.description_edit)
        root.addWidget(self.metadata_panel)

        metadata_toggle = toolbar.addAction("Título y descripción")
        metadata_toggle.setCheckable(True)
        metadata_toggle.setChecked(self._metadata_panel_visible)
        self.metadata_panel.setVisible(self._metadata_panel_visible)
        metadata_toggle.toggled.connect(self._set_metadata_panel_visible)
        self.metadata_toggle_action = metadata_toggle

        root.addWidget(QLabel("Niveles"))
        self.tiers_scroll = QScrollArea()
        self.tiers_scroll.setWidgetResizable(True)
        self.tiers_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.tiers_container = QWidget()
        self.tiers_layout = QVBoxLayout(self.tiers_container)
        self.tiers_layout.setContentsMargins(7, 7, 7, 7)
        self.tiers_layout.setSpacing(7)
        self.tiers_layout.addStretch(1)
        self.tiers_scroll.setWidget(self.tiers_container)
        root.addWidget(self.tiers_scroll, 1)
        self.setCentralWidget(central)

        self.bank_dock = QDockWidget("Banco de elementos", self)
        self.bank_dock.setObjectName("tierlistBankDock")
        self.bank_dock.setAllowedAreas(
            Qt.DockWidgetArea.RightDockWidgetArea
            | Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.bank_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )

        bank_panel = QWidget()
        bank_panel_layout = QVBoxLayout(bank_panel)
        bank_panel_layout.setContentsMargins(6, 6, 6, 6)
        bank_panel_layout.setSpacing(6)

        bank_heading = QHBoxLayout()
        bank_heading.addWidget(QLabel("Elementos disponibles"))
        bank_heading.addStretch(1)
        self.bank_count_label = QLabel("0 elementos")
        self.bank_count_label.setStyleSheet("color: #aaaaaa;")
        bank_heading.addWidget(self.bank_count_label)
        bank_panel_layout.addLayout(bank_heading)

        self.bank_scroll = QScrollArea()
        self.bank_scroll.setWidgetResizable(True)
        self.bank_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.bank_container = TierDropArea(target_row_id=None)
        self.bank_container.item_dropped.connect(self._on_item_dropped)
        self.bank_layout = self.bank_container.flow_layout
        self.bank_scroll.setWidget(self.bank_container)
        bank_panel_layout.addWidget(self.bank_scroll, 1)

        self.bank_dock.setWidget(bank_panel)
        self.bank_dock.setMinimumWidth(270)
        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea,
            self.bank_dock,
        )
        self.resizeDocks(
            [self.bank_dock],
            [350],
            Qt.Orientation.Horizontal,
        )
        self.bank_dock.setVisible(self._bank_dock_visible)
        bank_toggle = self.bank_dock.toggleViewAction()
        bank_toggle.setText("Banco")
        toolbar.addAction(bank_toggle)
        bank_toggle.toggled.connect(self._save_bank_dock_visibility)
        self.bank_toggle_action = bank_toggle

        self.image_labels_checkbox = QCheckBox("Etiquetas de imágenes")
        self.image_labels_checkbox.setToolTip(
            "Mostrar u ocultar los nombres debajo de los iconos e imágenes."
        )
        self.image_labels_checkbox.setChecked(self._show_image_labels)
        self.image_labels_checkbox.toggled.connect(
            self._set_image_labels_visible
        )
        toolbar.addWidget(self.image_labels_checkbox)

        import_toolbar = QToolBar("Importación")
        import_toolbar.setObjectName("tierlistImportToolbar")
        import_toolbar.setMovable(False)
        import_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.import_toolbar = import_toolbar
        import_actions = [
            ("Añadir texto", self.add_text_items),
            ("Años", self.add_years),
            ("Iconos primarios", lambda: self.add_characters("icon_path")),
            ("Iconos secundarios", lambda: self.add_characters("icon_snd_path")),
            ("Dominios", lambda: self.add_infrastructure_resources("domain")),
            ("Superdominios", lambda: self.add_infrastructure_resources("superdomain")),
            ("Importar imágenes", self.import_images),
            ("Imagen desde URL", self.add_image_from_url),
        ]
        for label, callback in import_actions:
            action = import_toolbar.addAction(label)
            action.triggered.connect(
                lambda _checked=False, cb=callback: cb()
            )
        self.addToolBar(
            Qt.ToolBarArea.BottomToolBarArea,
            import_toolbar,
        )

    def _set_metadata_panel_visible(self, visible: bool) -> None:
        visible = bool(visible)
        self.metadata_panel.setVisible(visible)
        self.settings.setValue(
            "tierlist/metadata_panel_visible",
            visible,
        )
        self.settings.sync()

    def _save_bank_dock_visibility(self, visible: bool) -> None:
        self._bank_dock_visible = bool(visible)
        self.settings.setValue(
            "tierlist/bank_dock_visible",
            self._bank_dock_visible,
        )
        self.settings.sync()

    def _set_image_labels_visible(self, visible: bool) -> None:
        visible = bool(visible)
        if visible == self._show_image_labels:
            return
        self._show_image_labels = visible
        self._render_project()

    def clear_bank(self) -> bool:
        """Remove every item, including items already placed in tier rows."""
        item_count = len(self.project.items)
        if item_count == 0:
            self.statusBar().showMessage("No hay elementos que vaciar.", 3000)
            return False

        answer = QMessageBox.question(
            self,
            "Vaciar banco de elementos",
            (
                f"Se eliminarán {item_count} elementos de todo el proyecto, "
                "incluidos los que estén colocados en los niveles. "
                "Los niveles y sus nombres se conservarán. "
                "Esta acción no se puede deshacer. ¿Continuar?"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False

        removed = self.project.clear_items()
        self._render_project()
        self._mark_dirty()
        self.statusBar().showMessage(
            f"{removed} elementos eliminados del banco y de los niveles.",
            5000,
        )
        return True

    def _metadata_changed(self) -> None:
        if self._building_ui:
            return
        self.project.title = self.title_edit.text().strip() or "Tierlist"
        self.project.description = self.description_edit.toPlainText()
        self._mark_dirty()

    def _mark_dirty(self) -> None:
        self.dirty = True
        name = self.project.title
        path_label = str(self.current_path) if self.current_path else "sin guardar"
        self.setWindowTitle(f"* {name} — Tierlist ({path_label})")

    def _mark_saved(self) -> None:
        self.dirty = False
        self.setWindowTitle(f"{self.project.title} — Tierlist — AnuarySignature")

    def _confirm_discard_changes(self) -> bool:
        if not self.dirty:
            return True
        answer = QMessageBox.warning(
            self,
            "Cambios sin guardar",
            "El proyecto tiene cambios sin guardar.",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return answer == QMessageBox.StandardButton.Discard

    def new_project(self) -> None:
        if not self._confirm_discard_changes():
            return
        self.project = TierListProject.create_default()
        self.current_path = None
        self._building_ui = True
        self.title_edit.setText(self.project.title)
        self.description_edit.clear()
        self._building_ui = False
        self._render_project()
        self._mark_saved()

    def open_project(self) -> None:
        if not self._confirm_discard_changes():
            return
        start = (
            str(self.current_path.parent)
            if self.current_path
            else str(TierListProjectStore.default_directory())
        )
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Abrir proyecto Tierlist",
            start,
            "Proyectos Tierlist (*.tierlist.json *.json);;Todos los archivos (*)",
        )
        if not filename:
            return
        try:
            project = TierListProjectStore.load(filename)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.critical(
                self,
                "Abrir proyecto Tierlist",
                f"No se pudo abrir el proyecto:\n{error}",
            )
            return

        self.project = project
        self.current_path = Path(filename).expanduser()
        self._building_ui = True
        self.title_edit.setText(project.title)
        self.description_edit.setPlainText(project.description)
        self._building_ui = False
        self._render_project()
        self._mark_saved()
        self.statusBar().showMessage(
            f"Proyecto abierto: {self.current_path}", 5000
        )

    def save_project(self) -> bool:
        if self.current_path is None:
            return self.save_project_as()
        try:
            self.current_path = TierListProjectStore.save(
                self.project,
                self.current_path,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Guardar proyecto Tierlist",
                f"No se pudo guardar el proyecto:\n{error}",
            )
            return False
        self._mark_saved()
        self.statusBar().showMessage(
            f"Proyecto guardado: {self.current_path}", 5000
        )
        return True

    def save_project_as(self) -> bool:
        suggested = TierListProjectStore.default_project_path(
            self.project.title
        )
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar proyecto Tierlist",
            str(suggested),
            "Proyectos Tierlist (*.tierlist.json);;JSON (*.json)",
        )
        if not filename:
            return False
        try:
            self.current_path = TierListProjectStore.save(
                self.project,
                filename,
            )
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "Guardar proyecto Tierlist",
                f"No se pudo guardar el proyecto:\n{error}",
            )
            return False
        self._mark_saved()
        self.statusBar().showMessage(
            f"Proyecto guardado: {self.current_path}", 5000
        )
        return True

    def _render_project(self) -> None:
        self._clear_layout(self.tiers_layout)
        self._tier_row_widgets = []
        for index, row in enumerate(self.project.rows):
            cards = [
                TierItemCard(
                    self.project.items[item_id],
                    thumbnail_service=self._thumbnail_service,
                    show_image_label=self._show_image_labels,
                )
                for item_id in row.item_ids
            ]
            widget = TierRowWidget(
                row,
                cards,
                can_move_up=index > 0,
                can_move_down=index < len(self.project.rows) - 1,
                thumbnail_service=self._thumbnail_service,
                parent=self.tiers_container,
            )
            widget.rename_requested.connect(self._rename_row)
            widget.color_requested.connect(self._choose_row_color)
            widget.image_requested.connect(self._choose_row_image)
            widget.move_requested.connect(self._move_row)
            widget.add_requested.connect(self._add_row_relative)
            widget.clear_requested.connect(self._clear_row)
            widget.remove_requested.connect(self._remove_row)
            widget.drop_area.item_dropped.connect(self._on_item_dropped)
            self._tier_row_widgets.append(widget)
            self.tiers_layout.addWidget(widget)
        self.tiers_layout.addStretch(1)

        bank_cards = [
            TierItemCard(
                self.project.items[item_id],
                thumbnail_service=self._thumbnail_service,
                show_image_label=self._show_image_labels,
            )
            for item_id in self.project.bank_item_ids
        ]
        self.bank_container.set_cards(bank_cards)
        self.bank_count_label.setText(
            f"{len(self.project.bank_item_ids)} elementos"
        )
        self.bank_container.adjustSize()
        self.tiers_container.adjustSize()

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _on_item_dropped(
        self,
        item_id: str,
        target_row_id: str,
        insertion_index: int,
    ) -> None:
        """Move an item and preserve its exact insertion position."""
        if item_id not in self.project.items:
            return

        source_list = self.project.bank_item_ids
        if item_id not in source_list:
            source_list = next(
                (
                    row.item_ids
                    for row in self.project.rows
                    if item_id in row.item_ids
                ),
                None,
            )
        if source_list is None:
            return

        target_list = (
            self.project.bank_item_ids
            if not target_row_id
            else self.project.get_row(target_row_id).item_ids
        )
        if source_list is target_list:
            old_index = source_list.index(item_id)
            if old_index < insertion_index:
                insertion_index -= 1

        self.project.move_item(
            item_id,
            target_row_id=target_row_id or None,
            index=max(0, insertion_index),
        )
        self._render_project()
        self._mark_dirty()

    def _rename_row(self, row_id: str, title: str) -> None:
        self.project.get_row(row_id).title = title
        self._mark_dirty()

    def _choose_row_color(self, row_id: str) -> None:
        row = self.project.get_row(row_id)
        selected = QColorDialog.getColor(
            QColor(row.color),
            self,
            "Color del nivel",
        )
        if not selected.isValid():
            return
        row.color = selected.name()
        self._render_project()
        self._mark_dirty()

    def _move_row(self, row_id: str, offset: int) -> None:
        self.project.move_row(row_id, offset)
        self._render_project()
        self._mark_dirty()

    def _add_row_at(self, index: int | None) -> None:
        title, accepted = QInputDialog.getText(
            self,
            "Añadir nivel",
            "Nombre del nivel:",
            QLineEdit.EchoMode.Normal,
            "Nuevo nivel",
        )
        if not accepted:
            return
        row = self.project.add_row(
            title=title.strip() or "Nuevo nivel",
            index=index,
        )
        self._render_project()
        self._mark_dirty()
        self.statusBar().showMessage(
            f"Nivel añadido: {row.title}", 3000
        )

    def _add_row_relative(self, row_id: str, position: str) -> None:
        row_index = next(
            index
            for index, row in enumerate(self.project.rows)
            if row.id == row_id
        )
        self._add_row_at(
            row_index if position == "above" else row_index + 1
        )

    def _clear_row(self, row_id: str) -> None:
        returned = self.project.clear_row(row_id)
        if not returned:
            return
        self._render_project()
        self._mark_dirty()
        self.statusBar().showMessage(
            f"{len(returned)} elementos devueltos al banco", 4000
        )

    def _remove_row(self, row_id: str) -> None:
        row = self.project.get_row(row_id)
        if row.item_ids:
            answer = QMessageBox.question(
                self,
                "Eliminar nivel",
                "Los elementos de este nivel volverán al banco. "
                "¿Eliminar el nivel?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.project.remove_row(row_id)
        self._render_project()
        self._mark_dirty()

    def add_text_items(self) -> None:
        value, accepted = QInputDialog.getMultiLineText(
            self,
            "Añadir elementos de texto",
            "Escribe los elementos separados por coma:",
        )
        if not accepted:
            return
        values = [part.strip() for part in value.split(",") if part.strip()]
        if not values:
            return
        for text in values:
            self.project.add_item(TierItem(kind="text", text=text))
        self._render_project()
        self._mark_dirty()

    def _start_asset_import(
        self,
        source: str,
        source_kind: str,
        target_kind: str,
        target_id: str = "",
        display_name: str = "",
    ) -> None:
        task_id = uuid4().hex
        destination = TierListProjectStore.assets_directory(self.project.id)
        task = ImageImportTask(
            task_id,
            source,
            str(destination),
            source_kind,
        )
        task.signals.completed.connect(self._on_asset_imported)
        self._pending_asset_imports[task_id] = (
            task,
            target_kind,
            target_id,
            display_name,
            self.project.id,
        )
        QThreadPool.globalInstance().start(task)
        self.statusBar().showMessage(
            "Importando imagen en segundo plano…", 4000
        )

    def _on_asset_imported(
        self,
        task_id: str,
        image_path: str,
        source: str,
        error: str,
    ) -> None:
        pending = self._pending_asset_imports.pop(task_id, None)
        if pending is None:
            return
        _task, target_kind, target_id, display_name, project_id = pending
        if project_id != self.project.id:
            self.statusBar().showMessage(
                "La importación pertenecía a otro proyecto y no se añadió al proyecto actual.",
                5000,
            )
            return

        if error:
            QMessageBox.warning(
                self,
                "Importación de imagen",
                f"No se pudo importar la imagen:\n{error}",
            )
            return

        if target_kind == "row":
            try:
                self.project.get_row(target_id).image_path = image_path
            except KeyError:
                return
        else:
            name = display_name or Path(source).stem or "Imagen"
            self.project.add_item(
                TierItem(
                    kind="image",
                    text=name,
                    image_path=image_path,
                    source=source if target_kind == "url" else "external",
                    metadata={"source_url": source} if target_kind == "url" else {},
                )
            )

        self._render_project()
        self._mark_dirty()
        self.statusBar().showMessage(
            "Imagen importada y guardada en los recursos locales de Tierlist.",
            5000,
        )

    def import_images(self) -> None:
        filenames, _ = QFileDialog.getOpenFileNames(
            self,
            "Importar imágenes al banco",
            str(Path.home()),
            "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff);;"
            "Todos los archivos (*)",
        )
        if not filenames:
            return
        for filename in filenames:
            path = Path(filename).expanduser()
            self._start_asset_import(
                str(path),
                "external",
                "bank",
                display_name=path.stem,
            )

    def _choose_row_image(self, row_id: str) -> None:
        row = self.project.get_row(row_id)
        start = (
            str(Path(row.image_path).parent)
            if row.image_path and Path(row.image_path).exists()
            else str(Path.home())
        )
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Asignar imagen a la cabecera",
            start,
            "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)",
        )
        if not filename:
            return
        self._start_asset_import(
            filename,
            "external",
            "row",
            target_id=row_id,
            display_name=Path(filename).stem,
        )

    def add_image_from_url(self) -> None:
        pasted, accepted = QInputDialog.getMultiLineText(
            self,
            "Añadir imágenes desde URL",
            "Pega una URL HTTP o HTTPS por línea.\n"
            "También puedes separar varias direcciones con comas:",
        )
        if not accepted or not pasted.strip():
            return

        urls = []
        for line in pasted.splitlines():
            urls.extend(
                part.strip()
                for part in line.split(",")
                if part.strip()
            )
        for url in urls:
            display_name = Path(url.split("?", 1)[0].rstrip("/")).stem or "Imagen"
            self._start_asset_import(
                url,
                "url",
                "url",
                display_name=display_name,
            )

    def add_years(self) -> None:
        manager = self.character_manager
        if manager is None:
            return
        try:
            with Path(manager.infrastructure_path).open(
                "r", encoding="utf-8"
            ) as handle:
                infrastructure = json.load(handle)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.warning(
                self,
                "Recursos de infraestructura",
                f"No se pudo leer infrastructure.json:\n{error}",
            )
            return

        years: set[int] = set()
        if isinstance(infrastructure, list):
            for superdomain in infrastructure:
                for domain in superdomain.get("domains", []):
                    range_text = str(domain.get("range", ""))
                    try:
                        start_year, end_year = (
                            int(part.strip())
                            for part in range_text.split("-", 1)
                        )
                    except (TypeError, ValueError):
                        continue
                    if start_year <= end_year:
                        years.update(range(start_year, end_year + 1))

        existing = {
            item.source_id
            for item in self.project.items.values()
            if item.source == "infrastructure" and item.kind == "year"
        }
        added = 0
        for year in sorted(years):
            source_id = f"year:{year}"
            if source_id in existing:
                continue
            self.project.add_item(
                TierItem(
                    kind="year",
                    text=str(year),
                    source="infrastructure",
                    source_id=source_id,
                    metadata={"year": year},
                )
            )
            added += 1
        if added:
            self._render_project()
            self._mark_dirty()
        self.statusBar().showMessage(
            f"{added} años añadidos al banco", 4000
        )

    def add_infrastructure_resources(self, resource_type: str = "domain") -> None:
        """Import only domains or only superdomains from the active infrastructure."""
        if resource_type not in {"domain", "superdomain"}:
            raise ValueError("Tipo de recurso de infraestructura no válido.")

        manager = self.character_manager
        if manager is None:
            return
        try:
            with Path(manager.infrastructure_path).open(
                "r", encoding="utf-8"
            ) as handle:
                infrastructure = json.load(handle)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.warning(
                self,
                "Recursos de infraestructura",
                f"No se pudo leer infrastructure.json:\n{error}",
            )
            return

        existing = {
            item.source_id
            for item in self.project.items.values()
            if item.source == "infrastructure"
        }
        added = 0
        for superdomain in infrastructure if isinstance(infrastructure, list) else []:
            if not isinstance(superdomain, dict):
                continue
            super_name = str(superdomain.get("superdomain", "")).strip()

            if resource_type == "superdomain":
                if not super_name:
                    continue
                source_id = f"superdomain:{super_name}"
                if source_id in existing:
                    continue
                self.project.add_item(
                    TierItem(
                        kind="infrastructure",
                        text=super_name.replace("_", " "),
                        source="infrastructure",
                        source_id=source_id,
                        metadata={"resource_type": "superdomain"},
                    )
                )
                existing.add(source_id)
                added += 1
                continue

            domains = superdomain.get("domains", [])
            if not isinstance(domains, list):
                continue
            for domain in domains:
                if not isinstance(domain, dict):
                    continue
                domain_name = str(domain.get("domain", "")).strip()
                if not domain_name:
                    continue
                source_id = f"domain:{super_name}:{domain_name}"
                if source_id in existing:
                    continue
                self.project.add_item(
                    TierItem(
                        kind="infrastructure",
                        text=domain_name.replace("_", " "),
                        source="infrastructure",
                        source_id=source_id,
                        metadata={
                            "resource_type": "domain",
                            "superdomain": super_name,
                            "domain": domain_name,
                            "range": str(domain.get("range", "")),
                        },
                    )
                )
                existing.add(source_id)
                added += 1

        if added:
            self._render_project()
            self._mark_dirty()
        resource_label = (
            "dominios" if resource_type == "domain" else "superdominios"
        )
        self.statusBar().showMessage(
            f"{added} {resource_label} añadidos al banco", 4000
        )

    def add_characters(self, icon_field: str = "icon_path") -> None:
        """Import every character using exactly the selected icon field."""
        manager = self.character_manager
        if manager is None:
            return
        if self._character_scan_task is not None:
            self.statusBar().showMessage(
                "Ya hay una lectura de personajes en curso.", 3500
            )
            return

        icon_field = "icon_snd_path" if icon_field == "icon_snd_path" else "icon_path"
        task = CharacterResourceScanTask(
            str(manager.base_path),
            icon_field,
            str(TierListProjectStore.assets_directory(self.project.id)),
        )
        task.signals.completed.connect(self._on_characters_scanned)
        self._character_scan_task = task
        self._character_scan_project_id = self.project.id
        self._character_scan_icon_field = icon_field
        QThreadPool.globalInstance().start(task)
        self.statusBar().showMessage(
            f"Leyendo todas las credenciales de personajes ({icon_field})…",
            5000,
        )

    def _on_characters_scanned(
        self,
        characters: list[dict],
        error: str,
    ) -> None:
        scan_project_id = self._character_scan_project_id
        icon_field = self._character_scan_icon_field or "icon_path"
        self._character_scan_task = None
        self._character_scan_project_id = ""
        self._character_scan_icon_field = ""
        if scan_project_id != self.project.id:
            self.statusBar().showMessage(
                "La lectura de personajes pertenecía a otro proyecto y se descartó.",
                5000,
            )
            return
        if error:
            QMessageBox.warning(
                self,
                "Importar personajes",
                f"No se pudieron leer las credenciales:\n{error}",
            )
            return

        existing = {
            item.source_id: item
            for item in self.project.items.values()
            if item.source == "character_scan"
        }
        added = 0
        updated = 0
        for character in characters:
            year = int(character.get("year", 0))
            name = str(character.get("name", "")).strip()
            alterego = str(character.get("alterego", "")).strip()
            folder_name = str(character.get("folder_name", ""))
            source_id = f"character:{year}:{folder_name}:{icon_field}"
            label = " — ".join(
                part for part in (alterego, name) if part
            ) or f"Personaje {year}"
            image_path = str(character.get("image_path", ""))
            metadata = {
                "year": year,
                "position": int(character.get("position", 0)),
                "name": name,
                "alterego": alterego,
                "folder_name": folder_name,
                "credential_path": str(
                    character.get("character_json_path", "")
                ),
                "icon_field": icon_field,
            }
            current_item = existing.get(source_id)
            if current_item is not None:
                if (
                    current_item.image_path != image_path
                    or current_item.text != label
                    or current_item.metadata != metadata
                ):
                    current_item.image_path = image_path
                    current_item.text = label
                    current_item.metadata = metadata
                    updated += 1
                continue

            self.project.add_item(
                TierItem(
                    kind="character",
                    text=label,
                    image_path=image_path,
                    source="character_scan",
                    source_id=source_id,
                    metadata=metadata,
                )
            )
            added += 1

        if added or updated:
            self._render_project()
            self._mark_dirty()
        self.statusBar().showMessage(
            f"{added} personajes añadidos y {updated} actualizados "
            f"desde todas las carpetas ({icon_field}).",
            6000,
        )

    def export_png(self) -> None:
        """Capture only the tier rows and optionally save or copy the image."""
        self.project.title = self.title_edit.text().strip() or "Tierlist"
        self.project.description = self.description_edit.toPlainText()

        dialog = QMessageBox(self)
        dialog.setWindowTitle("Exportar Tierlist")
        dialog.setText("La exportación incluirá el título, la descripción y los niveles.")
        include_controls = QCheckBox("Incluir controles de edición")
        include_controls.setChecked(False)
        dialog.setCheckBox(include_controls)
        save_button = dialog.addButton(
            "Guardar PNG",
            QMessageBox.ButtonRole.AcceptRole,
        )
        copy_button = dialog.addButton(
            "Copiar al portapapeles",
            QMessageBox.ButtonRole.ActionRole,
        )
        dialog.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        dialog.exec()
        selected_button = dialog.clickedButton()
        if selected_button not in (save_button, copy_button):
            return

        panels = [
            (row.control_panel, row.control_panel.isVisible())
            for row in getattr(self, "_tier_row_widgets", [])
        ]
        try:
            if not include_controls.isChecked():
                for panel, _was_visible in panels:
                    panel.hide()

            self.tiers_layout.activate()
            self.tiers_container.adjustSize()
            self.tiers_container.ensurePolished()
            rows_pixmap = self.tiers_container.grab()
        finally:
            for panel, was_visible in panels:
                panel.setVisible(was_visible)

        if rows_pixmap.isNull():
            QMessageBox.warning(
                self,
                "Exportar Tierlist",
                "No se pudo generar la captura de los niveles.",
            )
            return

        width = max(rows_pixmap.width(), 520)
        margin = 22
        title_font = QFont("Arial", 16, QFont.Weight.Bold)
        description_font = QFont("Arial", 10)
        title_metrics = QFontMetrics(title_font)
        description_metrics = QFontMetrics(description_font)
        title_height = max(24, title_metrics.height())
        description_text = self.project.description.strip()
        description_rect = description_metrics.boundingRect(
            0,
            0,
            width - margin * 2,
            120,
            Qt.TextFlag.TextWordWrap,
            description_text,
        ) if description_text else None
        description_height = (
            description_rect.height() if description_rect is not None else 0
        )
        header_height = margin + title_height + (
            8 + description_height if description_height else 0
        ) + 14

        export_pixmap = QPixmap(width, header_height + rows_pixmap.height())
        export_pixmap.fill(QColor("#171717"))
        painter = QPainter(export_pixmap)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(title_font)
        painter.drawText(
            margin,
            margin + title_metrics.ascent(),
            self.project.title,
        )
        if description_rect is not None:
            painter.setFont(description_font)
            painter.setPen(QColor("#c7c7c7"))
            painter.drawText(
                margin,
                margin + title_height + 8,
                width - margin * 2,
                description_height + 4,
                Qt.TextFlag.TextWordWrap,
                description_text,
            )
        painter.drawPixmap(0, header_height, rows_pixmap)
        painter.end()

        if selected_button is copy_button:
            from PyQt6.QtWidgets import QApplication
            QApplication.clipboard().setPixmap(export_pixmap)
            self.statusBar().showMessage(
                "Tierlist copiada al portapapeles.", 4000
            )
            return

        safe_title = "".join(
            character
            if character.isalnum() or character in ("-", "_")
            else "_"
            for character in self.project.title
        ).strip("_") or "Tierlist"
        suggested = TierListProjectStore.default_directory() / f"{safe_title}.png"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar Tierlist como PNG",
            str(suggested),
            "Imagen PNG (*.png)",
        )
        if not filename:
            return
        output = Path(filename).expanduser()
        if output.suffix.lower() != ".png":
            output = output.with_suffix(".png")
        if not export_pixmap.save(str(output), "PNG"):
            QMessageBox.critical(
                self,
                "Exportar Tierlist",
                f"No se pudo guardar la imagen:\n{output}",
            )
            return
        self.statusBar().showMessage(
            f"Tierlist exportada: {output}", 6000
        )

    def closeEvent(self, event) -> None:
        if self._confirm_discard_changes():
            event.accept()
        else:
            event.ignore()
