import json

from tierlist.character_import import CharacterResourceScanTask


def _create_character(base_path, index, *, icon_snd_path=""):
    year = 2027
    prefix = "24"
    character_name = f"Character{index}"
    alterego = f"Alterego{index}"
    folder = (
        base_path
        / str(year)
        / f"{prefix}. album"
        / f"{prefix}. {index};{alterego};{character_name};2000-01-01;27"
    )
    folder.mkdir(parents=True)
    (folder / "primary.png").write_bytes(b"primary")
    if icon_snd_path:
        (folder / icon_snd_path).write_bytes(b"secondary")

    credential = {
        "character_data": {
            "name": character_name,
            "alterego": alterego,
            "icon_path": "primary.png",
            "icon_snd_path": icon_snd_path,
        }
    }
    (folder / f"__{character_name}__.json").write_text(
        json.dumps(credential),
        encoding="utf-8",
    )
    return folder


def test_character_scan_reads_all_folders_not_six_item_viewer_cache(tmp_path):
    for index in range(8):
        _create_character(tmp_path, index)

    task = CharacterResourceScanTask(str(tmp_path), "icon_path")
    results = task._scan()

    assert len(results) == 8
    assert [item["position"] for item in results] == list(range(8))
    assert all(item["icon_field"] == "icon_path" for item in results)
    assert all(item["image_path"].endswith("primary.png") for item in results)


def test_character_scan_never_falls_back_from_second_to_primary_icon(tmp_path):
    _create_character(tmp_path, 1, icon_snd_path="secondary.png")

    task = CharacterResourceScanTask(str(tmp_path), "icon_snd_path")
    results = task._scan()

    assert len(results) == 1
    assert results[0]["image_path"].endswith("secondary.png")

    task_without_second = CharacterResourceScanTask(str(tmp_path), "icon_path")
    primary_result = task_without_second._scan()[0]
    assert primary_result["image_path"].endswith("primary.png")


def test_character_scan_preserves_missing_second_icon_as_empty(tmp_path):
    folder = _create_character(tmp_path, 2, icon_snd_path="")

    task = CharacterResourceScanTask(str(tmp_path), "icon_snd_path")
    results = task._scan()

    assert len(results) == 1
    assert results[0]["image_path"] == ""
    assert folder.name in results[0]["folder_name"]


def test_character_scan_copies_the_selected_icon_to_project_assets(tmp_path):
    source_root = tmp_path / "drive"
    assets_directory = tmp_path / "tierlist-assets"
    folder = _create_character(source_root, 3)

    task = CharacterResourceScanTask(
        str(source_root),
        "icon_path",
        str(assets_directory),
    )
    result = task._scan()[0]
    copied_icon = __import__("pathlib").Path(result["image_path"])

    assert copied_icon.parent == assets_directory.resolve()
    assert copied_icon != folder / "primary.png"
    assert copied_icon.read_bytes() == b"primary"
