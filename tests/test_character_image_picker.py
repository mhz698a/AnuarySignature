from pathlib import Path

from character_visor.image_picker import (
    IMAGE_PICKER_LAST_DIRECTORY_KEY,
    get_image_picker_start_directory,
    remember_image_picker_directory,
)


class FakeSettings:
    def __init__(self, value=""):
        self.data = {IMAGE_PICKER_LAST_DIRECTORY_KEY: value} if value else {}

    def value(self, key, default=None):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value


def test_picker_prefers_last_external_directory(tmp_path):
    last = tmp_path / "last-images"
    pictures = tmp_path / "Pictures"
    dependent = tmp_path / "dependent"
    for path in (last, pictures, dependent):
        path.mkdir()
    settings = FakeSettings(str(last))

    result = get_image_picker_start_directory(
        settings, pictures, tmp_path, dependent
    )

    assert result == str(last)


def test_picker_skips_remembered_directory_inside_dependent_drive(tmp_path):
    dependent = tmp_path / "dependent"
    unsafe = dependent / "2018" / "15. album" / "character"
    pictures = tmp_path / "Pictures"
    unsafe.mkdir(parents=True)
    pictures.mkdir()
    settings = FakeSettings(str(unsafe))

    result = get_image_picker_start_directory(
        settings, pictures, tmp_path, dependent
    )

    assert result == str(pictures)


def test_picker_falls_back_to_user_home_when_pictures_is_unavailable(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    settings = FakeSettings(str(tmp_path / "missing"))

    result = get_image_picker_start_directory(
        settings, tmp_path / "missing-pictures", home, tmp_path / "dependent"
    )

    assert result == str(home)


def test_selected_directory_is_not_remembered_when_inside_dependent_drive(tmp_path):
    dependent = tmp_path / "dependent"
    character_dir = dependent / "2018" / "15. album" / "character"
    character_dir.mkdir(parents=True)
    selected = character_dir / "icon.png"
    selected.write_bytes(b"image")
    settings = FakeSettings()

    saved = remember_image_picker_directory(
        settings, selected, dependent_root=dependent
    )

    assert saved is False
    assert IMAGE_PICKER_LAST_DIRECTORY_KEY not in settings.data


def test_selected_external_directory_is_remembered(tmp_path):
    external = tmp_path / "external-images"
    external.mkdir()
    selected = external / "icon.png"
    selected.write_bytes(b"image")
    settings = FakeSettings()

    saved = remember_image_picker_directory(
        settings, selected, dependent_root=tmp_path / "dependent"
    )

    assert saved is True
    assert settings.data[IMAGE_PICKER_LAST_DIRECTORY_KEY] == str(external)
