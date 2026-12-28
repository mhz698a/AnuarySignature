import json

import pytest

from tierlist.models import TierItem, TierListProject
from tierlist.project_store import TierListProjectStore


def test_new_project_has_editable_default_rows():
    project = TierListProject.create_default()

    assert [row.title for row in project.rows] == ["S", "A", "B", "C", "D", "F"]
    assert project.items == {}
    assert project.bank_item_ids == []


def test_item_moves_between_bank_and_rows_without_duplication():
    project = TierListProject.create_default()
    item = project.add_item(TierItem(kind="text", text="Example"))
    target = project.rows[1]

    project.move_item(item.id, target_row_id=target.id, index=0)

    assert project.bank_item_ids == []
    assert target.item_ids == [item.id]
    project.validate()

    project.move_item(item.id, target_row_id=None)

    assert target.item_ids == []
    assert project.bank_item_ids == [item.id]
    project.validate()


def test_clearing_or_removing_row_returns_items_to_bank():
    project = TierListProject.create_default()
    row = project.rows[0]
    first = project.add_item(TierItem(text="one"), to_bank=False, row_id=row.id)
    second = project.add_item(TierItem(text="two"), to_bank=False, row_id=row.id)

    returned = project.clear_row(row.id)
    assert returned == [first.id, second.id]
    assert row.item_ids == []
    assert project.bank_item_ids == [first.id, second.id]

    project.move_item(first.id, target_row_id=row.id)
    project.remove_row(row.id)
    assert first.id in project.bank_item_ids
    assert second.id in project.bank_item_ids
    project.validate()


def test_project_round_trip_preserves_rows_and_item_metadata(tmp_path):
    project = TierListProject.create_default()
    row = project.rows[2]
    row.image_path = "assets/tier-header.png"
    item = TierItem(
        kind="character",
        text="Character",
        image_path="assets/character.png",
        source="infrastructure",
        source_id="character-123",
        metadata={"year": 2027, "alterego": "Example"},
    )
    project.add_item(item, to_bank=False, row_id=row.id)

    path = TierListProjectStore.save(project, tmp_path / "project.json")
    loaded = TierListProjectStore.load(path)

    assert loaded.to_dict() == project.to_dict()


def test_invalid_duplicate_item_location_is_rejected():
    project = TierListProject.create_default()
    item = project.add_item(TierItem(text="duplicate"))
    project.rows[0].item_ids.append(item.id)

    with pytest.raises(ValueError, match="más de una ubicación"):
        project.validate()


def test_invalid_project_json_is_not_accepted(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")

    with pytest.raises(ValueError, match="no compatible"):
        TierListProjectStore.load(path)



def test_tier_header_image_is_persisted(tmp_path):
    project = TierListProject.create_default()
    project.rows[0].image_path = "assets/s-header.png"

    path = TierListProjectStore.save(project, tmp_path / "tierlist.json")
    loaded = TierListProjectStore.load(path)

    assert loaded.rows[0].image_path == "assets/s-header.png"


def test_invalid_tier_color_is_rejected():
    from tierlist.models import TierRow

    with pytest.raises(ValueError, match="formato hexadecimal"):
        TierRow(title="Invalid", color="red")


def test_add_item_without_a_location_does_not_mutate_project():
    project = TierListProject.create_default()
    item = TierItem(text="not placed")

    with pytest.raises(ValueError, match="nivel de destino"):
        project.add_item(item, to_bank=False)

    assert item.id not in project.items
    project.validate()



def test_clear_items_removes_bank_and_tier_items_but_preserves_rows():
    project = TierListProject.create_default()
    project.add_item(TierItem(kind="text", text="bank"))
    project.add_item(
        TierItem(kind="year", text="2027"),
        to_bank=False,
        row_id=project.rows[0].id,
    )
    rows_before = [(row.id, row.title, row.color) for row in project.rows]

    removed = project.clear_items()

    assert removed == 2
    assert project.items == {}
    assert project.bank_item_ids == []
    assert all(not row.item_ids for row in project.rows)
    assert [(row.id, row.title, row.color) for row in project.rows] == rows_before
    project.validate()
