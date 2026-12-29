import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QMessageBox

from app_core.typed_engine import doubao_voice_config
from core.settings_store import SettingsStore
from gui.voice_selector_dialog import VoiceSelectorDialog


def test_custom_tts_routing():
    for sid, resource in [("S_abc", "seed-icl-2.0"), ("new_voice", "seed-tts-2.0")]:
        cfg = doubao_voice_config("key", sid, custom=True)
        assert (cfg.speaker_id, cfg.resource_id) == (sid, resource)


def test_library(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "settings.json"
    monkeypatch.setattr(SettingsStore, "_sync_to_environ", lambda *args: None)
    store = SettingsStore(path)
    dlg = VoiceSelectorDialog(store=store)
    dlg._mode_chips["mine"].click()

    def fill():
        editor = app.activeModalWidget()
        name, speaker = editor.findChildren(QLineEdit)
        name.setText("我的测试")
        speaker.setText(" S_test ")
        next(b for b in editor.findChildren(QPushButton) if b.text() == "保存").click()

    QTimer.singleShot(0, fill)
    dlg._edit_voice()
    assert dlg.selected_voice == "S_test"
    assert SettingsStore(path).get().doubao_voices == {"S_test": "我的测试"}
    dlg._search.setText("测试")
    assert len(dlg._rows) == 1
    store.save(replace(store.get(), s2s_speaker_id="S_test"))
    dlg._save_library("S_test", "S_edit", "改名")
    assert store.get().s2s_speaker_id == "S_edit"
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    dlg._delete_voice("S_edit")
    assert not store.get().doubao_voices
    assert store.get().s2s_speaker_id == ""
    assert "mine" not in VoiceSelectorDialog(engine="qwen", store=store)._mode_chips
    dlg.close()
