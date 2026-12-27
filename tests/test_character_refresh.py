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
    assets = folder / "assets"
    assets.mkdir()
    image = assets / "portrait.png"
    image.write_bytes(b"test-image")
    credential.write_text(
        json.dumps({
            "character_data": {
                "name": "Demo",
                "alterego": "alias",
                "icon_path": "assets/" + image.name,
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
        "icon_path": "assets/" + image.name,
        "folder_name": folder.name,
        "year": 2025,
    })

    assert validated == credential
    assert payload["character_data"]["icon_path"] == "assets/" + image.name
    assert metadata["icon_path"] == str(image.resolve())


def test_character_refresh_server_validates_secondary_icon_field(tmp_path):
    folder, credential, _image = _character_paths(tmp_path)
    secondary_image = folder / "assets" / "secondary.png"
    secondary_image.write_bytes(b"secondary-image")
    payload = json.loads(credential.read_text(encoding="utf-8"))
    payload["character_data"]["icon_snd_path"] = "assets/secondary.png"
    credential.write_text(json.dumps(payload), encoding="utf-8")
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    _validated, _payload, metadata = server._validate_request({
        "cmd": "refresh_character",
        "credential_path": str(credential),
        "icon_field": "icon_snd_path",
        "icon_value": "assets/secondary.png",
        "folder_name": folder.name,
        "year": 2025,
    })

    assert metadata["icon_field"] == "icon_snd_path"
    assert metadata["icon_path"] == str(secondary_image.resolve())


def test_character_refresh_server_rejects_secondary_icon_outside_character_folder(tmp_path):
    folder, credential, _image = _character_paths(tmp_path)
    outside = tmp_path / "outside-second.png"
    outside.write_bytes(b"outside")
    payload = json.loads(credential.read_text(encoding="utf-8"))
    payload["character_data"]["icon_snd_path"] = "../outside-second.png"
    credential.write_text(json.dumps(payload), encoding="utf-8")
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    try:
        server._validate_request({
            "cmd": "refresh_character",
            "credential_path": str(credential),
            "icon_field": "icon_snd_path",
            "icon_value": "../outside-second.png",
            "folder_name": folder.name,
            "year": 2025,
        })
    except ValueError as error:
        assert "ruta" in str(error).lower() or "carpeta" in str(error).lower()
    else:
        raise AssertionError("A secondary icon outside the character folder must be rejected")


def test_character_refresh_server_rejects_unknown_icon_field(tmp_path):
    folder, credential, _image = _character_paths(tmp_path)
    server = CharacterRefreshServer(FakeWindow(tmp_path))

    try:
        server._validate_request({
            "cmd": "refresh_character",
            "credential_path": str(credential),
            "icon_field": "background_path",
            "icon_value": "",
            "folder_name": folder.name,
            "year": 2025,
        })
    except ValueError as error:
        assert "campo de icono" in str(error).lower()
    else:
        raise AssertionError("An unsupported credential field must be rejected")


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

    worker = ImageThumbnailWorker(tmp_path, generation=3, wait_for_ui=False)
    entries = []
    thumbnails = []
    worker.entries_ready.connect(
        lambda generation, values: entries.extend(
            (generation, Path(path), is_directory)
            for path, is_directory in values
        )
    )
    worker.thumbnails_ready.connect(
        lambda generation, batch: thumbnails.extend(
            (generation, Path(path), image)
            for path, image in batch
        )
    )
    worker.run()

    paths = {item[1].resolve() for item in entries}
    assert image_path.resolve() in paths
    assert nested.resolve() in paths
    assert nested_image.resolve() not in paths
    image_entries = [item for item in entries if not item[2]]
    assert image_entries == [(3, image_path, False)]
    assert thumbnails and thumbnails[0][1].resolve() == image_path.resolve()
    assert not thumbnails[0][2].isNull()


from character_visor.character_manager import CharacterManager


def test_refresh_character_from_credential_updates_only_matching_cached_entry(tmp_path):
    year = 2025
    prefix = f"{max(0, year - 2003):02d}"
    folder = (
        tmp_path / str(year) / f"{prefix}. album"
        / f"{prefix}. 01;alias;Demo;2000-01-01;24"
    )
    folder.mkdir(parents=True)
    credential = folder / "__Demo__.json"
    payload = {
        "character_data": {
            "name": "Demo",
            "alterego": "alias",
            "icon_path": "portrait.png",
            "background_path": "",
        }
    }
    credential.write_text(json.dumps(payload), encoding="utf-8")
    cache_path = tmp_path / "cache.json"
    manager = CharacterManager(
        base_path=tmp_path,
        cache_path=cache_path,
        infrastructure_path=tmp_path / "infrastructure.json",
    )
    untouched = {
        "name": "Other",
        "alterego": "other",
        "character_json_path": str(tmp_path / "other.json"),
        "icon_path": "other.png",
    }
    manager._cache[str(year)] = [
        {
            "name": "Demo",
            "alterego": "alias",
            "character_json_path": str(credential),
            "position": 1,
            "icon_path": "old.png",
            "color_group": "Retain this metadata",
        },
        untouched,
    ]

    refreshed = manager.refresh_character_from_credential(
        credential,
        payload,
    )

    cached = manager._cache[str(year)]
    cached_by_name = {item["name"]: item for item in cached}
    assert cached_by_name["Demo"]["icon_path"] == "portrait.png"
    assert cached_by_name["Demo"]["icon_snd_path"] == ""
    assert cached_by_name["Demo"]["character_json_path"] == str(credential.resolve())
    assert cached_by_name["Demo"]["color_group"] == "Retain this metadata"
    assert cached_by_name["Other"] == untouched
    assert refreshed["position"] == 1

    persisted = json.loads(cache_path.read_text(encoding="utf-8"))[str(year)]
    persisted_by_name = {item["name"]: item for item in persisted}
    assert persisted_by_name["Demo"]["icon_path"] == "portrait.png"
    assert persisted_by_name["Demo"]["icon_snd_path"] == ""
