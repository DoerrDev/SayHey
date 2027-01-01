import os
from dataclasses import replace
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton, QMessageBox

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

    preview = Mock()
    monkeypatch.setattr(dlg, "_preview_custom", preview)

    def fill():
        editor = app.activeModalWidget()
        name, speaker = editor.findChildren(QLineEdit)
        name.setText("我的测试")
        speaker.setText(" S_test ")
        combo = editor.findChild(QComboBox)
        combo.setCurrentIndex(combo.findData("seed-icl-1.0"))
        next(b for b in editor.findChildren(QPushButton) if "试听" in b.text()).click()
        next(b for b in editor.findChildren(QPushButton) if b.text() == "保存").click()

    QTimer.singleShot(0, fill)
    dlg._edit_voice()
    preview.assert_called_once_with("S_test", "seed-icl-1.0")
    assert dlg.selected_voice == "S_test"
    assert SettingsStore(path).get().doubao_voice_resources == {"S_test": "seed-icl-1.0"}
    assert dlg._rows[0].voice.is_s2s
    assert SettingsStore(path).get().doubao_voices == {"S_test": "我的测试"}
    dlg._search.setText("测试")
    assert len(dlg._rows) == 1
    store.save(replace(store.get(), s2s_speaker_id="S_test"))
    dlg._save_library("S_test", "S_edit", "改名", "seed-icl-2.0")
    assert store.get().doubao_voice_resources == {"S_edit": "seed-icl-2.0"}
    assert store.get().s2s_speaker_id == "S_edit"
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    dlg._delete_voice("S_edit")
    assert not store.get().doubao_voice_resources
    assert not store.get().doubao_voices
    assert store.get().s2s_speaker_id == ""
    assert "mine" not in VoiceSelectorDialog(engine="qwen", store=store)._mode_chips
    dlg.close()


@pytest.mark.parametrize("resource, cloned", [
    ("seed-icl-1.0", True), ("seed-icl-2.0", True),
    ("seed-tts-1.0", False), ("seed-tts-2.0", False),
    ("", False),
])
def test_s2s_voice_wire_format(resource, cloned):
    from app_core.translator import TranslatorConfig
    from app_core.volc_engine import TranslateRequest, VolcAstS2SEngine

    engine = VolcAstS2SEngine("", "", "volc.service_type.10053")
    sid = "S_example" if cloned else "ordinary"
    engine.config = TranslatorConfig("zh", "en", speaker_id=sid, tts_resource_id=resource)
    request = TranslateRequest.FromString(engine._build_start_request().SerializeToString())
    assert request.request_meta.ResourceID == "volc.service_type.10053"
    assert request.request.speaker_id == sid
    assert request.request.is_custom_speaker == cloned
    assert request.request.tts_resource_id == resource
    if resource:
        cfg = doubao_voice_config("", sid, custom=True, resource_id=resource)
        assert (cfg.speaker_id, cfg.resource_id) == (sid, resource)


@pytest.mark.parametrize("resources, expected", [
    ({}, "seed-icl-2.0"), ({"S_test": "seed-icl-1.0"}, "seed-icl-1.0"),
])
def test_mic_keeps_library_voice(monkeypatch, resources, expected):
    from app_core.audio_io import AudioRouteConfig
    from core.settings_store import AppSettings
    from gui import main_window

    window = Mock(_mic_thread=None)
    window._store.get.return_value = AppSettings(
        s2s_speaker_id="S_test", doubao_voices={"S_test": "test"}, doubao_voice_resources=resources,
    )
    panel = window._mic_panel
    panel.selected_engine.return_value = "huoshan"
    panel.selected_source_language.return_value = "zh"
    panel.selected_target_language.return_value = "en"
    panel.selected_speaker_id.return_value = "S_test"
    panel.simultaneous_interpretation_enabled.return_value = True
    panel.push_to_translate_enabled.return_value = False
    config = Mock(api_key="key", audio_route=AudioRouteConfig(None, None))
    monkeypatch.setattr(main_window, "build_app_config", lambda _: config)
    thread = Mock()
    monkeypatch.setattr(main_window, "ControllerThread", thread)
    monkeypatch.setattr(main_window, "QMessageBox", Mock())
    main_window.MainWindow._start_mic(window)
    thread.return_value.start.assert_called_once()
    assert config.speaker_id == "S_test"
    assert config.tts_resource_id == expected
    panel.set_speaker_id.assert_not_called()
    typed = main_window.MainWindow._build_typed_controller(window)
    assert typed.cfg.tts.speaker_id == "S_test"
    assert typed.cfg.tts.resource_id == expected


def test_resource_mismatch_hint():
    from app_core.doubao_voices import voice_error

    message = voice_error('{"error":"resource ID is mismatched with speaker related resource"}', "seed-icl-1.0")
    assert "声音复刻 1.0" in message and "我的音色" in message
    assert voice_error("unknown error", "") == "unknown error"
