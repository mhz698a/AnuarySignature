# domain_visor/scene_view.py

import json
import os
import subprocess
import sys
import traceback
from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QGraphicsView, QGraphicsScene, QSplitter, QPushButton,
    QMenuBar, QMenu, QSlider, QMessageBox, QFileDialog, QLabel
)
from PyQt6.QtCore import Qt, QSettings, QByteArray, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QPainter, QShortcut, QKeySequence, QActionGroup
)

from const import APP_NAME
from domain_visor.theme import Theme
from domain_visor.dependent_path_dialog import DependentPathDialog
from engines.runtime_config import DEFAULT_DEPENDENT_PATH, get_dependent_path
from engines.structure_paths import get_structure_dir
from engines.crayonshell_integration import (
    CRAYONSHELL_ROOT_PATH_KEY,
    publish_infrastructure_to_crayonshell,
    publish_verbose_resolutions_to_crayonshell,
)
from engines.domain_infrastructure import (
    DOMAIN_CLASSIFICATION_PROPERTIES,
    ensure_domain_property_default,
)
from engines.render_engine import RenderEngine
from character_visor.json_editor import JSONEditorPanel
from character_visor.character_manager import CharacterManager
from domain_visor.progress_dialog import ProgressDialog
from year_visor.year_item import YearItem
from domain_visor.about_dialog import AboutDialog
from domain_visor.verbose_resolve_dialog import VerboseResolveDialog
from domain_visor.structure_status_monitor import StructureStatusMonitor
from character_visor.character_row_item import IMAGE_CACHE, PIXMAP_CACHE

class ZoomableGraphicsView(QGraphicsView):
    """
    Vista de QGraphics personalizada con zoom mediante Ctrl + rueda y navegación.
    """

    zoom_changed = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.zoom_factor = 1.0
        self.min_zoom = 0.2
        self.max_zoom = 5.0
        self.zoom_slider = None

        # Anclar el zoom en el centro de la vista
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheBackground)
        self.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate
        )
        self.viewport().setAttribute(
            Qt.WidgetAttribute.WA_OpaquePaintEvent, True
        )

        # Crear el botón flotante
        self.toggle_button = QPushButton("◀", self)
        self.toggle_button.setStyleSheet("""
            QPushButton {
                background-color: #2d2d2d;
                color: #ffffff;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px 12px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #3e3e42;
                border-color: #85c1e9;
            }
            QPushButton:pressed {
                background-color: #1e1e1e;
            }
        """)
        self.toggle_button.adjustSize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_controls_position()

    def update_controls_position(self):
        scrollbar_height = (
            self.horizontalScrollBar().height()
            if self.horizontalScrollBar().isVisible()
            else 0
        )
        x = 15
        y = self.height() - self.toggle_button.height() - 15 - scrollbar_height
        self.toggle_button.move(x, y)

    def update_button_position(self):
        self.update_controls_position()

    def _on_slider_value_changed(self, value):
        target_zoom = max(
            self.min_zoom,
            min(self.max_zoom, value / 100.0)
        )
        if self.zoom_factor != target_zoom:
            relative_factor = target_zoom / self.zoom_factor
            self.scale(relative_factor, relative_factor)
            self.zoom_factor = target_zoom
            self.zoom_changed.emit(self.zoom_factor)

    def _sync_slider(self):
        if self.zoom_slider is not None:
            self.zoom_slider.blockSignals(True)
            self.zoom_slider.setValue(int(round(self.zoom_factor * 100)))
            self.zoom_slider.blockSignals(False)
        self.zoom_changed.emit(self.zoom_factor)

    def wheelEvent(self, event):
        # La rueda normal desplaza verticalmente la escena. Ctrl + rueda se
        # reserva exclusivamente al zoom y nunca se propaga al scroll del visor.
        modifiers = event.modifiers()
        if not (modifiers & Qt.KeyboardModifier.ControlModifier):
            super().wheelEvent(event)
            return

        angle_delta = event.angleDelta().y()
        if angle_delta == 0:
            event.accept()
            return

        zoom_step = 1.15
        new_zoom = (
            self.zoom_factor * zoom_step
            if angle_delta > 0
            else self.zoom_factor / zoom_step
        )
        new_zoom = max(self.min_zoom, min(self.max_zoom, new_zoom))

        if new_zoom != self.zoom_factor:
            relative_factor = new_zoom / self.zoom_factor
            self.scale(relative_factor, relative_factor)
            self.zoom_factor = new_zoom
            self._sync_slider()

        event.accept()

    def zoom_in(self):
        new_zoom = self.zoom_factor * 1.15
        if new_zoom <= self.max_zoom:
            relative_factor = new_zoom / self.zoom_factor
            self.scale(relative_factor, relative_factor)
            self.zoom_factor = new_zoom
            self._sync_slider()

    def zoom_out(self):
        new_zoom = self.zoom_factor / 1.15
        if new_zoom >= self.min_zoom:
            relative_factor = new_zoom / self.zoom_factor
            self.scale(relative_factor, relative_factor)
            self.zoom_factor = new_zoom
            self._sync_slider()

    def zoom_reset(self):
        if self.zoom_factor != 1.0:
            relative_factor = 1.0 / self.zoom_factor
            self.scale(relative_factor, relative_factor)
            self.zoom_factor = 1.0
            self._sync_slider()


