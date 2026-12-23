import json
from pathlib import Path

import pytest

from engines.crayonshell_integration import (
    CRAYONSHELL_ROOT_PATH_KEY,
    publish_infrastructure_to_crayonshell,
    publish_verbose_resolutions_to_crayonshell,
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



def test_publish_verbose_resolutions_copies_both_json_maps(tmp_path):
    structure = tmp_path / "Structure" / "__structure__"
    structure.mkdir(parents=True)
    architecture = structure / "verbose_architecture.json"
    business = structure / "verbose_business.json"
    architecture_payload = {"in.r": "interdomain.registry"}
    business_payload = {"hp.t": "hyperdomain.theme"}
    architecture.write_text(
        json.dumps(architecture_payload, ensure_ascii=False),
        encoding="utf-8",
    )
    business.write_text(
        json.dumps(business_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    crayonshell_root = tmp_path / "foobar-profile" / "CrayonShell"
    crayonshell_root.mkdir(parents=True)

    destinations = publish_verbose_resolutions_to_crayonshell(
        architecture,
        business,
        crayonshell_root,
    )

    assert destinations == (
        crayonshell_root / "data" / "verbose_architecture.json",
        crayonshell_root / "data" / "verbose_business.json",
    )
    assert json.loads(destinations[0].read_text(encoding="utf-8")) == architecture_payload
    assert json.loads(destinations[1].read_text(encoding="utf-8")) == business_payload
    assert destinations[0].read_bytes() == architecture.read_bytes()
    assert destinations[1].read_bytes() == business.read_bytes()


def test_invalid_verbose_resolution_map_does_not_replace_existing_exports(tmp_path):
    structure = tmp_path / "Structure" / "__structure__"
    structure.mkdir(parents=True)
    architecture = structure / "verbose_architecture.json"
    business = structure / "verbose_business.json"
    architecture.write_text('{"in.r": "interdomain.registry"}', encoding="utf-8")
    business.write_text("{ invalid", encoding="utf-8")

    crayonshell_root = tmp_path / "CrayonShell"
    data_directory = crayonshell_root / "data"
    data_directory.mkdir(parents=True)
    exported_architecture = data_directory / "verbose_architecture.json"
    exported_business = data_directory / "verbose_business.json"
    exported_architecture.write_text('{"old": "architecture"}', encoding="utf-8")
    exported_business.write_text('{"old": "business"}', encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        publish_verbose_resolutions_to_crayonshell(
            architecture,
            business,
            crayonshell_root,
        )

    assert exported_architecture.read_text(encoding="utf-8") == '{"old": "architecture"}'
    assert exported_business.read_text(encoding="utf-8") == '{"old": "business"}'


def test_publish_verbose_resolutions_rejects_missing_crayonshell_root(tmp_path):
    structure = tmp_path / "Structure"
    structure.mkdir()
    architecture = structure / "verbose_architecture.json"
    business = structure / "verbose_business.json"
    architecture.write_text("{}", encoding="utf-8")
    business.write_text("{}", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="carpeta de CrayonShell"):
        publish_verbose_resolutions_to_crayonshell(
            architecture,
            business,
            tmp_path / "missing" / "CrayonShell",
        )
