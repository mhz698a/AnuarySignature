from pathlib import Path

import pytest

from character_visor.character_row_item import resolve_character_icon_path


def test_resolves_primary_and_secondary_icon_fields_independently(tmp_path):
    primary = tmp_path / "portrait.png"
    secondary = tmp_path / "portrait-second.png"
    primary.write_bytes(b"primary")
    secondary.write_bytes(b"secondary")
    credential = tmp_path / "__Demo__.json"

    character = {
        "character_json_path": str(credential),
        "icon_path": primary.name,
        "icon_snd_path": secondary.name,
    }

    assert resolve_character_icon_path(character) == str(primary.resolve())
    assert resolve_character_icon_path(
        character, "icon_snd_path"
    ) == str(secondary.resolve())


def test_missing_secondary_icon_does_not_fall_back_to_primary(tmp_path):
    primary = tmp_path / "portrait.png"
    primary.write_bytes(b"primary")
    character = {
        "character_json_path": str(tmp_path / "__Demo__.json"),
        "icon_path": primary.name,
        "icon_snd_path": "",
    }

    assert resolve_character_icon_path(character) == str(primary.resolve())
    assert resolve_character_icon_path(character, "icon_snd_path") == ""


def test_missing_selected_icon_file_returns_its_unavailable_path(tmp_path):
    character = {
        "character_json_path": str(tmp_path / "__Demo__.json"),
        "icon_path": "portrait.png",
        "icon_snd_path": "missing-second.png",
    }

    resolved = resolve_character_icon_path(character, "icon_snd_path")

    assert resolved == str((tmp_path / "missing-second.png").resolve())
    assert not Path(resolved).is_file()


def test_rejects_unknown_character_icon_field():
    with pytest.raises(ValueError, match="Campo de icono"):
        resolve_character_icon_path({}, "background_path")
