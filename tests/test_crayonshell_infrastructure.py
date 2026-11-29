import json
from pathlib import Path

import pytest

from engines.crayonshell_integration import (
    CRAYONSHELL_ROOT_PATH_KEY,
    publish_infrastructure_to_crayonshell,
)


def test_crayonshell_root_setting_key_is_stable():
    assert CRAYONSHELL_ROOT_PATH_KEY == "crayonshell_root_path"


def test_publish_creates_data_folder_and_copies_current_infrastructure(tmp_path):
    source = tmp_path / "Structure" / "__structure__" / "infrastructure.json"
    source.parent.mkdir(parents=True)
    payload = [{"super_id": 1, "superdomain": "sample", "domains": []}]
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    crayonshell_root = tmp_path / "foobar-profile" / "CrayonShell"
    crayonshell_root.mkdir(parents=True)

    destination = publish_infrastructure_to_crayonshell(source, crayonshell_root)

    assert destination == crayonshell_root / "data" / "infrastructure.json"
    assert json.loads(destination.read_text(encoding="utf-8")) == payload
    assert destination.read_bytes() == source.read_bytes()


def test_invalid_infrastructure_does_not_replace_existing_crayonshell_copy(tmp_path):
    source = tmp_path / "infrastructure.json"
    source.write_text("{ invalid", encoding="utf-8")
    crayonshell_root = tmp_path / "CrayonShell"
    data_directory = crayonshell_root / "data"
    data_directory.mkdir(parents=True)
    destination = data_directory / "infrastructure.json"
    destination.write_text("[]", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        publish_infrastructure_to_crayonshell(source, crayonshell_root)

    assert destination.read_text(encoding="utf-8") == "[]"


def test_publish_rejects_a_missing_source_or_crayonshell_root(tmp_path):
    source = tmp_path / "missing.json"
    root = tmp_path / "CrayonShell"

    with pytest.raises(FileNotFoundError, match="infrastructure.json"):
        publish_infrastructure_to_crayonshell(source, root)

    source.write_text("[]", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="carpeta de CrayonShell"):
        publish_infrastructure_to_crayonshell(source, root)
