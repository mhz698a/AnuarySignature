"""Human-reviewed queue for commands delivered through the private Structure repo."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QInputDialog,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from domain_visor.theme import Theme
from engines.structure_orders import StructureOrderError, StructureOrderService


class StructureOrderApplyWorker(QThread):
    """Apply a full-year order away from the Qt interface thread."""

    order_succeeded = pyqtSignal(object)
    order_failed = pyqtSignal(str)
    progress = pyqtSignal(str, int, int, str)

    def __init__(self, service, order: dict, parent=None):
        super().__init__(parent)
        self.service = service
        self.order = order

    def run(self):
        try:
            result = self.service.apply_order(
                self.order,
                progress_callback=self.progress.emit,
            )
        except Exception as error:
            self.order_failed.emit(f"{type(error).__name__}: {error}")
        else:
            self.order_succeeded.emit(result)


class StructureOrdersDialog(QDialog):
    """Display pending GitHub orders and apply only the one the user approves."""

    def __init__(
        self,
        dependent_path: str | Path,
        character_manager,
        parent=None,
    ):
        super().__init__(parent)
        self.dependent_path = Path(dependent_path)
        self.character_manager = character_manager
        self.orders_applied = False
        self._apply_worker: StructureOrderApplyWorker | None = None
        self.service = StructureOrderService(
            dependent_path=self.dependent_path,
            character_manager=character_manager,
        )
        self.entries = []

        self.setWindowTitle("Órdenes de GitHub · Structure")
        self.setModal(True)
        self.resize(900, 590)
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
            QLabel {{ color: {Theme.TEXT_WHITE}; }}
            QListWidget, QTextEdit {{
                background-color: #1e1e1e;
                border: 1px solid #444444;
                border-radius: 4px;
                color: {Theme.TEXT_WHITE};
                padding: 5px;
            }}
            QPushButton {{
                background-color: #2d2d2d;
                border: 1px solid #555555;
                border-radius: 4px;
                padding: 7px 12px;
                color: {Theme.TEXT_WHITE};
            }}
            QPushButton:hover {{
                background-color: #3e3e42;
                border-color: #85c1e9;
            }}
            QPushButton:disabled {{
                color: #777777;
                border-color: #383838;
            }}
            QProgressBar {{
                background-color: #1e1e1e;
                border: 1px solid #444444;
                border-radius: 4px;
                height: 16px;
                color: {Theme.TEXT_WHITE};
                text-align: center;
            }}
            QProgressBar::chunk {{
                background-color: #3979b7;
                border-radius: 3px;
            }}
        """)

        self._build_ui()
        self._reload_orders()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title = QLabel("Órdenes recibidas desde el repositorio privado Structure")
        title.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(title)

        explanation = QLabel(
            "Las órdenes no se ejecutan automáticamente. Selecciona una, revisa "
            "su destino y los campos afectados y pulsa Aplicar solo después de "
            "aprobarla. Debes descargar primero los cambios de GitHub desde la "
            "ventana de sincronización para recibir órdenes nuevas."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        body = QHBoxLayout()
        self.order_list = QListWidget()
        self.order_list.setMinimumWidth(300)
        self.order_list.currentRowChanged.connect(self._show_selected_order)
        body.addWidget(self.order_list, 1)

        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Selecciona una orden para ver su contenido.")
        body.addWidget(self.preview, 2)
        layout.addLayout(body, 1)

        safety = QLabel(
            "Protección activa: no existen órdenes de eliminar, borrar, mover o "
            "renombrar. Los JSON existentes se respaldan localmente antes de "
            "actualizarse. Crear directorios no reemplaza contenido existente."
        )
        safety.setWordWrap(True)
        safety.setStyleSheet(
            "color: #bdbdbd; background-color: #252525; "
            "border: 1px solid #444444; border-radius: 4px; padding: 8px;"
        )
        layout.addWidget(safety)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_detail_label = QLabel("")
        self.progress_detail_label.setWordWrap(True)
        self.progress_detail_label.setStyleSheet("color: #bdbdbd;")
        self.progress_detail_label.setVisible(False)
        layout.addWidget(self.progress_detail_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        footer = QHBoxLayout()
        self.refresh_button = QPushButton("Actualizar lista")
        self.refresh_button.clicked.connect(self._reload_orders)
        footer.addWidget(self.refresh_button)

        footer.addStretch()
        self.apply_button = QPushButton("Aplicar orden aprobada")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self._apply_selected_order)
        footer.addWidget(self.apply_button)

        self.close_button = QPushButton("Cerrar")
        self.close_button.clicked.connect(self.accept)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)

    def _reload_orders(self):
        self.entries = self.service.load_pending_orders()
        self.order_list.blockSignals(True)
        self.order_list.clear()

        for entry in self.entries:
            if entry["error"]:
                label = f"INVÁLIDA · {entry['path'].name}"
            else:
                order = entry["validated"]
                label = f"{order['title']}  [{order['id']}]"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry["path"].name)
            if entry["error"]:
                item.setForeground(QColor("#f48771"))
            self.order_list.addItem(item)

        self.order_list.blockSignals(False)
        if self.entries:
            self.order_list.setCurrentRow(0)
        else:
            self.preview.setPlainText(
                "No hay órdenes pendientes en el checkout local de Structure.\n\n"
                "Comprueba el indicador de statusbar. Si muestra PULL, abre "
                "Sincronizar Structure con GitHub y descarga los cambios remotos. "
                "Después vuelve a abrir esta ventana."
            )
            self.apply_button.setEnabled(False)

        self.status_label.setText(
            f"Órdenes pendientes encontradas: {len(self.entries)}"
        )

    def _show_selected_order(self, row: int):
        if row < 0 or row >= len(self.entries):
            self.apply_button.setEnabled(False)
            return

        entry = self.entries[row]
        if entry["error"]:
            self.preview.setPlainText(
                f"Archivo: {entry['path']}\n\n"
                "La orden no se puede aplicar porque no superó la validación:\n"
                f"{entry['error']}"
            )
            self.apply_button.setEnabled(False)
            return

        validated = entry["validated"]
        order = entry["order"]
        self.preview.setPlainText(
            f"Título: {validated['title']}\n"
            f"ID: {validated['id']}\n"
            f"Descripción: {validated['description']}\n"
            f"Creada: {order.get('created_at', '')}\n\n"
            f"{self.service.describe_order(validated)}\n\n"
            "La operación requiere tu aprobación explícita."
        )
        self.apply_button.setEnabled(True)

    def _start_annual_order_worker(self, order: dict):
        """Apply year creation and its directory inventory without blocking the GUI."""
        if self._apply_worker is not None:
            return

        self.apply_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.status_label.setText(
            "Iniciando la creación anual en segundo plano. "
            "La ventana seguirá respondiendo."
        )
        self.progress_detail_label.setText("Preparando la operación…")
        self.progress_detail_label.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(True)

        worker = StructureOrderApplyWorker(self.service, order, self)
        worker.order_succeeded.connect(self._on_annual_order_succeeded)
        worker.order_failed.connect(self._on_annual_order_failed)
        worker.progress.connect(self._on_annual_order_progress)
        worker.finished.connect(self._on_annual_order_worker_finished)
        self._apply_worker = worker
        worker.start()

    def _on_annual_order_progress(
        self,
        stage: str,
        current: int,
        total: int,
        message: str,
    ):
        """Show the active stage and real scan progress without blocking the UI."""
        stages = {
            "prepare": "Etapa 1/6 · Validando la orden y el destino",
            "folders": "Etapa 2/6 · Creando las carpetas del año",
            "identity": "Etapa 3/6 · Generando la identidad anual",
            "publish": "Etapa 4/6 · Publicando la estructura",
            "report": "Etapa 5/6 · Actualizando el inventario de directorios",
            "save": "Etapa 6/6 · Guardando el resultado de la orden",
            "complete": "Operación completada",
        }
        self.status_label.setText(stages.get(stage, "Procesando la orden…"))
        self.progress_detail_label.setText(message)

        if total > 0:
            safe_total = max(1, total)
            self.progress_bar.setRange(0, safe_total)
            self.progress_bar.setValue(max(0, min(current, safe_total)))
            self.progress_bar.setFormat(f"%p%  ({current:,} / {safe_total:,})")
        else:
            # The report service is enumerating the initial year/folder plan.
            # It switches to numeric progress as soon as the real total is known.
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat("Preparando…")

    def _on_annual_order_succeeded(self, result: dict):
        self.orders_applied = True
        details = result.get("details", {})
        report_warning = details.get("directory_report_warning", "")
        if details.get("directory_report_updated"):
            status = (
                f"Orden {result['order_id']} aplicada. La estructura anual y el "
                "reporte de directorios se actualizaron correctamente."
            )
            message = (
                "La estructura anual se creó correctamente.\n\n"
                f"Carpeta: {details.get('year_directory', '')}\n"
                f"Temporada: {details.get('season_master_directory', '')}\n"
                "El reporte de directorios también se actualizó."
            )
        else:
            status = (
                f"Orden {result['order_id']} aplicada. El año se creó, pero el "
                "reporte de directorios necesita actualizarse manualmente."
            )
            message = (
                "La estructura anual se creó correctamente, pero no se pudo "
                "actualizar el reporte de directorios.\n\n"
                f"Carpeta: {details.get('year_directory', '')}\n"
                "Puedes generar el reporte desde Herramientas.\n\n"
                f"Detalle: {report_warning or 'Error no especificado'}"
            )

        QMessageBox.information(self, "Orden aplicada", message)
        self._reload_orders()
        self.status_label.setText(status)

    def _on_annual_order_failed(self, message: str):
        failure_status = (
            "No se pudo completar la orden anual. Comprueba el directorio de destino "
            "antes de intentar aplicarla de nuevo."
        )
        QMessageBox.critical(
            self,
            "Error al crear el año",
            "La operación terminó con un error. La interfaz permaneció activa.\n\n"
            "Antes de reintentar, comprueba si 2027 ya existe y revisa el registro "
            "de órdenes aplicadas. No se debe repetir una orden si el directorio "
            "ya se publicó.\n\n"
            f"Detalle: {message}",
        )
        self._reload_orders()
        self.status_label.setText(failure_status)

    def _on_annual_order_worker_finished(self):
        worker = self._apply_worker
        self._apply_worker = None
        self.progress_bar.setVisible(False)
        self.progress_detail_label.setVisible(False)
        self.refresh_button.setEnabled(True)
        self.close_button.setEnabled(True)
        self.apply_button.setEnabled(
            0 <= self.order_list.currentRow() < len(self.entries)
            and not self.entries[self.order_list.currentRow()]["error"]
        )
        if worker is not None:
            worker.deleteLater()

    def closeEvent(self, event):
        worker = self._apply_worker
        if worker is not None and worker.isRunning():
            event.ignore()
            self.status_label.setText(
                "La creación anual continúa en segundo plano. "
                "El diálogo se cerrará cuando termine la operación."
            )
            return
        super().closeEvent(event)

    def _apply_selected_order(self):
        row = self.order_list.currentRow()
        if row < 0 or row >= len(self.entries):
            return
        entry = self.entries[row]
        if entry["error"] or not entry["validated"]:
            return

        validated = entry["validated"]
        order_to_apply = entry["order"]
        validated_for_apply = validated

        if (
            validated["operation_type"] == "create_year_structure"
            and validated.get("season_name_required")
        ):
            season_dialog = QInputDialog(self)
            season_dialog.setWindowTitle(f"Nombre de la temporada {validated['year']}")
            season_dialog.setLabelText(
                f"Nombre que llevará la carpeta master del año {validated['year']}:"
            )
            season_dialog.setTextValue("")
            season_dialog.setOkButtonText("Continuar")
            season_dialog.setCancelButtonText("Cancelar")
            season_dialog.setStyleSheet(f"""
                QInputDialog, QWidget {{
                    background-color: {Theme.APP_BACKGROUND};
                    color: {Theme.TEXT_WHITE};
                    font-family: Arial;
                    font-size: 11px;
                }}
                QLabel {{ color: {Theme.TEXT_WHITE}; }}
                QLineEdit {{
                    background-color: #1e1e1e;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 6px;
                    color: {Theme.TEXT_WHITE};
                }}
                QPushButton {{
                    background-color: #2d2d2d;
                    border: 1px solid #555555;
                    border-radius: 4px;
                    padding: 6px 12px;
                    color: {Theme.TEXT_WHITE};
                }}
            """)
            if season_dialog.exec() != QDialog.DialogCode.Accepted:
                return
            season_name = season_dialog.textValue().strip()
            if not season_name:
                QMessageBox.warning(
                    self,
                    "Nombre de temporada obligatorio",
                    "No se creó el año. Debes indicar el nombre de la temporada.",
                )
                return
            order_to_apply = {
                **entry["order"],
                "operation": {
                    **entry["order"]["operation"],
                    "season_name": season_name,
                },
            }
            validated_for_apply = self.service.validate_order(order_to_apply)

        confirmation = QMessageBox(self)
        confirmation.setIcon(QMessageBox.Icon.Warning)
        confirmation.setWindowTitle("Confirmar aplicación de orden")
        confirmation.setText(
            f"¿Aplicar la siguiente orden?\n\n"
            f"{validated_for_apply['title']}\n"
            f"{self.service.describe_order(validated_for_apply)}"
        )
        confirmation.setInformativeText(
            "Los archivos JSON existentes se respaldarán antes de modificarlos. "
            "No se ejecutarán acciones de eliminación."
        )
        apply_button = confirmation.addButton(
            "Aplicar orden",
            QMessageBox.ButtonRole.AcceptRole,
        )
        confirmation.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        confirmation.setDefaultButton(apply_button)
        confirmation.exec()
        if confirmation.clickedButton() is not apply_button:
            return

        if validated_for_apply["operation_type"] == "create_year_structure":
            self._start_annual_order_worker(order_to_apply)
            return

        self.apply_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        try:
            result = self.service.apply_order(order_to_apply)
        except (StructureOrderError, OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "No se pudo aplicar la orden",
                str(error),
            )
            self.status_label.setText("La orden no se aplicó.")
        except Exception as error:
            QMessageBox.critical(
                self,
                "Error al aplicar la orden",
                f"Se produjo un error inesperado:\n{error}",
            )
            self.status_label.setText("La orden pudo quedar parcialmente aplicada. Revisa el destino y el respaldo local.")
        else:
            self.orders_applied = True
            self.status_label.setText(
                f"Orden {result['order_id']} aplicada. "
                "Se guardó un resultado local en Structure."
            )
            QMessageBox.information(
                self,
                "Orden aplicada",
                "La orden se aplicó correctamente.\n\n"
                "El resultado quedó en el checkout local de Structure; "
                "usa Subir cambios para publicarlo en GitHub.",
            )
            self._reload_orders()
        finally:
            self.apply_button.setEnabled(
                0 <= self.order_list.currentRow() < len(self.entries)
                and not self.entries[self.order_list.currentRow()]["error"]
            )
            self.refresh_button.setEnabled(True)
