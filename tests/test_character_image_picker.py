from pathlib import Path

from character_visor.image_picker import (
    IMAGE_PICKER_LAST_DIRECTORY_KEY,
    get_image_picker_start_directory,
    remember_image_picker_directory,
)
from character_visor.character_dialog import CharacterEditDialog
from character_visor.image_picker_dialog import (
    CharacterImagePickerDialog,
    ImageThumbnailWorker,
    _compare_picker_entries,
)
from functools import cmp_to_key
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtGui import QImage, QColor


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


def test_picker_uses_home_candidate_when_no_external_folder_is_remembered(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    settings = FakeSettings()

    result = get_image_picker_start_directory(
        settings, None, home, tmp_path / "dependent"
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



class FakeLineEdit:
    def __init__(self):
        self.value = ""

    def setText(self, value):
        self.value = value


def test_character_icon_picker_starts_in_the_character_folder(tmp_path):
    character_folder = tmp_path / "2025" / "22. album" / "22. Demo"
    character_folder.mkdir(parents=True)
    selected_image = character_folder / "portrait.png"
    selected_image.write_bytes(b"image")

    class FakeDialog:
        initial_character_path = character_folder
        current_character_path = character_folder
        txt_icon_path = FakeLineEdit()

        def _select_image_file(self, title, start_directory=None):
            self.title = title
            self.start_directory = start_directory
            return selected_image

    dialog = FakeDialog()
    CharacterEditDialog.set_icon_file(dialog)

    assert dialog.start_directory == character_folder
    assert dialog.txt_icon_path.value == "portrait.png"


def test_character_background_picker_starts_in_the_character_folder(tmp_path):
    character_folder = tmp_path / "2025" / "22. album" / "22. Demo"
    character_folder.mkdir(parents=True)
    selected_image = character_folder / "background.png"
    selected_image.write_bytes(b"image")

    class FakeDialog:
        initial_character_path = character_folder
        current_character_path = character_folder
        txt_bg_path = FakeLineEdit()

        def _select_image_file(self, title, start_directory=None):
            self.title = title
            self.start_directory = start_directory
            return selected_image

    dialog = FakeDialog()
    CharacterEditDialog.set_bg_file(dialog)

    assert dialog.start_directory == character_folder
    assert dialog.txt_bg_path.value == "background.png"



def test_visual_picker_orders_folders_and_files_like_windows_explorer():
    entries = [
        (True, "Imagen 10.png", None, False),
        (False, "Carpeta 10", None, True),
        (True, "Imagen 2.png", None, False),
        (False, "Carpeta 2", None, True),
    ]

    entries.sort(key=cmp_to_key(_compare_picker_entries))

    assert [entry[1] for entry in entries] == [
        "Carpeta 2",
        "Carpeta 10",
        "Imagen 2.png",
        "Imagen 10.png",
    ]



def test_picker_emits_ordered_entries_before_batched_thumbnails(tmp_path):
    (tmp_path / "Carpeta 10").mkdir()
    (tmp_path / "Carpeta 2").mkdir()
    for name in ("Imagen 10.png", "Imagen 2.png"):
        image = QImage(24, 18, QImage.Format.Format_ARGB32)
        image.fill(QColor("red"))
        assert image.save(str(tmp_path / name))

    worker = ImageThumbnailWorker(tmp_path, generation=7)
    events = []
    worker.entries_ready.connect(
        lambda generation, entries: events.append(
            ("entries", generation, [(Path(path).name, is_dir) for path, is_dir in entries])
        )
    )
    worker.thumbnails_ready.connect(
        lambda generation, batch: events.append(
            ("thumbnails", generation, [(Path(path).name, not image.isNull()) for path, image in batch])
        )
    )
    worker.run()

    assert events[0] == (
        "entries",
        7,
        [
            ("Carpeta 2", True),
            ("Carpeta 10", True),
            ("Imagen 2.png", False),
            ("Imagen 10.png", False),
        ],
    )
    assert events[1] == (
        "thumbnails",
        7,
        [("Imagen 2.png", True), ("Imagen 10.png", True)],
    )


def test_picker_reports_unreadable_images_as_empty_thumbnail_results(tmp_path):
    broken = tmp_path / "broken.png"
    broken.write_text("not an image", encoding="utf-8")
    worker = ImageThumbnailWorker(tmp_path, generation=4)
    batches = []
    worker.thumbnails_ready.connect(lambda generation, batch: batches.append(batch))
    worker.run()
    assert len(batches) == 1
    assert batches[0][0][0] == str(broken)
    assert batches[0][0][1].isNull()


def test_picker_keeps_event_loop_responsive_while_populating_large_grid(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    for index in range(60):
        (tmp_path / f"Carpeta {index + 1}").mkdir()
    dialog = CharacterImagePickerDialog(start_directory=tmp_path)
    worker = next(iter(dialog._workers))
    loop = QtCore.QEventLoop()
    heartbeat = {"count": 0}
    ticker = QtCore.QTimer()
    ticker.setInterval(1)
    ticker.timeout.connect(
        lambda: heartbeat.__setitem__("count", heartbeat["count"] + 1)
    )
    ticker.start()
    # Observe actual QThread completion, not only the pre-finished scan signal.
    worker.finished.connect(loop.quit)
    QtCore.QTimer.singleShot(5000, loop.quit)
    try:
        dialog.show()
        loop.exec()
        assert worker.wait(1000)
        app.processEvents()
        # The fixture contains exactly 60 immediate subfolders and no image files.
        assert dialog.image_list.count() == 60
        assert heartbeat["count"] >= 2
    finally:
        ticker.stop()
        for current in tuple(dialog._workers):
            if current.isRunning():
                current.cancel()
                current.wait(3000)
        dialog.reject()
        app.processEvents()



def test_character_secondary_icon_picker_starts_in_the_character_folder(tmp_path):
    character_folder = tmp_path / "2025" / "22. album" / "22. Demo"
    character_folder.mkdir(parents=True)
    selected_image = character_folder / "alternate.png"
    selected_image.write_bytes(b"image")

    class FakeDialog:
        initial_character_path = character_folder
        current_character_path = character_folder
        txt_icon_snd_path = FakeLineEdit()

        def _select_image_file(self, title, start_directory=None):
            self.title = title
            self.start_directory = start_directory
            return selected_image

    dialog = FakeDialog()
    CharacterEditDialog.set_icon_snd_file(dialog)

    assert dialog.title == "Elegir Icono Secundario"
    assert dialog.start_directory == character_folder
    assert dialog.txt_icon_snd_path.value == "alternate.png"