class VasculumApp(QMainWindow):
    """
    Ventana principal del visor de infraestructura.
    Responsable únicamente de configurar la ventana principal, la vista y la escena de QGraphics.
    Delega todo el renderizado y la lógica de creación de gráficos al RenderEngine.
    """

    galleryanuary_requested = pyqtSignal(str)

    def __init__(self, json_path, json_title, dependent_path=None):
        super().__init__()
        self.json_path = json_path
        self._json_title = json_title
        self._first_show = True
        self._startup_complete = False
        self._startup_loading_started = False
        self._closing_application = False
        self.setWindowTitle(f"{APP_NAME} - Infrastructure Map")
        self.setStyleSheet(f"background-color: {Theme.APP_BACKGROUND}; color: {Theme.TEXT_WHITE};")
        
        self.settings = QSettings("etudetools", "year_struct_vasculum")
        self.dependent_path = (
            Path(dependent_path).expanduser()
            if dependent_path is not None
            else get_dependent_path(self.settings)
        )
        self._allow_application_exit = False
        self.tray_controller = None
        self.galleryanuary_requested.connect(
            self.open_credential_with_galleryanuary
        )
        self.init_ui()

        from engines.character_refresh_server import CharacterRefreshServer

        self.character_refresh_server = CharacterRefreshServer(self)

    def init_ui(self):
        self.character_manager = CharacterManager(base_path=self.dependent_path)
        self.character_icon_display_field = self._normalize_character_icon_display_field(
            self.settings.value("character_icon_display_field", "icon_path")
        )
        self.character_manager.display_icon_field = (
            self.character_icon_display_field
        )
        # Sincronizar el gestor de personajes a nivel de YearItem
        YearItem._char_manager = self.character_manager

        # 1. Crear el splitter central
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setStyleSheet("""
            QSplitter::handle {
                background-color: #3e3e42;
                width: 4px;
            }
        """)

        # 2. Configurar JSONEditorPanel en la izquierda
        self.json_panel = JSONEditorPanel(self)
        self.splitter.addWidget(self.json_panel)

        # 3. Configurar ZoomableGraphicsView como panel derecho
        self.view = ZoomableGraphicsView()
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setBackgroundBrush(QBrush(QColor(Theme.DOMAIN_VIEW_BACKGROUND)))
        
        # Soportar arrastre directo estilo mano además de las barras de desplazamiento (Paso 2)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.splitter.addWidget(self.view)

        # El control del zoom vive en la barra de estado, fuera del área de dibujo.
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.zoom_slider.setRange(
            int(self.view.min_zoom * 100),
            int(self.view.max_zoom * 100)
        )
        self.zoom_slider.setValue(int(self.view.zoom_factor * 100))
        self.zoom_slider.setFixedWidth(150)
        self.zoom_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                border: 1px solid #555555;
                height: 6px;
                background: #2d2d2d;
                margin: 2px 0;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #85c1e9;
                border: 1px solid #555555;
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }
            QSlider::handle:horizontal:hover {
                background: #aed6f1;
            }
        """)
        self.view.zoom_slider = self.zoom_slider
        self.zoom_slider.valueChanged.connect(self.view._on_slider_value_changed)

        self.zoom_percentage_label = QLabel("100%", self)
        self.zoom_percentage_label.setMinimumWidth(48)
        self.zoom_percentage_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.view.zoom_changed.connect(self.update_zoom_percentage)

        status_bar = self.statusBar()
        status_bar.setStyleSheet("""
            QStatusBar {
                background-color: #1b1b1b;
                color: #d4d4d4;
                border-top: 1px solid #333333;
            }
            QStatusBar::item {
                border: none;
            }
        """)
        

        self.structure_status_label = QLabel("STRUCTURE · …", self)
        self.structure_status_label.setMinimumWidth(150)
        self.structure_status_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.structure_status_label.setStyleSheet(
            "color: #bdbdbd; padding-left: 10px; padding-right: 8px;"
        )
        self.structure_status_label.setToolTip(
            "Comprobando el estado local y remoto del repositorio privado Structure."
        )
        status_bar.addPermanentWidget(self.structure_status_label)

        self.structure_status_monitor = StructureStatusMonitor(parent=self)
        self.structure_status_monitor.status_changed.connect(
            self._update_structure_status_indicator
        )
        self._structure_sync_dialog_waiting = False
        self.structure_status_monitor.start()
        
        zoom_label = QLabel("Zoom", self)
        zoom_label.setStyleSheet("color: #bdbdbd; padding-left: 6px;")
        self.zoom_percentage_label.setStyleSheet("color: #ffffff; padding-right: 8px;")
        status_bar.addPermanentWidget(zoom_label)
        status_bar.addPermanentWidget(self.zoom_slider)
        status_bar.addPermanentWidget(self.zoom_percentage_label)

        status_bar.showMessage("Visor de dominios listo", 3000)

        # 4. Crear la escena y asignarla al View
        self.scene = QGraphicsScene()
        self.scene.setBackgroundBrush(QBrush(QColor(Theme.DOMAIN_VIEW_BACKGROUND)))
        self.view.setScene(self.scene)

        # 5. Instanciar RenderEngine para delegar el renderizado
        self.render_engine = RenderEngine(self.character_manager)

        # Cargar archivo JSON e inicializar el tree view
        self.load_initial_json()

        # Conectar cambios del tree view para el guardado automático y renderizado
        self.json_panel.tree.json_changed.connect(self.on_json_data_changed)
        self.json_panel.update_requested.connect(self.on_json_data_changed)

        # 6. Configurar atajos de teclado para Zoom (Paso 2)
        self.setup_shortcuts()

        # 7. Configurar vista central y tamaño mínimo, y restaurar estado de splitter
        self.setCentralWidget(self.splitter)
        self.setMinimumSize(1400, 700)

        self.restore_splitter_state()

        # Restaurar estado visible de la edición del JSON
        self.restore_editor_visible_state()

        # Conectar el botón para mostrar/ocultar el editor
        self.view.toggle_button.clicked.connect(self.toggle_json_editor)

        # 7.5. Configurar barra de menú oscura "Archivo" y "Ayuda"
        self.menu_bar = self.menuBar()
        self.menu_bar.setStyleSheet("""
            QMenuBar {
                background-color: #1e1e1e;
                color: #ffffff;
                border-bottom: 1px solid #3e3e42;
                font-family: Arial;
                font-size: 12px;
            }
            QMenuBar::item {
                background-color: transparent;
                padding: 4px 10px;
            }
            QMenuBar::item:selected {
                background-color: #2d2d2d;
                color: #ffffff;
            }
            QMenu {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #3e3e42;
                font-family: Arial;
                font-size: 12px;
            }
            QMenu::item {
                padding: 6px 20px;
                background-color: transparent;
            }
            QMenu::item:selected {
                background-color: #2d2d2d;
                color: #ffffff;
            }
        """)

        file_menu = self.menu_bar.addMenu("Archivo")
        self.refresh_action = file_menu.addAction("Refresh")
        self.refresh_action.setShortcut(QKeySequence("F5"))
        self.refresh_action.triggered.connect(self.refresh_data)

        self.regen_cache_action = file_menu.addAction("Regenerar caché y recargar renderizado")
        self.regen_cache_action.triggered.connect(self.confirm_and_regenerate_cache)

        settings_menu = self.menu_bar.addMenu("Ajustes")
        self.manage_contacts_action = settings_menu.addAction(
            "Gestionar Contactos"
        )
        self.manage_contacts_action.triggered.connect(
            lambda *_: self.open_note_contacts_manager()
        )

        self.manage_note_classifications_action = settings_menu.addAction(
            "Gestionar Clasificación de Notas"
        )
        self.manage_note_classifications_action.triggered.connect(
            lambda *_: self.open_note_classifications_manager()
        )
        self.structure_sync_action = settings_menu.addAction(
            "Sincronizar Structure con GitHub"
        )
        self.structure_sync_action.triggered.connect(
            lambda *_: self.open_structure_sync_dialog()
        )
        self.year_structure_editor_action = settings_menu.addAction(
            "Editar plantilla y Estructura de años"
        )
        self.year_structure_editor_action.triggered.connect(
            lambda *_: self.open_year_structure_editor()
        )
        self.update_crayonshell_infrastructure_action = settings_menu.addAction(
            "Actualizar infraestructura para CrayonShell"
        )
        self.update_crayonshell_infrastructure_action.triggered.connect(
            lambda *_: self.update_crayonshell_infrastructure()
        )
        self.update_crayonshell_verbose_resolutions_action = settings_menu.addAction(
            "Actualizar resoluciones verbosas para CrayonShell"
        )
        self.update_crayonshell_verbose_resolutions_action.triggered.connect(
            lambda *_: self.update_crayonshell_verbose_resolutions()
        )
        self.assign_crayonshell_path_action = settings_menu.addAction(
            "Asignar ruta de CrayonShell"
        )
        self.assign_crayonshell_path_action.triggered.connect(
            lambda *_: self.assign_crayonshell_path()
        )
        crayonshell_path_configured = bool(self._get_crayonshell_root_path())
        self.update_crayonshell_infrastructure_action.setEnabled(
            crayonshell_path_configured
        )
        self.update_crayonshell_verbose_resolutions_action.setEnabled(
            crayonshell_path_configured
        )
        settings_menu.addSeparator()

        self.dependent_path_action = settings_menu.addAction(
            "Agregar unidad dependientes"
        )
        self.dependent_path_action.triggered.connect(self.configure_dependent_path)

        self.galleryanuary_access_action = settings_menu.addAction(
            "Definir Acceso a GalleryAnuary"
        )
        self.galleryanuary_access_action.triggered.connect(
            self.define_galleryanuary_access
        )

        settings_menu.addSeparator()
        self.character_icon_display_menu = settings_menu.addMenu(
            "Icono de personajes"
        )
        self.character_icon_display_group = QActionGroup(self)
        self.character_icon_display_group.setExclusive(True)

        self.character_icon_alterego_action = self.character_icon_display_menu.addAction(
            "Alterego"
        )
        self.character_icon_alterego_action.setCheckable(True)
        self.character_icon_display_group.addAction(
            self.character_icon_alterego_action
        )
        self.character_icon_alterego_action.triggered.connect(
            lambda *_: self.set_character_icon_display_field("icon_path")
        )

        self.character_icon_second_action = self.character_icon_display_menu.addAction(
            "Second"
        )
        self.character_icon_second_action.setCheckable(True)
        self.character_icon_display_group.addAction(
            self.character_icon_second_action
        )
        self.character_icon_second_action.triggered.connect(
            lambda *_: self.set_character_icon_display_field("icon_snd_path")
        )
        self._update_character_icon_display_actions()

        tools_menu = self.menu_bar.addMenu("Herramientas")
        tools_menu.addSeparator()
        self.tierlist_action = tools_menu.addAction("Tierlist")
        self.tierlist_action.triggered.connect(
            lambda *_: self.open_tierlist()
        )
        self.write_note_action = tools_menu.addAction("Escribir una nota")
        self.write_note_action.triggered.connect(
            lambda *_: self.open_knowledge_note()
        )
        self.verbose_resolve_action = tools_menu.addAction(
            "Gestionar resoluciones verbosas"
        )
        self.verbose_resolve_action.triggered.connect(
            self.manage_verbose_resolutions
        )
        self.dependent_directory_report_action = tools_menu.addAction(
            "Generar/actualizar reporte de la unidad dependiente"
        )
        self.dependent_directory_report_action.triggered.connect(
            lambda *_: self.generate_dependent_directory_report()
        )
        self.character_backup_action = tools_menu.addAction(
            "Respaldar credenciales e iconos de personajes en Structure"
        )
        self.character_backup_action.triggered.connect(
            lambda *_: self.open_character_credential_backup()
        )
        self.structure_orders_action = tools_menu.addAction(
            "Revisar órdenes de GitHub"
        )
        self.structure_orders_action.triggered.connect(
            lambda *_: self.open_structure_orders_dialog()
        )
        self.character_cache_sync_action = tools_menu.addAction(
            "Aplicar cambios de caché a credenciales locales"
        )
        self.character_cache_sync_action.triggered.connect(
            lambda *_: self.open_character_cache_sync_dialog()
        )

        help_menu = self.menu_bar.addMenu("Ayuda")
        self.about_action = help_menu.addAction("Acerca de...")
        self.about_action.triggered.connect(self.show_about_dialog)

        # El progreso se inicia desde el entry point después de adquirir el mutex
        # y configurar la bandeja. La ventana principal permanece oculta durante la carga.
        self.progress_dialog = ProgressDialog(self.character_manager, None)
        self.progress_dialog.finished.connect(self._complete_initial_startup)

    def start_initial_loading(self):
        """Inicia una sola vez el diálogo de progreso de arranque."""
        if self._startup_loading_started:
            return
        self._startup_loading_started = True
        self.progress_dialog.start_loading()

    def _complete_initial_startup(self, result=None):
        """Termina la carga y prepara el visor sin mostrar la ventana principal."""
        if self._closing_application:
            return
        self._startup_complete = True
        if not self.character_refresh_server.start():
            self.show_status_message(
                "No se pudo iniciar el servicio local de actualización de personajes.",
                10000,
            )
        self.trigger_render()
        try:
            from engines.character_cache_sync import CharacterCacheSyncService

            cache_sync = CharacterCacheSyncService(
                dependent_path=self.dependent_path,
                character_manager=self.character_manager,
            )
            if cache_sync.has_pending_snapshot():
                self.show_status_message(
                    "Hay cambios de caché Structure pendientes de aplicar a las "
                    "credenciales locales. Usa Herramientas → Aplicar cambios de caché.",
                    9000,
                )
        except Exception:
            pass
        # El visor permanece oculto; el usuario puede mostrarlo desde la bandeja.

    def open_year_structure_editor(self):
        """Open the folders.json editor only after background Git status work is idle."""
        self.structure_status_monitor.pause()
        if self.structure_status_monitor.is_busy():
            if not getattr(self, "_year_structure_editor_waiting", False):
                self._year_structure_editor_waiting = True
                self.structure_status_monitor.idle.connect(
                    self._open_year_structure_editor_when_idle
                )
            self.show_status_message(
                "Esperando a que termine la comprobación de Structure…", 3000
            )
            return
        self._open_year_structure_editor_when_idle()

    def _open_year_structure_editor_when_idle(self):
        """Edit the shared year template without competing with Structure Git polling."""
        if getattr(self, "_year_structure_editor_waiting", False):
            try:
                self.structure_status_monitor.idle.disconnect(
                    self._open_year_structure_editor_when_idle
                )
            except (TypeError, RuntimeError):
                pass
            self._year_structure_editor_waiting = False

        try:
            from domain_visor.year_structure_editor_dialog import (
                YearStructureEditorDialog,
            )

            dialog = YearStructureEditorDialog(self.dependent_path, self)
            dialog.exec()
            if dialog.applied:
                self.show_status_message(
                    "Plantilla folders.json guardada y estructura de años actualizada. "
                    "Revisa PUSH para publicar los cambios.",
                    7000,
                )
                self.refresh_data()
        except Exception as error:
            QMessageBox.critical(
                self,
                "Editar plantilla y Estructura de años",
                f"No se pudo abrir o actualizar la plantilla:\n{error}",
            )
        finally:
            self.structure_status_monitor.resume(refresh_immediately=True)

    def _get_crayonshell_root_path(self):
        """Return the configured CrayonShell folder in the foobar2000 profile."""
        configured = str(
            self.settings.value(CRAYONSHELL_ROOT_PATH_KEY, "") or ""
        ).strip()
        return Path(configured).expanduser() if configured else None

    def assign_crayonshell_path(self):
        """Select and persist CrayonShell's profile folder."""
        configured = self._get_crayonshell_root_path()
        start_directory = str(configured) if configured and configured.is_dir() else str(Path.home())
        selected_path = QFileDialog.getExistingDirectory(
            self,
            "Asignar ruta de CrayonShell",
            start_directory,
            QFileDialog.Option.ShowDirsOnly,
        )
        if not selected_path:
            return

        path = Path(selected_path).expanduser().resolve()
        if not path.is_dir():
            QMessageBox.warning(
                self,
                "Ruta de CrayonShell",
                f"La carpeta seleccionada no existe:\n{path}",
            )
            return

        self.settings.setValue(CRAYONSHELL_ROOT_PATH_KEY, str(path))
        self.update_crayonshell_infrastructure_action.setEnabled(True)
        self.update_crayonshell_verbose_resolutions_action.setEnabled(True)
        QMessageBox.information(
            self,
            "Ruta de CrayonShell guardada",
            "La infraestructura se copiará en:\n"
            f"{path / 'data' / 'infrastructure.json'}",
        )

    def update_crayonshell_infrastructure(self):
        """Publish the current Structure infrastructure JSON to CrayonShell's data folder."""
        root = self._get_crayonshell_root_path()
        if root is None or not root.is_dir():
            self.update_crayonshell_infrastructure_action.setEnabled(False)
            QMessageBox.warning(
                self,
                "Actualizar infraestructura para CrayonShell",
                "Primero asigna la carpeta CrayonShell desde Ajustes > Asignar ruta de CrayonShell.",
            )
            return

        try:
            destination = publish_infrastructure_to_crayonshell(self.json_path, root)
        except Exception as error:
            QMessageBox.critical(
                self,
                "Actualizar infraestructura para CrayonShell",
                f"No se pudo actualizar infrastructure.json:\n{error}",
            )
            return

        QMessageBox.information(
            self,
            "Infraestructura de CrayonShell actualizada",
            f"Se copió la infraestructura actual a:\n{destination}",
        )


    def update_crayonshell_verbose_resolutions(self):
        """Publish both verbose-resolution JSON maps to the local CrayonShell profile."""
        root = self._get_crayonshell_root_path()
        if root is None or not root.is_dir():
            self.update_crayonshell_verbose_resolutions_action.setEnabled(False)
            QMessageBox.warning(
                self,
                "Actualizar resoluciones verbosas para CrayonShell",
                "Primero asigna la carpeta CrayonShell desde Ajustes > Asignar ruta de CrayonShell.",
            )
            return

        structure_dir = get_structure_dir()
        architecture_path = structure_dir / "verbose_architecture.json"
        business_path = structure_dir / "verbose_business.json"
        try:
            destinations = publish_verbose_resolutions_to_crayonshell(
                architecture_path,
                business_path,
                root,
            )
        except Exception as error:
            QMessageBox.critical(
                self,
                "Actualizar resoluciones verbosas para CrayonShell",
                f"No se pudieron exportar los JSON de resoluciones verbosas:\n{error}",
            )
            return

        QMessageBox.information(
            self,
            "Resoluciones verbosas exportadas",
            "Se exportaron Architecture y Business a:\n"
            + "\n".join(str(destination) for destination in destinations),
        )

    def configure_dependent_path(self):
        """Permite seleccionar y guardar la carpeta raíz de los datos dependientes."""
        dialog = DependentPathDialog(self.dependent_path, self)
        dialog.path_selected.connect(self._set_dependent_path)
        dialog.exec()

    def _set_dependent_path(self, selected_path):
        path = Path(selected_path).expanduser()
        if not path.is_dir():
            QMessageBox.warning(
                self,
                "Carpeta dependiente",
                f"La carpeta seleccionada no existe:\n{path}",
            )
            return

        self.dependent_path = path
        self.settings.setValue("dependent_container_path", str(path))
        self.character_manager.base_path = path
        from signwrite.service import KnowledgeEtudeService
        note_service = KnowledgeEtudeService.instance()
        if note_service is not None:
            note_service.set_base_path(path)
        self.show_status_message(
            f"Carpeta dependiente guardada: {path}", 5000
        )

    def open_tierlist(self):
        """Open the integrated Tierlist tool as a reusable independent window."""
        current = getattr(self, "_tierlist_window", None)
        if current is not None:
            try:
                if current.isVisible():
                    current.raise_()
                    current.activateWindow()
                    return
            except RuntimeError:
                self._tierlist_window = None

        from tierlist.window import TierListWindow

        window = TierListWindow(
            character_manager=self.character_manager,
            parent=self,
        )
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        window.destroyed.connect(
            lambda *_: setattr(self, "_tierlist_window", None)
        )
        self._tierlist_window = window
        window.show()
        window.raise_()
        window.activateWindow()

    def open_character_credential_backup(self):
        """Back up all on-disk character credentials to the local Structure checkout."""
        from domain_visor.character_credential_backup_dialog import (
            CharacterCredentialBackupDialog,
        )

        self.structure_status_monitor.pause()
        try:
            dialog = CharacterCredentialBackupDialog(
                self.dependent_path,
                self.character_manager._cache,
                self,
            )
            dialog.exec()
            if dialog.backup_result is not None:
                result = dialog.backup_result
                self.show_status_message(
                    f"Respaldo Structure: {result.get('backed_up', 0)} personajes, "
                    f"{result.get('failed', 0)} errores. Revisa PUSH para publicarlo.",
                    7000,
                )
        finally:
            self.structure_status_monitor.resume(refresh_immediately=True)

    def open_structure_orders_dialog(self):
        """Review and explicitly approve pending GitHub orders for the dependent unit."""
        from domain_visor.structure_orders_dialog import StructureOrdersDialog

        self.structure_status_monitor.pause()
        try:
            dialog = StructureOrdersDialog(
                dependent_path=self.dependent_path,
                character_manager=self.character_manager,
                parent=self,
            )
            dialog.exec()
            if dialog.orders_applied:
                self.character_manager.load_cache_file()
                self.refresh_data()
        finally:
            self.structure_status_monitor.resume(refresh_immediately=True)

    def open_character_cache_sync_dialog(
        self,
        refresh_after: bool = True,
        capture_current: bool = False,
    ):
        """Review Structure cache differences and optionally apply selected local fields."""
        from domain_visor.character_cache_sync_dialog import CharacterCacheSyncDialog
        from engines.character_cache_sync import CharacterCacheSyncService

        try:
            service = CharacterCacheSyncService(
                dependent_path=self.dependent_path,
                character_manager=self.character_manager,
            )
            if capture_current:
                snapshot = service.capture_pending_snapshot()
            else:
                service.ensure_pending_snapshot()
                snapshot = None

            dialog = CharacterCacheSyncDialog(
                service,
                self,
                close_when_empty=capture_current,
            )
            dialog.exec()
            if dialog.applied:
                result = dialog.apply_result or {}
                remaining = result.get("remaining_changes")
                remaining_text = (
                    str(remaining) if remaining is not None else "sin verificar"
                )
                self.show_status_message(
                    f"Credenciales locales actualizadas: "
                    f"{result.get('applied_characters', 0)} personajes, "
                    f"{result.get('applied_fields', 0)} campos. "
                    f"Cambios pendientes: {remaining_text}. "
                    "Se creó un respaldo previo en AppData.",
                    7000,
                )
                if refresh_after:
                    self.refresh_data()
            elif snapshot and service.has_pending_snapshot() and not dialog.discarded:
                self.show_status_message(
                    f"Snapshot de caché preservado para revisión: "
                    f"{snapshot.get('character_count', 0)} personajes.",
                    6000,
                )
            return dialog.applied
        except Exception as error:
            QMessageBox.critical(
                self,
                "Sincronización de credenciales",
                f"No se pudo preparar la comparación de caché:\n{error}",
            )
            return None if capture_current else False

    def generate_dependent_directory_report(self):
        """Generate the directory and character-credential report for the configured unit."""
        from domain_visor.dependent_directory_report_dialog import (
            DependentDirectoryReportDialog,
        )

        dialog = DependentDirectoryReportDialog(self.dependent_path, self)
        dialog.exec()

        if dialog.preferences_saved:
            self.structure_status_monitor.refresh_now()

        if dialog.report_generated:
            result = dialog.report_result or {}
            self.show_status_message(
                "Reporte de unidad dependiente actualizado: "
                f"{result.get('directory_count', 0)} directorios, "
                f"{result.get('excluded_directory_count', 0)} carpetas excluidas, "
                f"{result.get('character_count', 0)} personajes y "
                f"{result.get('credential_found_count', 0)} credenciales localizadas.",
                7000,
            )
        elif dialog.preferences_saved:
            self.show_status_message(
                "Las preferencias de exclusión se guardaron en Structure. "
                "El reporte anterior se conserva porque no se completó la generación.",
                8000,
            )

    def manage_verbose_resolutions(self):
        """Abre la tabla editable para las resoluciones verbosas."""
        structure_dir = get_structure_dir()
        architecture_path = structure_dir / "verbose_architecture.json"
        business_path = structure_dir / "verbose_business.json"

        try:
            dialog = VerboseResolveDialog(
                architecture_path=architecture_path,
                business_path=business_path,
                parent=self,
            )
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.critical(
                self,
                "Verbose Resolve Table",
                "No se pudieron cargar los archivos de resoluciones verbosas:\n"
                f"{error}",
            )
            return

        dialog.saved.connect(
            lambda: self.show_status_message(
                "Resoluciones verbosas guardadas correctamente.", 4000
            )
        )
        dialog.exec()

    def define_galleryanuary_access(self):
        """Selecciona y persiste el ejecutable o script de GalleryAnuary."""
        configured_path = str(
            self.settings.value("galleryanuary_executable", "") or ""
        )
        start_directory = (
            str(Path(configured_path).parent)
            if configured_path and Path(configured_path).is_file()
            else str(Path.home())
        )
        selected_path, _ = QFileDialog.getOpenFileName(
            self,
            "Definir acceso a GalleryAnuary",
            start_directory,
            "GalleryAnuary (GalleryAnuary.exe app.py app.pyw);;"
            "Aplicaciones (*.exe);;Scripts Python (*.py *.pyw);;Todos los archivos (*)"
        )
        if not selected_path:
            return

        selected_file = Path(selected_path).expanduser().resolve()
        if not selected_file.is_file():
            QMessageBox.warning(
                self,
                "GalleryAnuary",
                f"El archivo seleccionado no existe:\n{selected_file}"
            )
            return

        if selected_file.suffix.lower() not in {".exe", ".py", ".pyw"}:
            QMessageBox.warning(
                self,
                "GalleryAnuary",
                "Selecciona el ejecutable de GalleryAnuary o su archivo app.py/app.pyw."
            )
            return

        self.settings.setValue("galleryanuary_executable", str(selected_file))
        QMessageBox.information(
            self,
            "GalleryAnuary",
            f"Acceso guardado:\n{selected_file}"
        )

    def open_credential_with_galleryanuary(self, credential_directory):
        """Inicia GalleryAnuary y le pasa la carpeta que contiene la credencial."""
        configured_path = str(
            self.settings.value("galleryanuary_executable", "") or ""
        ).strip()
        if not configured_path:
            QMessageBox.warning(
                self,
                "GalleryAnuary",
                "Primero define el acceso desde Ajustes > Definir Acceso a GalleryAnuary."
            )
            return

        gallery_path = Path(configured_path).expanduser()
        if not gallery_path.is_file():
            QMessageBox.warning(
                self,
                "GalleryAnuary",
                f"El ejecutable configurado no existe:\n{gallery_path}\n"
                "Vuelve a definir el acceso desde el menú Ajustes."
            )
            return

        credential_path = Path(credential_directory).expanduser()
        if not credential_path.is_dir():
            QMessageBox.warning(
                self,
                "GalleryAnuary",
                f"No se encontró la carpeta de la credencial:\n{credential_path}"
            )
            return

        if gallery_path.suffix.lower() in {".py", ".pyw"}:
            python_executable = sys.executable
            if sys.platform == "win32" and Path(sys.executable).with_name("pythonw.exe").is_file():
                python_executable = str(Path(sys.executable).with_name("pythonw.exe"))
            command = [python_executable, str(gallery_path.resolve()), str(credential_path.resolve())]
        else:
            command = [str(gallery_path.resolve()), str(credential_path.resolve())]

        try:
            subprocess.Popen(
                command,
                cwd=str(gallery_path.resolve().parent),
                close_fds=True
            )
        except OSError as error:
            QMessageBox.critical(
                self,
                "GalleryAnuary",
                f"No se pudo iniciar GalleryAnuary:\n{error}"
            )

    def update_zoom_percentage(self, zoom_factor):
        self.zoom_percentage_label.setText(f"{zoom_factor:.0%}")

    @staticmethod
    def _normalize_character_icon_display_field(value):
        """Restrict the persisted display mode to the two credential icon fields."""
        return (
            "icon_snd_path"
            if str(value or "").strip() == "icon_snd_path"
            else "icon_path"
        )

    def _update_character_icon_display_actions(self):
        field_name = self.character_icon_display_field
        self.character_icon_alterego_action.setChecked(field_name == "icon_path")
        self.character_icon_second_action.setChecked(
            field_name == "icon_snd_path"
        )

    def set_character_icon_display_field(self, field_name):
        """Persist the chosen character icon and rebuild the infrastructure view."""
        normalized_field = self._normalize_character_icon_display_field(field_name)
        if normalized_field == self.character_icon_display_field:
            self._update_character_icon_display_actions()
            return

        self.character_icon_display_field = normalized_field
        self.settings.setValue(
            "character_icon_display_field",
            self.character_icon_display_field,
        )
        self.character_manager.display_icon_field = (
            self.character_icon_display_field
        )
        self._update_character_icon_display_actions()
        self.trigger_render()
        mode_label = (
            "Second" if normalized_field == "icon_snd_path" else "Alterego"
        )
        self.show_status_message(
            f"Icono de personajes cambiado a {mode_label}.",
            3500,
        )

    def show_status_message(self, message, timeout_ms=5000):
        """Muestra mensajes temporales en la barra de estado."""
        self.statusBar().showMessage(str(message), max(0, int(timeout_ms)))

    def attach_tray_controller(self, tray_controller):
        """Asocia el controlador independiente de bandeja con la ventana."""
        self.tray_controller = tray_controller

    def show_domain_viewer(self):
        """Restaura y activa el visor sin reconstruir la escena."""
        if not self._startup_complete or self._closing_application:
            return

        # No volver a maximizar una ventana ya restaurada; solo restaurar cuando
        # esté oculta o minimizada desde el escritorio.
        if not self.isVisible() or self.isMinimized():
            self.showMaximized()

        self.raise_()
        self.activateWindow()
        # update() programa una repintada coalescida sin bloquear este callback.
        self.view.viewport().update()

    def restart_service(self):
        """Lanza el proceso auxiliar de reinicio y cierra esta instancia de inmediato."""
        entry_script = Path(sys.argv[0]).expanduser().resolve()
        restart_script = Path(__file__).resolve().parents[1] / "restart_service.py"
        if not restart_script.is_file():
            QMessageBox.warning(
                self,
                "Restart Service",
                f"No se encontró el script de reinicio:\n{restart_script}",
            )
            return

        command = [
            sys.executable,
            str(restart_script),
            str(os.getpid()),
            str(entry_script),
            *sys.argv[1:],
        ]
        creation_flags = 0
        if os.name == "nt":
            creation_flags = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )

        try:
            subprocess.Popen(
                command,
                cwd=str(entry_script.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=creation_flags,
            )
        except OSError as error:
            QMessageBox.critical(
                self,
                "Restart Service",
                f"No se pudo iniciar el proceso de reinicio:\n{error}",
            )
            return

        self._allow_application_exit = True
        self.close()

    def exit_from_tray(self):
        """Acepta el cierre solicitado y confirmado desde el menú de bandeja."""
        self._allow_application_exit = True
        self.close()

    def confirm_and_regenerate_cache(self):
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Regenerar caché")
        msg_box.setText("¿Desea continuar con la regeneración de la caché y recargar el renderizado?")
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg_box.setDefaultButton(QMessageBox.StandardButton.No)
        msg_box.setStyleSheet(f"""
            QMessageBox {{
                background-color: {Theme.APP_BACKGROUND};
                color: {Theme.TEXT_WHITE};
            }}
            QLabel {{
                color: {Theme.TEXT_WHITE};
                font-family: Arial;
                font-size: 11px;
            }}
            QPushButton {{
                background-color: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 6px 14px;
                color: {Theme.TEXT_WHITE};
                font-family: Arial;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #3e3e42;
                border-color: #85c1e9;
            }}
        """)
        reply = msg_box.exec()
        if reply == QMessageBox.StandardButton.Yes:
            self.refresh_data()

    def show_about_dialog(self):
        dlg = AboutDialog(parent=self)
        dlg.exec()

    def open_knowledge_note(self):
        """Open the non-modal SingEtude note editor."""
        from signwrite.service import request_knowledge_note
        request_knowledge_note(parent=self)

    def open_note_contacts_manager(self):
        """Open the shared note contacts manager from Settings."""
        from signwrite.service import KnowledgeEtudeService
        service = KnowledgeEtudeService.instance()
        if service is not None:
            service.open_contacts_manager(parent=self)

    def open_note_classifications_manager(self):
        """Open the shared note classifications manager from Settings."""
        from signwrite.service import KnowledgeEtudeService
        service = KnowledgeEtudeService.instance()
        if service is not None:
            service.open_classifications_manager(parent=self)

    def _update_structure_status_indicator(
        self,
        label: str,
        tooltip: str,
        color: str,
    ):
        """Update the compact GitHub status indicator beside the zoom controls."""
        self.structure_status_label.setText(label)
        self.structure_status_label.setToolTip(tooltip)
        self.structure_status_label.setStyleSheet(
            f"color: {color}; padding-left: 10px; padding-right: 8px; "
            "font-weight: bold;"
        )

    def open_structure_sync_dialog(self):
        """Pause status polling before opening the interactive Git operations."""
        self.structure_status_monitor.pause()
        if self.structure_status_monitor.is_busy():
            if not self._structure_sync_dialog_waiting:
                self._structure_sync_dialog_waiting = True
                self.structure_status_monitor.idle.connect(
                    self._open_structure_sync_dialog_when_idle
                )
            self.show_status_message(
                "Esperando a que termine la comprobación de Structure…",
                3000,
            )
            return

        self._open_structure_sync_dialog_when_idle()

    def _open_structure_sync_dialog_when_idle(self):
        """Open the sync dialog only after the status fetch releases Git."""
        if self._structure_sync_dialog_waiting:
            try:
                self.structure_status_monitor.idle.disconnect(
                    self._open_structure_sync_dialog_when_idle
                )
            except (TypeError, RuntimeError):
                pass
            self._structure_sync_dialog_waiting = False

        from domain_visor.structure_sync_dialog import StructureSyncDialog

        try:
            dialog = StructureSyncDialog(self)
            dialog.exec()
            if dialog.structure_changed:
                self._reload_structure_after_sync()
        finally:
            self.structure_status_monitor.resume(refresh_immediately=True)

    def _reload_structure_after_sync(self):
        """Capture remote character metadata before a scan can rewrite the local cache."""
        self.load_initial_json()
        preserved = self.open_character_cache_sync_dialog(
            refresh_after=False,
            capture_current=True,
        )
        if preserved is None:
            self.show_status_message(
                "La caché remota no pudo preservarse. Se canceló la recarga para "
                "evitar sobrescribir cambios que aún no han sido revisados.",
                9000,
            )
            return
        self.refresh_data()
        self.show_status_message(
            "Los datos de Structure fueron actualizados. Recargando el visor…",
            5000,
        )

    def restore_editor_visible_state(self):
        editor_visible_setting = self.settings.value("json_editor_visible")
        if editor_visible_setting is None:
            self.editor_visible = True
        elif isinstance(editor_visible_setting, str):
            self.editor_visible = (editor_visible_setting.lower() == "true")
        else:
            self.editor_visible = bool(editor_visible_setting)

        self.json_panel.setVisible(self.editor_visible)
        btn_text = "◀" if self.editor_visible else "▶"
        self.view.toggle_button.setText(btn_text)
        self.view.update_button_position()

    def toggle_json_editor(self):
        self.editor_visible = not self.editor_visible
        self.json_panel.setVisible(self.editor_visible)
        self.settings.setValue("json_editor_visible", self.editor_visible)

        btn_text = "◀" if self.editor_visible else "▶"
        self.view.toggle_button.setText(btn_text)
        self.view.update_button_position()

    def load_initial_json(self):
        try:
            with open(self.json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            # The editor is schema-flexible and renders every key from the
            # infrastructure document. Ensure the four classification keys are
            # present on older local copies, using null as the locked state.
            for property_name in DOMAIN_CLASSIFICATION_PROPERTIES:
                data = ensure_domain_property_default(
                    data,
                    property_name,
                    None,
                )
            self.json_panel.tree.load_json(data)
        except Exception as e:
            self.show_error(f"Error cargando JSON inicial:\n{str(e)}")

    def on_json_data_changed(self):
        # 1. Obtener datos actuales del árbol
        try:
            data = self.json_panel.tree.get_json()
        except Exception as e:
            self.show_error(f"Error generando estructura JSON:\n{str(e)}")
            return

        # 2. Guardar automáticamente a infrastructure.json
        try:
            with open(self.json_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self.show_error(f"Error escribiendo en archivo de infraestructura:\n{str(e)}")
            return

        # 3. Re-renderizar escena
        self.trigger_render()
        self.show_status_message("Cambios guardados.", 2500)

    def trigger_render(self):
        try:
            # Intentar renderizar
            self.render_engine.render(self.scene, self._json_title, self.json_path)
            # Si fue exitoso, ocultamos el cartel de error
            self.json_panel.error_label.setVisible(False)
        except Exception as e:
            tb = traceback.format_exc()
            self.show_error(f"Error de dibujo o validación en el renderizado:\n{tb}")

    def setup_shortcuts(self):
        # Atajos para Zoom In (Ctrl + + y Ctrl + =)
        self.shortcut_zoom_in_plus = QShortcut(QKeySequence("Ctrl++"), self)
        self.shortcut_zoom_in_plus.activated.connect(self.view.zoom_in)
        
        self.shortcut_zoom_in_equal = QShortcut(QKeySequence("Ctrl+="), self)
        self.shortcut_zoom_in_equal.activated.connect(self.view.zoom_in)

        # Atajo para Zoom Out (Ctrl + -)
        self.shortcut_zoom_out = QShortcut(QKeySequence("Ctrl+-"), self)
        self.shortcut_zoom_out.activated.connect(self.view.zoom_out)

        # Atajo para Resetear Zoom (Ctrl + 0)
        self.shortcut_zoom_reset = QShortcut(QKeySequence("Ctrl+0"), self)
        self.shortcut_zoom_reset.activated.connect(self.view.zoom_reset)

    def restore_splitter_state(self):
        state = self.settings.value("splitter_state")
        if state is not None:
            if isinstance(state, QByteArray):
                self.splitter.restoreState(state)
            elif isinstance(state, bytes):
                self.splitter.restoreState(QByteArray(state))
        else:
            # Por defecto, dar el 35% del ancho total al JSON editor
            self.splitter.setSizes([350, 650])

    def showEvent(self, event):
        super().showEvent(event)
        if self._first_show:
            self._first_show = False
            self.center_domains_container()

    def center_domains_container(self):
        # RenderEngine ya calcula y asigna sceneRect; no recorrer todos los items
        # con itemsBoundingRect al restaurar la ventana por primera vez.
        rect = self.scene.sceneRect()
        if not rect.isNull():
            self.view.centerOn(rect.center())

    def refresh_data(self):
        # Detener diálogo de progreso previo si existía
        if hasattr(self, 'progress_dialog') and self.progress_dialog:
            try:
                self.progress_dialog.cancel_loading()
                if self.progress_dialog.thread.isRunning():
                    self.progress_dialog.thread.wait()
                self.progress_dialog.close()
            except Exception:
                pass

        # 1. Limpiar caché global de pixmaps para forzar la recarga de imágenes modificadas/nuevas
        IMAGE_CACHE.clear()
        PIXMAP_CACHE.clear()

        # 2. Limpiar el caché de personajes en memoria para obligar a reconstruirlo desde cero desde disco
        self.character_manager._cache.clear()

        # 3. Instanciar y mostrar de nuevo el ProgressDialog
        self.progress_dialog = ProgressDialog(self.character_manager, self)
        self.progress_dialog.finished.connect(self.trigger_render)
        self.progress_dialog.start_loading()

    def _finish_close_after_character_backups(self):
        """Resume shutdown only after all automatic character backup workers finish."""
        workers = getattr(self, "_character_backup_workers", set())
        if any(worker.isRunning() for worker in workers):
            return
        self._close_waiting_for_character_backups = False
        self.close()

    def _finish_close_after_structure_status(self):
        """Resume shutdown after the background Structure status check finishes."""
        try:
            self.structure_status_monitor.idle.disconnect(
                self._finish_close_after_structure_status
            )
        except (TypeError, RuntimeError):
            pass
        self._close_waiting_for_structure_status = False
        self.close()

    def closeEvent(self, event):
        if not self._allow_application_exit:
            dialog = QMessageBox(self)
            dialog.setIcon(QMessageBox.Icon.Question)
            dialog.setWindowTitle("Salir")
            dialog.setText("¿Desea salir de este programa?")

            close_button = dialog.addButton(
                "Cerrar la aplicacion",
                QMessageBox.ButtonRole.AcceptRole
            )
            minimize_button = dialog.addButton(
                "Minimizar en la bandeja",
                QMessageBox.ButtonRole.ActionRole
            )
            cancel_button = dialog.addButton(
                "Cancelar",
                QMessageBox.ButtonRole.RejectRole
            )
            dialog.setDefaultButton(cancel_button)
            dialog.exec()

            clicked_button = dialog.clickedButton()
            if clicked_button is minimize_button:
                if (
                    self.tray_controller is None
                    or not self.tray_controller.is_available()
                ):
                    QMessageBox.warning(
                        self,
                        "Bandeja del sistema no disponible",
                        "No se puede minimizar en la bandeja porque el sistema "
                        "no tiene un área de notificación disponible."
                    )
                    event.ignore()
                    return

                self.settings.setValue("splitter_state", self.splitter.saveState())
                self.hide()
                event.ignore()
                return

            if clicked_button is not close_button:
                event.ignore()
                return

            self._allow_application_exit = True

        self._closing_application = True
        character_server = getattr(self, "character_refresh_server", None)
        if character_server is not None:
            character_server.stop()
        self.settings.setValue("splitter_state", self.splitter.saveState())

        if hasattr(self, "structure_status_monitor"):
            self.structure_status_monitor.stop()
            worker = self.structure_status_monitor._worker
            if worker is not None and worker.isRunning():
                if not getattr(self, "_close_waiting_for_structure_status", False):
                    self._close_waiting_for_structure_status = True
                    self.setEnabled(False)
                    self.structure_status_monitor.idle.connect(
                        self._finish_close_after_structure_status
                    )
                event.ignore()
                return

        active_backup_workers = [
            worker
            for worker in getattr(self, "_character_backup_workers", set())
            if worker.isRunning()
        ]
        if active_backup_workers:
            if not getattr(self, "_close_waiting_for_character_backups", False):
                self._close_waiting_for_character_backups = True
                self.setEnabled(False)
                for worker in active_backup_workers:
                    worker.finished.connect(
                        self._finish_close_after_character_backups
                    )
            event.ignore()
            return

        if hasattr(self, "progress_dialog") and self.progress_dialog:
            try:
                self.progress_dialog.cancel_loading()
                if self.progress_dialog.thread.isRunning():
                    self.progress_dialog.thread.wait()
                self.progress_dialog.close()
            except Exception:
                pass

        if self.tray_controller is not None:
            self.tray_controller.hide()

        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()
