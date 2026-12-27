"""Local IPC endpoint for CatchEtude character icon updates."""
from __future__ import annotations

import json
import logging
import os
import stat
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSlot
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from domain_visor.character_credential_backup_dialog import (
    SingleCharacterBackupWorker,
)


class CharacterRefreshServer(QObject):
    """Validate one character update, refresh the GUI and back it up in Structure."""

    SERVER_NAME = "AnuarySignatureCharacterServer"
    MAX_REQUEST_BYTES = 64 * 1024
    IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

    def __init__(self, main_window, parent=None):
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._accept_connections)
        self._sockets: set[QLocalSocket] = set()
        self._workers: set[SingleCharacterBackupWorker] = set()
        self._listening = False

    @staticmethod
    def _is_plain_file(path: Path) -> bool:
        try:
            info = path.lstat()
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode):
            return False
        if getattr(info, "st_file_attributes", 0) & 0x400:
            return False
        return stat.S_ISREG(info.st_mode)

    @staticmethod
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

    @staticmethod
    def _within(path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False

    def start(self) -> bool:
        if self._listening:
            return True
        QLocalServer.removeServer(self.SERVER_NAME)
        if not self.server.listen(self.SERVER_NAME):
            logging.error(
                "AnuarySignature character IPC server could not listen: %s",
                self.server.errorString(),
            )
            return False
        self._listening = True
        logging.info(
            "AnuarySignature character IPC server listening on %s",
            self.SERVER_NAME,
        )
        return True

    def stop(self) -> None:
        if self.server.isListening():
            self.server.close()
        self._listening = False

    def _accept_connections(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self._sockets.add(socket)
            socket.setProperty("request_buffer", b"")
            socket.readyRead.connect(
                lambda current=socket: self._read_request(current)
            )
            socket.disconnected.connect(
                lambda current=socket: self._forget_socket(current)
            )

    def _forget_socket(self, socket: QLocalSocket) -> None:
        self._sockets.discard(socket)
        socket.deleteLater()

    def _reply(self, socket: QLocalSocket, payload: dict) -> None:
        try:
            if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                return
            data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            socket.write(data)
            socket.flush()
            socket.disconnectFromServer()
        except RuntimeError:
            # CatchEtude may close while its backup is still running.
            return

    def _read_request(self, socket: QLocalSocket) -> None:
        if socket.property("request_processed"):
            return
        buffer = bytes(socket.property("request_buffer") or b"")
        buffer += socket.readAll().data()
        if len(buffer) > self.MAX_REQUEST_BYTES:
            socket.setProperty("request_processed", True)
            self._reply(socket, {
                "ok": False,
                "error": "request_too_large",
                "retryable": False,
                "message": "La solicitud supera el tamaño permitido.",
            })
            return
        if b"\n" not in buffer:
            socket.setProperty("request_buffer", buffer)
            return

        line = buffer.split(b"\n", 1)[0].strip()
        socket.setProperty("request_processed", True)
        try:
            request = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._reply(socket, {
                "ok": False,
                "error": "invalid_json",
                "retryable": False,
                "message": "La solicitud no contiene JSON UTF-8 válido.",
            })
            return
        self._handle_request(socket, request)

    def _validate_request(self, request: dict) -> tuple[Path, dict, dict]:
        if not isinstance(request, dict) or request.get("cmd") != "refresh_character":
            raise ValueError("Comando no reconocido.")
        raw_credential = str(request.get("credential_path") or "").strip()
        if not raw_credential:
            raise ValueError("Falta credential_path.")

        dependent_root_raw = Path(self.main_window.dependent_path).expanduser()
        if not self._is_plain_directory(dependent_root_raw):
            raise ValueError("La unidad dependiente configurada no está disponible.")
        dependent_root = dependent_root_raw.resolve(strict=True)

        raw_credential_path = Path(raw_credential).expanduser()
        raw_folder = raw_credential_path.parent
        raw_album = raw_folder.parent
        raw_year_dir = raw_album.parent
        if not all(
            self._is_plain_directory(path)
            for path in (raw_year_dir, raw_album, raw_folder)
        ):
            raise ValueError("La ruta del personaje contiene directorios no válidos.")
        if not self._is_plain_file(raw_credential_path):
            raise ValueError("La credencial no es un archivo regular.")
        credential = raw_credential_path.resolve(strict=True)
        if not self._within(credential, dependent_root):
            raise ValueError("La credencial está fuera de la unidad dependiente.")

        folder = credential.parent
        album = folder.parent
        year_dir = album.parent
        if not all(
            self._is_plain_directory(path)
            for path in (year_dir, album, folder)
        ):
            raise ValueError("La ruta del personaje contiene directorios no válidos.")
        if not year_dir.name.isdigit() or len(year_dir.name) != 4:
            raise ValueError("La ruta no contiene un directorio de año válido.")
        year = int(year_dir.name)
        prefix = f"{max(0, year - 2003):02d}"
        if album.name != f"{prefix}. album":
            raise ValueError("La credencial no pertenece al directorio album esperado.")
        if (
            not folder.name.startswith(f"{prefix}. ")
            or folder.name.count(";") != 4
            or not credential.name.startswith("__")
            or credential.suffix.lower() != ".json"
        ):
            raise ValueError("La carpeta o el archivo no cumplen el patrón de personaje.")

        payload = json.loads(credential.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(
            payload.get("character_data"), dict
        ):
            raise ValueError("El JSON no contiene character_data.")

        character_data = dict(payload["character_data"])
        icon_field = str(request.get("icon_field") or "icon_path").strip()
        if icon_field not in {"icon_path", "icon_snd_path"}:
            raise ValueError("El campo de icono solicitado no está permitido.")
        raw_icon = str(character_data.get(icon_field) or "").strip()
        requested_icon = request.get("icon_value", request.get("icon_path"))
        icon_path: Path | None = None
        if raw_icon:
            icon_candidate = Path(raw_icon).expanduser()
            is_relative_icon = not icon_candidate.is_absolute()
            if is_relative_icon:
                icon_candidate = Path(
                    os.path.normpath(str(folder / icon_candidate))
                )
            if not self._is_plain_file(icon_candidate):
                raise ValueError(
                    f"La ruta de {icon_field} no es válida o no corresponde a un archivo regular."
                )
            icon_path = icon_candidate.resolve(strict=True)
            if (
                (is_relative_icon and not self._within(icon_path, folder.resolve()))
                or icon_path.suffix.lower() not in self.IMAGE_EXTENSIONS
            ):
                raise ValueError(f"La ruta o el formato de la imagen de {icon_field} no son válidos.")

        if requested_icon is not None:
            requested_value = str(requested_icon or "").strip()
            if requested_value != raw_icon:
                raise ValueError(f"{icon_field} no coincide con el valor guardado en la credencial.")

        expected_folder = request.get("folder_name")
        if expected_folder is not None and str(expected_folder) != folder.name:
            raise ValueError("El nombre de carpeta recibido no coincide con la credencial.")

        expected_year = request.get("year")
        if expected_year is not None and int(expected_year) != year:
            raise ValueError("El año recibido no coincide con la ruta de la credencial.")

        return credential, payload, {
            "year": year,
            "folder_name": folder.name,
            "icon_field": icon_field,
            "icon_path": str(icon_path) if icon_path else "",
            "name": str(character_data.get("name") or ""),
            "alterego": str(character_data.get("alterego") or ""),
        }

    def _handle_request(self, socket: QLocalSocket, request: dict) -> None:
        try:
            credential, payload, metadata = self._validate_request(request)
            character = self.main_window.character_manager.refresh_character_from_credential(
                credential,
                payload,
            )
            from character_visor.character_row_item import IMAGE_CACHE, PIXMAP_CACHE

            IMAGE_CACHE.clear()
            PIXMAP_CACHE.clear()
            self.main_window.trigger_render()
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            self._reply(socket, {
                "ok": False,
                "error": "invalid_character_update",
                "retryable": False,
                "message": str(error),
            })
            return
        except Exception as error:
            logging.exception("Could not refresh a character from CatchEtude")
            self._reply(socket, {
                "ok": False,
                "error": "refresh_failed",
                "retryable": True,
                "message": str(error),
            })
            return

        worker = SingleCharacterBackupWorker(
            self.main_window.dependent_path,
            character,
            self.main_window,
            update_dependent_report=False,
        )
        self._workers.add(worker)
        window_workers = getattr(
            self.main_window, "_character_backup_workers", None
        )
        if window_workers is None:
            window_workers = set()
            self.main_window._character_backup_workers = window_workers
        window_workers.add(worker)

        monitor = getattr(self.main_window, "structure_status_monitor", None)
        if monitor is not None:
            monitor.pause()

        operation_id = str(request.get("operation_id") or "")

        def completed(result: dict) -> None:
            warnings = [str(item) for item in (result.get("warnings") or [])]
            icon_warnings = [
                warning for warning in warnings
                if any(
                    field_name in warning.casefold()
                    for field_name in ("icon_path", "icon_snd_path")
                )
            ]
            if icon_warnings:
                self._reply(socket, {
                    "ok": False,
                    "error": "character_icon_backup_incomplete",
                    "retryable": True,
                    "refreshed": True,
                    "operation_id": operation_id,
                    "message": "El icono se actualizó, pero no se pudo respaldar.",
                    "warnings": warnings,
                })
                status = (
                    "El icono se actualizó, pero el respaldo de Structure "
                    "del icono quedó pendiente: " + "; ".join(icon_warnings)
                )
            else:
                self._reply(socket, {
                    "ok": True,
                    "operation": "refresh_character",
                    "refreshed": True,
                    "structure_backup": True,
                    "operation_id": operation_id,
                    "warnings": warnings,
                    "character": {
                        "year": metadata["year"],
                        "name": character.get("name", ""),
                        "alterego": character.get("alterego", ""),
                    },
                })
                status = "Icono y credencial respaldados en Structure."
                if warnings:
                    status += (
                        " Otras observaciones del personaje: "
                        + "; ".join(warnings)
                    )
            self.main_window.show_status_message(status, 10000 if warnings else 7000)

        def failed(message: str) -> None:
            self._reply(socket, {
                "ok": False,
                "error": "structure_backup_failed",
                "retryable": True,
                "refreshed": True,
                "operation_id": operation_id,
                "message": message,
            })
            self.main_window.show_status_message(
                "El icono se actualizó, pero falló el respaldo de Structure: "
                + message,
                10000,
            )

        worker.completed.connect(completed)
        worker.failed.connect(failed)

        def finished() -> None:
            self._workers.discard(worker)
            self.main_window._character_backup_workers.discard(worker)
            worker.deleteLater()
            if not self._workers and not getattr(
                self.main_window, "_closing_application", False
            ):
                current_monitor = getattr(
                    self.main_window, "structure_status_monitor", None
                )
                if current_monitor is not None:
                    current_monitor.resume(refresh_immediately=True)

        worker.finished.connect(finished)
        worker.start()
