from pathlib import Path

from PyQt6.QtCore import QCoreApplication

from domain_visor import character_credential_backup_dialog as backup_dialog


APP = QCoreApplication.instance() or QCoreApplication([])


def test_single_character_backup_skips_full_report_for_icon_only_save(
    tmp_path,
    monkeypatch,
):
    backup_calls = []

    class FakeBackupService:
        def __init__(self, dependent_path):
            backup_calls.append(("init", Path(dependent_path)))

        def backup_character(self, character):
            backup_calls.append(("backup", character["name"]))
            return {"warnings": []}

    class UnexpectedReportService:
        def __init__(self, *args, **kwargs):
            raise AssertionError(
                "An icon-only edit must not scan the dependent drive"
            )

    monkeypatch.setattr(
        backup_dialog, "CharacterCredentialBackupService", FakeBackupService
    )
    monkeypatch.setattr(
        backup_dialog, "DependentDirectoryReportService", UnexpectedReportService
    )

    worker = backup_dialog.SingleCharacterBackupWorker(
        tmp_path,
        {"name": "character", "icon_path": "portrait.png"},
    )
    completed = []
    worker.completed.connect(completed.append)

    worker.run()

    assert backup_calls == [
        ("init", tmp_path),
        ("backup", "character"),
    ]
    assert completed[0]["dependent_report_updated"] is None


def test_single_character_backup_generates_report_when_credential_filename_changes(
    tmp_path,
    monkeypatch,
):
    report_calls = []

    class FakeBackupService:
        def __init__(self, dependent_path):
            pass

        def backup_character(self, character):
            return {"warnings": []}

    class FakeReportService:
        def __init__(self, dependent_path, report_path):
            report_calls.append(("init", Path(dependent_path), report_path))

        def generate_or_update(self):
            report_calls.append(("generate",))

    monkeypatch.setattr(
        backup_dialog, "CharacterCredentialBackupService", FakeBackupService
    )
    monkeypatch.setattr(
        backup_dialog, "DependentDirectoryReportService", FakeReportService
    )

    worker = backup_dialog.SingleCharacterBackupWorker(
        tmp_path,
        {"name": "renamed_character"},
        update_dependent_report=True,
    )
    completed = []
    worker.completed.connect(completed.append)

    worker.run()

    assert report_calls[0][0] == "init"
    assert report_calls[1] == ("generate",)
    assert completed[0]["dependent_report_updated"] is True
