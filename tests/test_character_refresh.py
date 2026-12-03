import json
from pathlib import Path

from PyQt6.QtCore import QObject

from engines.character_refresh_server import CharacterRefreshServer
from character_visor.image_picker_dialog import ImageThumbnailWorker


class FakeWindow(QObject):
    def __init__(self, dependent_path: Path):
        super().__init__()
        self.dependent_path = dependent_path


def _character_paths(root: Path):
    year = 2025
    prefix = f"{max(0, year - 2003):02d}"
    folder = (
        root / str(year) / f"{prefix}. album"
        / f"{prefix}. 01;alias;Demo;2000-01-01;24"
    )
    folder.mkdir(parents=True)
    credential = folder / "__Demo__.json"
    image = folder / "portrait.png"
    image.write_bytes(b"test-image")
    credential.write_text(
        json.dumps({
            "character_data": {
                "name": "Demo",
                "alterego": "alias",
                "icon_path": image.name,
            }
        }),
        encoding="utf-8",
    )
    return folder, credential, image


def test_character_refresh_server_accepts_current_relative_icon(tmp_path):
    folder, credential, image = _character_paths(tmp_path)
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    validated, payload, metadata = server._validate_request({
        "cmd": "refresh_character",
        "credential_path": str(credential),
        "icon_path": image.name,
        "folder_name": folder.name,
        "year": 2025,
    })

    assert validated == credential
    assert payload["character_data"]["icon_path"] == image.name
    assert metadata["icon_path"] == str(image.resolve())


def test_character_refresh_server_rejects_relative_icon_outside_character_folder(tmp_path):
    folder, credential, _image = _character_paths(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    payload = json.loads(credential.read_text(encoding="utf-8"))
    payload["character_data"]["icon_path"] = "../outside.png"
    credential.write_text(json.dumps(payload), encoding="utf-8")
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    try:
        server._validate_request({
            "cmd": "refresh_character",
            "credential_path": str(credential),
            "icon_path": "../outside.png",
            "folder_name": folder.name,
            "year": 2025,
        })
    except ValueError as error:
        assert "ruta" in str(error).lower() or "carpeta" in str(error).lower()
    else:
        raise AssertionError("An icon outside the character folder must be rejected")


def test_character_refresh_server_accepts_restored_absolute_icon_path(tmp_path):
    folder, credential, _image = _character_paths(tmp_path)
    external = tmp_path / "previous-image.jpg"
    external.write_bytes(b"previous")
    payload = json.loads(credential.read_text(encoding="utf-8"))
    payload["character_data"]["icon_path"] = str(external)
    credential.write_text(json.dumps(payload), encoding="utf-8")
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    _validated, _payload, metadata = server._validate_request({
        "cmd": "refresh_character",
        "credential_path": str(credential),
        "icon_path": str(external),
        "folder_name": folder.name,
        "year": 2025,
    })

    assert metadata["icon_path"] == str(external.resolve())


def test_thumbnail_worker_lists_only_the_current_directory(tmp_path):
    from PyQt6.QtGui import QImage, QColor

    image_path = tmp_path / "portrait.png"
    image = QImage(24, 24, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    assert image.save(str(image_path))

    nested = tmp_path / "nested"
    nested.mkdir()
    nested_image = nested / "ignored.png"
    assert image.save(str(nested_image))

    worker = ImageThumbnailWorker(tmp_path, generation=3)
    entries = []
    worker.item_found.connect(lambda *values: entries.append(values))
    worker.run()

    paths = {Path(item[1]).resolve() for item in entries}
    assert image_path.resolve() in paths
    assert nested.resolve() in paths
    assert nested_image.resolve() not in paths
    thumbnails = [item for item in entries if not item[2]]
    assert thumbnails and not thumbnails[0][3].isNull()
