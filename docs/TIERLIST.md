# Tierlist

Tierlist is an editor integrated into AnuarySignature under **Herramientas → Tierlist**.

## Projects

A project is saved as UTF-8 JSON. The document stores:

- Project title and description.
- Tier rows in display order, including label, color and optional header-image path.
- Items with stable IDs, types, text, image path, source information and metadata.
- The ordered IDs in each tier and in the element bank.

The model validates that each item has exactly one location. Clearing or deleting a tier returns its items to the bank; it does not delete those elements.

Use **Nuevo**, **Abrir**, **Guardar** and **Guardar como** in the toolbar. Writes use a temporary file followed by an atomic replacement. The title/description panel can be hidden from the toolbar to maximize the tier workspace.

## Image assets

External image files and downloaded images are copied into:

`%LOCALAPPDATA%\AnuarySignature\Tierlists\assets\<project-id>\`

On systems without `LOCALAPPDATA`, the equivalent directory under the user's local share directory is used. Imported images therefore no longer depend on their original external path. Image URLs must use HTTP or HTTPS; each download is limited to 20 MB and validated as an image before being added.

The in-memory thumbnail cache is bounded and keyed by resolved file path, modification time and file size. Image decoding and scaling run through a private Qt thread pool and return QImage data to the GUI thread.

## Resource sources

- **Años** reads year ranges from the active Structure infrastructure JSON.
- **Dominios** imports only domain labels from the active infrastructure JSON; **Superdominios** imports only superdomain labels. Their source IDs prevent duplicate imports.
- **Iconos primarios** scans every four-digit year folder and character folder using `icon_path`; **Iconos secundarios** performs a separate scan using `icon_snd_path`. Both run in a background worker and deliberately avoid the six-entry-per-year presentation cache used by the infrastructure map. Character credentials are read only; this operation does not modify credentials or Structure.
- Selected character icons are copied into the project asset folder as snapshots; credentials and source images are not modified. Missing secondary icons remain empty and are never replaced by primary icons.
- Long domain and superdomain labels use wider, taller cards and are shown without the previous 24-character truncation.
- The element bank is a hideable right-side dock. Close it to expand the tier workspace and reopen it with the **Banco** toolbar action.
- **Añadir texto** accepts comma-separated labels.

## Editing and export

Each row has a fixed-width editable header, color selector, optional header image, responsive item area and controls to move, add, clear or delete rows. Cards use 80 × 80 px tiles. Dragging a card moves its stable item ID between rows and the bank; a placeholder marks the insertion point during the drag.

**Exportar PNG** captures the tier rows only, excluding the bank and toolbar. The title and description are added to the output. Editing controls are hidden by default and may be included. The result can be saved as PNG or copied to the clipboard.

- **Vaciar banco** removes all project elements in one confirmed action, including elements that have already been moved into tiers. Tier rows themselves remain.
- Image cards use complete, wrapped labels. The **Etiquetas de imágenes** toolbar checkbox hides or shows the names under imported images and character icons without affecting the underlying item data.
- Year and text cards display their actual value prominently in the center, with the small **AÑO** or **TEXTO** kind label at the bottom.

- Import actions are grouped in a dedicated bottom toolbar; project actions remain in the top toolbar.
- Tierlist opens as a parentless top-level window with its own taskbar button and starts maximized.
- The title/description panel and right bank dock visibility are saved immediately in the shared AnuarySignature QSettings store (`etudetools/year_struct_vasculum`) and restored on the next open.
