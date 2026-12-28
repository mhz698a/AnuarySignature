"""Serializable data model for editable Tierlist projects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4
import re


SCHEMA_VERSION = 1
ITEM_KINDS = {
    "text",
    "image",
    "year",
    "character",
    "infrastructure",
    "url",
}


def _new_id() -> str:
    return uuid4().hex


@dataclass
class TierItem:
    """An item that can exist in exactly one tier row or in the element bank."""

    kind: str = "text"
    text: str = ""
    image_path: str = ""
    source: str = ""
    source_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=_new_id)

    def __post_init__(self) -> None:
        self.id = str(self.id or _new_id())
        self.kind = str(self.kind or "text").strip().lower()
        if self.kind not in ITEM_KINDS:
            raise ValueError(f"Tipo de elemento no admitido: {self.kind}")
        self.text = str(self.text or "")
        self.image_path = str(self.image_path or "")
        self.source = str(self.source or "")
        self.source_id = str(self.source_id or "")
        if not isinstance(self.metadata, dict):
            raise ValueError("Los metadatos del elemento deben ser un objeto JSON.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "text": self.text,
            "image_path": self.image_path,
            "source": self.source,
            "source_id": self.source_id,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "TierItem":
        if not isinstance(value, dict):
            raise ValueError("Cada elemento debe ser un objeto JSON.")
        return cls(
            id=value.get("id") or _new_id(),
            kind=value.get("kind", "text"),
            text=value.get("text", ""),
            image_path=value.get("image_path", ""),
            source=value.get("source", ""),
            source_id=value.get("source_id", ""),
            metadata=value.get("metadata", {}),
        )


@dataclass
class TierRow:
    """A tier row with a label, background color and ordered item references."""

    title: str = "Nuevo nivel"
    color: str = "#765A00"
    item_ids: list[str] = field(default_factory=list)
    id: str = field(default_factory=_new_id)
    image_path: str = ""

    def __post_init__(self) -> None:
        self.id = str(self.id or _new_id())
        self.title = str(self.title or "Nuevo nivel")
        self.color = str(self.color or "#765A00")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", self.color):
            raise ValueError("El color del nivel debe usar formato hexadecimal #RRGGBB.")
        self.item_ids = [str(item_id) for item_id in self.item_ids]
        self.image_path = str(self.image_path or "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "color": self.color,
            "image_path": self.image_path,
            "item_ids": list(self.item_ids),
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "TierRow":
        if not isinstance(value, dict):
            raise ValueError("Cada nivel debe ser un objeto JSON.")
        item_ids = value.get("item_ids", [])
        if not isinstance(item_ids, list):
            raise ValueError("item_ids debe ser una lista.")
        return cls(
            id=value.get("id") or _new_id(),
            title=value.get("title", "Nuevo nivel"),
            color=value.get("color", "#765A00"),
            item_ids=item_ids,
            image_path=value.get("image_path", ""),
        )


@dataclass
class TierListProject:
    """Complete Tierlist document, independent from the application UI."""

    title: str = "Tierlist"
    description: str = ""
    rows: list[TierRow] = field(default_factory=list)
    items: dict[str, TierItem] = field(default_factory=dict)
    bank_item_ids: list[str] = field(default_factory=list)
    id: str = field(default_factory=_new_id)

    def __post_init__(self) -> None:
        self.id = str(self.id or _new_id())
        self.title = str(self.title or "Tierlist")
        self.description = str(self.description or "")
        self.rows = [
            row if isinstance(row, TierRow) else TierRow.from_dict(row)
            for row in self.rows
        ]
        normalized_items: dict[str, TierItem] = {}
        for key, item in self.items.items():
            normalized = (
                item if isinstance(item, TierItem) else TierItem.from_dict(item)
            )
            if str(key) != normalized.id:
                raise ValueError(
                    "La clave del elemento debe coincidir con su ID."
                )
            if normalized.id in normalized_items:
                raise ValueError(f"ID de elemento duplicado: {normalized.id}")
            normalized_items[normalized.id] = normalized
        self.items = normalized_items
        self.bank_item_ids = [str(item_id) for item_id in self.bank_item_ids]
        self.validate()

    @classmethod
    def create_default(cls) -> "TierListProject":
        """Create an empty project with a conventional editable tier sequence."""
        return cls(
            rows=[
                TierRow(title="S", color="#e6b422"),
                TierRow(title="A", color="#d46a6a"),
                TierRow(title="B", color="#d99a45"),
                TierRow(title="C", color="#c9b84f"),
                TierRow(title="D", color="#68a77b"),
                TierRow(title="F", color="#6b8fbd"),
            ]
        )

    def validate(self) -> None:
        """Ensure every stored item has exactly one location."""
        row_ids = [row.id for row in self.rows]
        if len(row_ids) != len(set(row_ids)):
            raise ValueError("Hay IDs de nivel duplicados.")

        locations = list(self.bank_item_ids)
        for row in self.rows:
            locations.extend(row.item_ids)

        if len(locations) != len(set(locations)):
            raise ValueError("Un elemento no puede aparecer en más de una ubicación.")

        unknown = set(locations) - set(self.items)
        if unknown:
            raise ValueError(
                "Hay referencias a elementos inexistentes: "
                + ", ".join(sorted(unknown))
            )

        unplaced = set(self.items) - set(locations)
        if unplaced:
            raise ValueError(
                "Hay elementos sin ubicación: " + ", ".join(sorted(unplaced))
            )

    def add_row(
        self,
        title: str = "Nuevo nivel",
        color: str = "#765A00",
        index: int | None = None,
    ) -> TierRow:
        row = TierRow(title=title, color=color)
        if index is None:
            self.rows.append(row)
        else:
            self.rows.insert(max(0, min(int(index), len(self.rows))), row)
        return row

    def remove_row(self, row_id: str) -> list[str]:
        """Remove a row and return its items to the bank without deleting them."""
        for index, row in enumerate(self.rows):
            if row.id == row_id:
                returned = list(row.item_ids)
                self.bank_item_ids.extend(returned)
                del self.rows[index]
                return returned
        raise KeyError(f"No existe el nivel {row_id}.")

    def clear_row(self, row_id: str) -> list[str]:
        """Return all items from a row to the bank, preserving their identities."""
        row = self.get_row(row_id)
        returned = list(row.item_ids)
        row.item_ids.clear()
        self.bank_item_ids.extend(returned)
        return returned

    def get_row(self, row_id: str) -> TierRow:
        for row in self.rows:
            if row.id == row_id:
                return row
        raise KeyError(f"No existe el nivel {row_id}.")

    def move_row(self, row_id: str, offset: int) -> None:
        current = next(
            (index for index, row in enumerate(self.rows) if row.id == row_id),
            None,
        )
        if current is None:
            raise KeyError(f"No existe el nivel {row_id}.")
        target = max(0, min(len(self.rows) - 1, current + int(offset)))
        if target != current:
            self.rows.insert(target, self.rows.pop(current))

    def add_item(
        self,
        item: TierItem,
        *,
        to_bank: bool = True,
        row_id: str | None = None,
        index: int | None = None,
    ) -> TierItem:
        if not isinstance(item, TierItem):
            raise TypeError("item debe ser una instancia de TierItem.")
        if item.id in self.items:
            raise ValueError(f"El elemento ya existe: {item.id}")
        if to_bank:
            target = self.bank_item_ids
        elif row_id is not None:
            target = self.get_row(row_id).item_ids
        else:
            raise ValueError("Se debe indicar el banco o un nivel de destino.")
        self.items[item.id] = item
        insertion = len(target) if index is None else max(0, min(int(index), len(target)))
        target.insert(insertion, item.id)
        return item

    def move_item(
        self,
        item_id: str,
        *,
        target_row_id: str | None,
        index: int | None = None,
    ) -> None:
        """Move an existing item to a row or back to the element bank."""
        if item_id not in self.items:
            raise KeyError(f"No existe el elemento {item_id}.")

        source = self.bank_item_ids if item_id in self.bank_item_ids else None
        if source is None:
            for row in self.rows:
                if item_id in row.item_ids:
                    source = row.item_ids
                    break
        if source is None:
            raise ValueError(f"El elemento {item_id} no tiene ubicación.")

        source.remove(item_id)
        target = (
            self.bank_item_ids
            if target_row_id is None
            else self.get_row(target_row_id).item_ids
        )
        insertion = len(target) if index is None else max(0, min(int(index), len(target)))
        target.insert(insertion, item_id)

    def remove_item(self, item_id: str) -> TierItem:
        """Delete an item from the project, not merely move it out of a row."""
        item = self.items.pop(item_id)
        if item_id in self.bank_item_ids:
            self.bank_item_ids.remove(item_id)
        for row in self.rows:
            if item_id in row.item_ids:
                row.item_ids.remove(item_id)
                break
        return item

    def clear_items(self) -> int:
        """Delete every item from the project while preserving its tier rows."""
        removed_count = len(self.items)
        self.items.clear()
        self.bank_item_ids.clear()
        for row in self.rows:
            row.item_ids.clear()
        self.validate()
        return removed_count

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "rows": [row.to_dict() for row in self.rows],
            "items": [item.to_dict() for item in self.items.values()],
            "bank_item_ids": list(self.bank_item_ids),
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "TierListProject":
        if not isinstance(value, dict):
            raise ValueError("El proyecto Tierlist debe ser un objeto JSON.")
        version = value.get("schema_version", 1)
        if version != SCHEMA_VERSION:
            raise ValueError(
                f"Versión de proyecto no compatible: {version}."
            )
        rows_data = value.get("rows", [])
        items_data = value.get("items", [])
        bank_data = value.get("bank_item_ids", [])
        if not isinstance(rows_data, list):
            raise ValueError("rows debe ser una lista.")
        if not isinstance(items_data, list):
            raise ValueError("items debe ser una lista.")
        if not isinstance(bank_data, list):
            raise ValueError("bank_item_ids debe ser una lista.")

        items: dict[str, TierItem] = {}
        for item_data in items_data:
            item = TierItem.from_dict(item_data)
            if item.id in items:
                raise ValueError(f"ID de elemento duplicado: {item.id}")
            items[item.id] = item

        return cls(
            id=value.get("id") or _new_id(),
            title=value.get("title", "Tierlist"),
            description=value.get("description", ""),
            rows=[TierRow.from_dict(row) for row in rows_data],
            items=items,
            bank_item_ids=bank_data,
        )
