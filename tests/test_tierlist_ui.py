import json
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt, QSettings
from PyQt6.QtWidgets import QApplication, QToolBar, QMessageBox

from tierlist.models import TierItem
from tierlist.widgets import TierItemCard
from tierlist.window import TierListWindow


@pytest.fixture(scope="session")
def qapp():
    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    return application


def test_infrastructure_card_displays_full_long_label(qapp):
    label = (
        "interdomain registry return normally "
        "with a deliberately long infrastructure domain name"
    )
    card = TierItemCard(TierItem(kind="infrastructure", text=label))

    assert card.text_label.text() == label
    assert card.width() > 80
    assert card.height() > 80

    card.deleteLater()


def test_bank_dock_and_metadata_panel_are_hideable(qapp):
    window = TierListWindow()
    window.show()
    qapp.processEvents()

    assert window.bank_dock.isVisible()
    assert window.dockWidgetArea(window.bank_dock).name == "RightDockWidgetArea"

    window.bank_dock.close()
    qapp.processEvents()
    assert not window.bank_dock.isVisible()

    window.bank_dock.toggleViewAction().trigger()
    qapp.processEvents()
    assert window.bank_dock.isVisible()

    toolbar = window.findChild(QToolBar)
    metadata_action = next(
        action
        for action in toolbar.actions()
        if action.text() == "Título y descripción"
    )
    assert window.metadata_panel.isVisible()
    metadata_action.trigger()
    qapp.processEvents()
    assert not window.metadata_panel.isVisible()

    window.dirty = False
    window.close()


def test_domains_and_superdomains_are_imported_separately(qapp, tmp_path):
    infrastructure = [
        {
            "superdomain": "hyper_domain",
            "domains": [
                {"domain": "interdomain_registry", "range": "2027-2028"},
                {"domain": "holodomain_registry", "range": "2029-2030"},
            ],
        },
        {
            "superdomain": "meta_domain",
            "domains": [
                {"domain": "base_registry", "range": "2031-2032"},
            ],
        },
    ]
    path = tmp_path / "infrastructure.json"
    path.write_text(json.dumps(infrastructure), encoding="utf-8")
    manager = SimpleNamespace(infrastructure_path=str(path))
    window = TierListWindow(character_manager=manager)

    window.add_infrastructure_resources("domain")
    domain_items = [
        item
        for item in window.project.items.values()
        if item.metadata.get("resource_type") == "domain"
    ]
    superdomain_items = [
        item
        for item in window.project.items.values()
        if item.metadata.get("resource_type") == "superdomain"
    ]
    assert len(domain_items) == 3
    assert superdomain_items == []

    window.add_infrastructure_resources("domain")
    assert len([
        item
        for item in window.project.items.values()
        if item.metadata.get("resource_type") == "domain"
    ]) == 3

    window.add_infrastructure_resources("superdomain")
    superdomain_items = [
        item
        for item in window.project.items.values()
        if item.metadata.get("resource_type") == "superdomain"
    ]
    assert {item.text for item in superdomain_items} == {
        "hyper domain",
        "meta domain",
    }

    window.dirty = False
    window.close()



def test_clear_bank_deletes_bank_and_tier_items_after_confirmation(qapp, monkeypatch):
    window = TierListWindow()
    window.project.add_item(TierItem(kind="image", text="Importada"))
    window.project.add_item(
        TierItem(kind="character", text="Personaje", image_path="character.png"),
        to_bank=False,
        row_id=window.project.rows[0].id,
    )
    row_titles = [row.title for row in window.project.rows]
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )

    assert window.clear_bank() is True
    assert window.project.items == {}
    assert window.project.bank_item_ids == []
    assert all(not row.item_ids for row in window.project.rows)
    assert [row.title for row in window.project.rows] == row_titles
    assert window.bank_count_label.text() == "0 elementos"
    assert window.dirty is True
    window.dirty = False
    window.close()


def test_clear_bank_keeps_items_when_confirmation_is_cancelled(qapp, monkeypatch):
    window = TierListWindow()
    item = window.project.add_item(TierItem(kind="text", text="Conservar"))
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )

    assert window.clear_bank() is False
    assert item.id in window.project.items
    assert window.project.bank_item_ids == [item.id]
    window.dirty = False
    window.close()


def test_year_and_text_values_are_centered_above_their_bottom_kind_label(qapp):
    year = TierItemCard(TierItem(kind="year", text="2027"))
    text_item = TierItemCard(TierItem(kind="text", text="A long label"))

    assert year.image_label.text() == "2027"
    assert year.text_label.text() == "AÑO"
    assert text_item.image_label.text() == "A long label"
    assert text_item.text_label.text() == "TEXTO"

    year.deleteLater()
    text_item.deleteLater()


