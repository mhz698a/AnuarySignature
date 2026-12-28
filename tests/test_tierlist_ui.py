import json
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication, QToolBar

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