def test_character_and_imported_image_labels_are_complete_and_toggleable(qapp):
    long_name = "A very long character or imported image label that must remain complete"
    character = TierItemCard(
        TierItem(kind="character", text=long_name, image_path="character.png")
    )
    imported_image = TierItemCard(
        TierItem(kind="image", text=long_name, image_path="imported.png")
    )
    hidden_label = TierItemCard(
        TierItem(kind="image", text=long_name, image_path="imported.png"),
        show_image_label=False,
    )

    assert character.text_label.text() == long_name
    assert imported_image.text_label.text() == long_name
    assert not character.text_label.isHidden()
    assert not imported_image.text_label.isHidden()
    assert hidden_label.text_label.isHidden()
    assert hidden_label.image_label.width() > 0

    character.deleteLater()
    imported_image.deleteLater()
    hidden_label.deleteLater()


def test_toolbar_checkbox_rebuilds_cards_without_image_labels(qapp):
    window = TierListWindow()
    label = "Secondary character full name"
    item = window.project.add_item(
        TierItem(kind="character", text=label, image_path="character.png")
    )
    window._render_project()
    window.project.move_item(item.id, target_row_id=window.project.rows[0].id)
    window._render_project()

    card = window._tier_row_widgets[0].drop_area.flow_layout.itemAt(0).widget()
    assert card.text_label.text() == label
    assert not card.text_label.isHidden()

    window.image_labels_checkbox.setChecked(False)
    card = window._tier_row_widgets[0].drop_area.flow_layout.itemAt(0).widget()
    assert card.text_label.isHidden()

    window.image_labels_checkbox.setChecked(True)
    card = window._tier_row_widgets[0].drop_area.flow_layout.itemAt(0).widget()
    assert not card.text_label.isHidden()

    window.dirty = False
    window.close()



def test_import_actions_are_in_a_bottom_toolbar_and_window_is_top_level(qapp):
    window = TierListWindow()
    assert window.parent() is None
    assert window.main_toolbar is not window.import_toolbar
    assert window.toolBarArea(window.main_toolbar) == Qt.ToolBarArea.TopToolBarArea
    assert window.toolBarArea(window.import_toolbar) == Qt.ToolBarArea.BottomToolBarArea

    import_action_names = {
        action.text() for action in window.import_toolbar.actions()
    }
    assert {
        "Añadir texto",
        "Años",
        "Iconos primarios",
        "Iconos secundarios",
        "Dominios",
        "Superdominios",
        "Importar imágenes",
        "Imagen desde URL",
    }.issubset(import_action_names)

    top_action_names = {
        action.text() for action in window.main_toolbar.actions()
    }
    assert "Importar imágenes" not in top_action_names
    assert "Iconos primarios" not in top_action_names

    window.showMaximized()
    qapp.processEvents()
    assert window.isMaximized()
    window.dirty = False
    window.close()


def test_metadata_and_bank_visibility_are_saved_and_restored(qapp):
    settings = QSettings("etudetools", "year_struct_vasculum")
    metadata_key = "tierlist/metadata_panel_visible"
    bank_key = "tierlist/bank_dock_visible"
    previous_metadata = settings.value(metadata_key, None)
    previous_bank = settings.value(bank_key, None)

    try:
        settings.setValue(metadata_key, True)
        settings.setValue(bank_key, True)
        settings.sync()

        first = TierListWindow()
        first.show()
        qapp.processEvents()
        first.metadata_toggle_action.setChecked(False)
        first.bank_dock.close()
        qapp.processEvents()

        assert settings.value(metadata_key, True, type=bool) is False
        assert settings.value(bank_key, True, type=bool) is False
        first.dirty = False
        first.close()

        second = TierListWindow()
        assert second.metadata_panel.isHidden()
        assert second.bank_dock.isHidden()

        second.metadata_toggle_action.setChecked(True)
        second.bank_toggle_action.trigger()
        qapp.processEvents()
        assert settings.value(metadata_key, False, type=bool) is True
        assert settings.value(bank_key, False, type=bool) is True
        second.dirty = False
        second.close()
    finally:
        if previous_metadata is None:
            settings.remove(metadata_key)
        else:
            settings.setValue(metadata_key, previous_metadata)
        if previous_bank is None:
            settings.remove(bank_key)
        else:
            settings.setValue(bank_key, previous_bank)
        settings.sync()
