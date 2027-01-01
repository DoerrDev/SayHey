from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path

from app_core.doubao_voices import VOICE_RESOURCES, voice_resource
from core.settings_store import SettingsStore
from PySide6.QtCore import QBuffer, QIODevice, Qt, Signal, Slot, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


_VOICE_JSON_PATH = Path(__file__).resolve().parent.parent / "resource" / "volc_voice_list_seed_tts_2.0.json"

S2S_VOICE_TYPES = {"zh_female_vv_uranus_bigtts", "zh_male_jingqiangkanye_emo_mars_bigtts"}


def voice_is_s2s(engine: str, speaker_id: str) -> bool | None:
    sid = (speaker_id or "").strip()
    if not sid:
        return None
    if engine == "qwen":
        from app_core.qwen_voices import QWEN_VOICE_BY_ID
        v = QWEN_VOICE_BY_ID.get(sid)
        return v.is_s2s if v else None
    return sid in S2S_VOICE_TYPES

_LANG_LABEL = {
    "zh-cn": ("🇨🇳", "中文"),
    "en": ("🇺🇸", "英语"),
    "ja": ("🇯🇵", "日语"),
    "id": ("🇮🇩", "印尼语"),
    "es-mx": ("🇲🇽", "西语"),
    "pt-br": ("🇧🇷", "葡语"),
    "ko": ("🇰🇷", "韩语"),
    "fr": ("🇫🇷", "法语"),
    "de": ("🇩🇪", "德语"),
}


@dataclass
class Voice:
    voice_type: str
    name: str
    gender: str
    age: str
    description: str
    emoji: str
    trial_url: str
    languages: list[str] = field(default_factory=list)
    is_s2s: bool = False


def _extra_s2s_voices() -> list[Voice]:
    return [
        Voice(
            voice_type="zh_male_jingqiangkanye_emo_mars_bigtts",
            name="京腔侃爷",
            gender="男",
            age="中年",
            description="同声传译专用音色，京味儿地道、带感官情绪。",
            emoji="🎙️",
            trial_url="",
            languages=["zh-cn"],
            is_s2s=True,
        ),
    ]


def load_voices() -> list[Voice]:
    voices: list[Voice] = []
    try:
        data = json.loads(_VOICE_JSON_PATH.read_text(encoding="utf-8"))
        for s in data.get("Result", {}).get("Speakers", []):
            vt = str(s.get("VoiceType", "")).strip()
            if not vt:
                continue
            langs = [str(l.get("Language", "")).strip().lower() for l in (s.get("Languages") or [])]
            voices.append(Voice(
                voice_type=vt,
                name=str(s.get("Name", "")).strip() or vt,
                gender=str(s.get("Gender", "")).strip(),
                age=str(s.get("Age", "")).strip(),
                description=str(s.get("Description", "")).strip(),
                emoji=str(s.get("Emoji", "")).strip(),
                trial_url=str(s.get("TrialURL", "")).strip(),
                languages=[l for l in langs if l],
                is_s2s=vt in S2S_VOICE_TYPES,
            ))
    except (OSError, json.JSONDecodeError):
        pass

    have = {v.voice_type for v in voices}
    for extra in _extra_s2s_voices():
        if extra.voice_type not in have:
            voices.append(extra)
    return voices


def load_qwen_voices() -> list[Voice]:
    from app_core.qwen_voices import QWEN_VOICES
    out: list[Voice] = []
    for v in QWEN_VOICES:
        gender = "女" if v.gender == "female" else "男"
        out.append(Voice(
            voice_type=v.voice_id,
            name=v.display_name,
            gender=gender,
            age="",
            description=v.description or f"Qwen 官方音色 · 支持 {v.language}",
            emoji="🎙️",
            trial_url="",
            languages=["zh-cn", "en"],
            is_s2s=v.is_s2s,
        ))
    return out


class _Chip(QPushButton):
    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName("voiceChip")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class VoiceRow(QFrame):
    clicked = Signal(str)
    preview = Signal(str, str)

    def __init__(self, voice: Voice, parent=None, force_playable: bool = False) -> None:
        super().__init__(parent)
        self.voice = voice
        self._force_playable = force_playable
        self.setObjectName("voiceCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(14)

        self._radio = QLabel()
        self._radio.setObjectName("voiceRadio")
        outer.addWidget(self._radio, 0, Qt.AlignmentFlag.AlignVCenter)

        emoji = QLabel(self.voice.emoji or "🎵")
        emoji.setObjectName("voiceEmoji")
        outer.addWidget(emoji, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        name = QLabel(self.voice.name)
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setObjectName("voiceName")
        title_row.addWidget(name)
        if self.voice.is_s2s:
            badge = QLabel("同传可用")
            badge.setObjectName("voiceBadgeS2S")
            title_row.addWidget(badge)
        meta_bits = [b for b in [self.voice.gender, self.voice.age] if b]
        if meta_bits:
            meta = QLabel(" · ".join(meta_bits))
            meta.setObjectName("voiceMetaSmall")
            title_row.addWidget(meta)
        title_row.addStretch(1)
        info.addLayout(title_row)

        vt = QLabel(self.voice.voice_type)
        vt.setTextFormat(Qt.TextFormat.PlainText)
        vt.setObjectName("voiceType")
        info.addWidget(vt)

        desc_text = self.voice.description or "官方音色"
        desc = QLabel(desc_text)
        desc.setObjectName("voiceDesc")
        desc.setWordWrap(True)
        info.addWidget(desc)

        flags = "".join(_LANG_LABEL.get(l, ("🏳️", l))[0] for l in self.voice.languages)
        if flags:
            lang = QLabel(flags)
            lang.setObjectName("voiceLangFlags")
            info.addWidget(lang)

        outer.addLayout(info, 1)

        self._play_btn = QPushButton("▶ 试听")
        self._play_btn.setObjectName("voicePlayBtn")
        self._play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_btn.setEnabled(bool(self.voice.trial_url) or self._force_playable)
        self._play_btn.clicked.connect(self._on_play_clicked)
        outer.addWidget(self._play_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def _on_play_clicked(self) -> None:
        self.preview.emit(self.voice.voice_type, self.voice.trial_url)

    def set_playing(self, playing: bool) -> None:
        self._play_btn.setText("■ 停止" if playing else "▶ 试听")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._play_btn.geometry().contains(event.pos()):
                self.clicked.emit(self.voice.voice_type)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self._radio.setProperty("selected", selected)
        for w in (self, self._radio):
            w.style().unpolish(w)
            w.style().polish(w)


class VoiceSelectorDialog(QDialog):
    voice_selected = Signal(str)
    _sample_ready = Signal(int, bytes, str)

    def __init__(self, current_voice: str = "", parent=None, engine: str = "huoshan", qwen_api_key: str = "",
                 store: SettingsStore | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowType.FramelessWindowHint)
            | Qt.WindowType.Window
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.setWindowTitle("音频选择")
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumSize(960, 720)
        self._engine = engine
        self._store = store
        settings = store.get() if store and engine == "huoshan" else None
        self._library = dict(settings.doubao_voices) if settings else {}
        self._resources = dict(settings.doubao_voice_resources) if settings else {}
        self._preview_token = 0
        self._sample = QBuffer(self)
        self._sample_ready.connect(self._play_sample)
        self._qwen_api_key = qwen_api_key
        self._voices = load_qwen_voices() if engine == "qwen" else load_voices()
        self._tts_thread = None
        self._tts_temp_path = None
        self._current_voice = current_voice
        self._rows: list[VoiceRow] = []
        self._search = QLineEdit()
        self._gender_chips: dict[str, _Chip] = {}
        self._lang_chips: dict[str, _Chip] = {}
        self._mode_chips: dict[str, _Chip] = {}
        self._mode_group: QButtonGroup | None = None
        self._selected_label = QLabel()
        self._selected_label.setTextFormat(Qt.TextFormat.PlainText)
        self._list_layout = QVBoxLayout()
        self._player = QMediaPlayer(self)
        self._audio_out = QAudioOutput(self)
        self._player.setAudioOutput(self._audio_out)
        self._playing_voice = ""
        self._player.playbackStateChanged.connect(self._on_playback_state)
        self._build_ui()
        self.restore_selection(current_voice)
        self._refresh_rows()
        self._update_selected_label()

    @property
    def selected_voice(self) -> str:
        return self._current_voice

    def _build_ui(self) -> None:
        self.setObjectName("voiceDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(_VOICE_DIALOG_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Subtitle hint (title now shown by native window title bar)
        sub_text = (
            "Qwen 官方音色：标有「同传可用」的支持同声传译，其余为 TTS 专用（仅打字翻译）。可用上方筛选按钮切换。"
            if self._engine == "qwen"
            else "同声传译可使用标有「同传可用」的音色。复刻音色请在「我的音色」中添加。"
        )
        subtitle = QLabel(sub_text)
        subtitle.setObjectName("voiceDialogSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setContentsMargins(20, 14, 20, 8)
        root.addWidget(subtitle)

        # Search row
        search_row = QHBoxLayout()
        search_row.setContentsMargins(20, 4, 20, 8)
        search_row.setSpacing(10)
        self._search.setObjectName("voiceSearch")
        self._search.setPlaceholderText("搜索名称 / voice_type / 描述")
        self._search.textChanged.connect(self._refresh_rows)
        search_row.addWidget(self._search, 1)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        modes = [("all", "全部"), ("s2s", "同传音色"), ("tts", "TTS 音色")]
        if self._engine == "huoshan":
            modes.append(("mine", "我的音色"))
        for key, label in modes:
            chip = _Chip(label)
            chip.setChecked(key == "all")
            self._mode_chips[key] = chip
            self._mode_group.addButton(chip)
            chip.toggled.connect(self._refresh_rows)
            search_row.addWidget(chip)
        clear_btn = QPushButton("清空筛选")
        clear_btn.setObjectName("voiceSecondaryButton")
        clear_btn.clicked.connect(self._clear_filters)
        search_row.addWidget(clear_btn)
        root.addLayout(search_row)

        # Filter chips: gender + language
        chips_row = QHBoxLayout()
        chips_row.setContentsMargins(20, 0, 20, 10)
        chips_row.setSpacing(6)
        chips_row.addWidget(self._make_section_label("性别"))
        for g in ["女", "男"]:
            chip = _Chip(g)
            chip.toggled.connect(self._refresh_rows)
            self._gender_chips[g] = chip
            chips_row.addWidget(chip)
        chips_row.addSpacing(12)
        chips_row.addWidget(self._make_section_label("语种"))
        present_langs = sorted({l for v in self._voices for l in v.languages})
        for lc in present_langs:
            flag, label = _LANG_LABEL.get(lc, ("🏳️", lc))
            chip = _Chip(f"{flag} {label}")
            chip.toggled.connect(self._refresh_rows)
            self._lang_chips[lc] = chip
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        self._filters = QWidget()
        self._filters.setLayout(chips_row)
        root.addWidget(self._filters)

        self._library_bar = QWidget()
        bar = QHBoxLayout(self._library_bar)
        bar.setContentsMargins(20, 4, 20, 10)
        self._library_label = QLabel()
        self._library_label.setObjectName("voiceFilterLabel")
        bar.addWidget(self._library_label, 1)
        add = QPushButton("＋ 添加音色")
        add.setObjectName("voiceApplyButton")
        add.clicked.connect(lambda: self._edit_voice())
        bar.addWidget(add)
        root.addWidget(self._library_bar)

        # Voice list
        scroll = QScrollArea()
        scroll.setObjectName("voiceScroll")
        scroll.setWidgetResizable(True)
        list_host = QWidget()
        list_host.setObjectName("voiceListHost")
        self._list_layout = QVBoxLayout(list_host)
        self._list_layout.setContentsMargins(20, 12, 20, 12)
        self._list_layout.setSpacing(8)
        self._list_layout.addStretch(1)
        scroll.setWidget(list_host)
        root.addWidget(scroll, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setContentsMargins(20, 12, 20, 14)
        footer.setSpacing(12)
        self._selected_label.setObjectName("voiceSelectedLabel")
        footer.addWidget(self._selected_label, 1)
        default_btn = QPushButton("使用默认")
        default_btn.setObjectName("voiceSecondaryButton")
        default_btn.clicked.connect(self._clear_selection)
        footer.addWidget(default_btn)
        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("voiceSecondaryButton")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        apply_btn = QPushButton("应用音色")
        apply_btn.setObjectName("voiceApplyButton")
        apply_btn.clicked.connect(self._accept_selection)
        footer.addWidget(apply_btn)
        root.addLayout(footer)

    def _make_section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("voiceFilterLabel")
        return lbl

    def _clear_filters(self) -> None:
        self._search.clear()
        for chip in list(self._gender_chips.values()) + list(self._lang_chips.values()):
            chip.setChecked(False)
        all_chip = self._mode_chips.get("all")
        if all_chip is not None:
            all_chip.setChecked(True)

    def _current_mode(self) -> str:
        for key, chip in self._mode_chips.items():
            if chip.isChecked():
                return key
        return "all"

    def _matches(self, voice: Voice) -> bool:
        mode = self._current_mode()
        if mode == "s2s" and not voice.is_s2s:
            return False
        if mode == "tts" and voice.is_s2s:
            return False
        active_genders = [g for g, c in self._gender_chips.items() if c.isChecked()]
        if active_genders and voice.gender not in active_genders:
            return False
        active_langs = [l for l, c in self._lang_chips.items() if c.isChecked()]
        if active_langs and not any(l in voice.languages for l in active_langs):
            return False
        q = self._search.text().strip().lower()
        if q:
            hay = " ".join([voice.name, voice.voice_type, voice.description, voice.gender, voice.age]).lower()
            if q not in hay:
                return False
        return True

    @Slot()
    def _refresh_rows(self) -> None:
        self._stop_preview()
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()

        mine = self._current_mode() == "mine"
        self._filters.setVisible(not mine)
        self._library_bar.setVisible(mine)
        self._library_label.setText(f"我的音色（{len(self._library)}） · 支持同传和打字翻译 · 试听将调用豆包服务")
        if mine:
            query = self._search.text().strip().casefold()
            matches = [
                Voice(sid, name or sid, "", "", VOICE_RESOURCES[voice_resource(sid, self._resources.get(sid, ""))],
                      "🎙", "", is_s2s=True)
                for sid, name in self._library.items() if query in f"{name} {sid}".casefold()
            ]
        else:
            matches = [v for v in self._voices if self._matches(v)]
        # S2S voices first, then by name
        matches.sort(key=lambda v: (not v.is_s2s, v.name))

        if not matches:
            empty = QLabel("还没有音色，点击「＋ 添加音色」保存你的音色 ID" if mine and not self._library else "没有匹配的音色")
            empty.setObjectName("voiceEmpty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.insertWidget(0, empty)
            return

        for voice in matches:
            row = VoiceRow(voice, force_playable=mine or self._engine == "qwen")
            if mine:
                for text, action in (("编辑", self._edit_voice), ("删除", self._delete_voice)):
                    button = QPushButton(text)
                    button.setObjectName("voiceSecondaryButton")
                    button.clicked.connect(lambda checked=False, sid=voice.voice_type, fn=action: fn(sid))
                    row.layout().addWidget(button)
            row.clicked.connect(self._select_voice)
            row.preview.connect(self._on_preview)
            row.set_selected(voice.voice_type == self._current_voice)
            self._rows.append(row)
            self._list_layout.insertWidget(self._list_layout.count() - 1, row)

    @Slot(str)
    def _select_voice(self, voice_type: str) -> None:
        self._current_voice = voice_type
        for row in self._rows:
            row.set_selected(row.voice.voice_type == voice_type)
        self._update_selected_label()

    @Slot()
    def _clear_selection(self) -> None:
        self._current_voice = ""
        for row in self._rows:
            row.set_selected(False)
        self._update_selected_label()

    def _update_selected_label(self) -> None:
        label = self._library.get(self._current_voice) or self._current_voice or "服务默认音色"
        self._selected_label.setText(f"当前选择：{label}")
        self._selected_label.setToolTip(self._current_voice)

    @Slot()
    def _accept_selection(self) -> None:
        self._stop_preview()
        self.voice_selected.emit(self._current_voice)
        self.accept()

    @Slot(str, str)
    def _on_preview(self, voice_type: str, url: str) -> None:
        if self._playing_voice == voice_type:
            self._stop_preview()
            return
        if url:
            self._stop_preview()
            self._playing_voice = voice_type
            self._player.setSource(QUrl(url))
            self._player.play()
            for row in self._rows:
                row.set_playing(row.voice.voice_type == voice_type)
            return
        if self._engine == "qwen":
            self._preview_qwen(voice_type)
        elif voice_type in self._library:
            self._preview_custom(voice_type)

    def restore_selection(self, sid: str) -> None:
        self._current_voice = sid
        if sid in self._library:
            self._search.clear()
            self._mode_chips["mine"].setChecked(True)

    def _edit_voice(self, old: str = "") -> None:
        editor = QDialog(self)
        editor.setObjectName("voiceDialog")
        editor.setWindowTitle("编辑音色" if old else "添加音色")
        editor.setMinimumWidth(420)
        layout = QVBoxLayout(editor)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        name = QLineEdit(self._library.get(old, ""))
        name.setMaxLength(40)
        speaker = QLineEdit(old)
        speaker.setPlaceholderText("粘贴音色 ID，例如 S_Ab123")
        for title, field in (("音色名称（选填）", name), ("音色 ID", speaker)):
            label = QLabel(title)
            label.setObjectName("voiceFilterLabel")
            layout.addWidget(label)
            field.setObjectName("voiceSearch")
            layout.addWidget(field)
        resource = QComboBox()
        resource.addItem("自动（按 ID 前缀，默认 2.0）", "")
        for rid, label in VOICE_RESOURCES.items():
            resource.addItem(f"{label}  ·  {rid}", rid)
        resource.setCurrentIndex(max(0, resource.findData(self._resources.get(old, ""))))
        title = QLabel("音色资源类型")
        title.setObjectName("voiceFilterLabel")
        layout.addWidget(title)
        layout.addWidget(resource)
        hint = QLabel()
        hint.setWordWrap(True)

        def update_hint() -> None:
            sid = speaker.text().strip()
            rid = voice_resource(sid, resource.currentData())
            hint.setText(f"将使用{VOICE_RESOURCES[rid]}。请与火山控制台中的音色版本保持一致。"
                         if sid else "自动模式下 S_ 开头使用声音复刻 2.0，其他 ID 使用语音合成 2.0。")

        speaker.textChanged.connect(update_hint)
        resource.currentIndexChanged.connect(update_hint)
        update_hint()
        hint.setObjectName("voiceDialogSubtitle")
        layout.addWidget(hint)
        actions = QHBoxLayout()
        layout.addLayout(actions)

        def submit(preview: bool) -> None:
            sid = speaker.text().strip()
            if not sid or any(c.isspace() for c in sid) or not sid.isprintable():
                hint.setText("请填写有效音色 ID，ID 中请勿包含空格。")
                return
            if sid in S2S_VOICE_TYPES:
                hint.setText("这是同传音色，请在「同传音色」中选择。")
                return
            if sid != old and sid in self._library:
                hint.setText("该 ID 已在我的音色库中。")
                return
            if preview:
                self._preview_custom(sid, resource.currentData())
                return
            self._save_library(old, sid, name.text().strip(), resource.currentData())
            editor.accept()

        for text, callback in (("▶ 试听", lambda: submit(True)), ("取消", editor.reject),
                               ("保存", lambda: submit(False))):
            button = QPushButton(text)
            button.setObjectName("voiceApplyButton" if text == "保存" else "voiceSecondaryButton")
            button.setAutoDefault(False)
            button.setDefault(text == "保存")
            button.clicked.connect(callback)
            actions.addWidget(button)
            if text == "▶ 试听":
                actions.addStretch()
        editor.exec()
        self._stop_preview()
        editor.deleteLater()

    def _delete_voice(self, sid: str) -> None:
        if QMessageBox.question(self, "删除音色", "确认删除该音色？若正在使用，将恢复默认音色。") == QMessageBox.Yes:
            self._save_library(sid, "", "")

    def _save_library(self, old: str, sid: str, name: str, resource_id: str = "") -> None:
        library = self._library.copy()
        resources = self._resources.copy()
        resources.pop(old, None)
        if sid and resource_id:
            resources[sid] = resource_id
        library.pop(old, None)
        if sid:
            library[sid] = name
        if self._store:
            current = self._store.get()
            active_changed = bool(old and old != sid and current.s2s_speaker_id == old)
            self._store.save(replace(current, doubao_voices=library, doubao_voice_resources=resources,
                                     s2s_speaker_id=sid if active_changed else current.s2s_speaker_id))
            if active_changed and current.translator_engine == "huoshan":
                self.voice_selected.emit(sid)
        self._resources = resources
        self._library = library
        if sid or self._current_voice == old:
            self._current_voice = sid
        self._search.clear()
        self._refresh_rows()
        self._update_selected_label()

    def _preview_custom(self, sid: str, resource_id: str | None = None) -> None:
        import asyncio
        import threading
        from app_core.typed_engine import doubao_tts_stream, doubao_voice_config

        self._stop_preview()
        key = self._store.get().volc_api_key if self._store else ""
        if not key:
            QMessageBox.warning(self, "试听", "请先在设置中填写火山引擎 App Key。")
            return
        token = self._preview_token
        self._playing_voice = sid
        for row in self._rows:
            row.set_playing(row.voice.voice_type == sid)
        if resource_id is None:
            resource_id = self._resources.get(sid, "")
        cfg = doubao_voice_config(key, sid, custom=True, resource_id=resource_id)

        def worker() -> None:
            pcm = bytearray()
            error = ""
            try:
                asyncio.run(doubao_tts_stream(cfg, "你好，这是我的自定义音色。", pcm.extend))
                if not pcm:
                    error = "没有收到音频，请检查音色 ID 和资源权限。"
            except Exception as exc:
                error = str(exc) or "语音合成失败"
            try:
                self._sample_ready.emit(token, bytes(pcm), error)
            except RuntimeError:
                pass  # Window was destroyed during synthesis.

        threading.Thread(target=worker, daemon=True).start()

    @Slot(int, bytes, str)
    def _play_sample(self, token: int, pcm: bytes, error: str) -> None:
        if token != self._preview_token:
            return
        if error:
            self._stop_preview()
            QMessageBox.warning(self, "试听失败", error)
            return
        import io
        import wave
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(pcm)
        self._sample.setData(audio.getvalue())
        self._sample.open(QIODevice.OpenModeFlag.ReadOnly)
        self._player.setSourceDevice(self._sample, QUrl("sample.wav"))
        self._player.play()

    def _preview_qwen(self, voice_type: str) -> None:
        if not self._qwen_api_key:
            return
        self._stop_preview()
        self._playing_voice = voice_type
        for row in self._rows:
            row.set_playing(row.voice.voice_type == voice_type)
        import asyncio, tempfile, threading, wave
        from app_core.qwen_engine import QwenTtsConfig, qwen_tts_stream

        api_key = self._qwen_api_key
        sample_text = "你好，这是 Qwen 音色试听。Hello, this is a voice preview."

        def worker() -> None:
            buf = bytearray()
            def on_pcm(b: bytes) -> None:
                buf.extend(b)
            try:
                asyncio.run(qwen_tts_stream(QwenTtsConfig(api_key=api_key, voice=voice_type), sample_text, on_pcm))
            except Exception:
                return
            if not buf:
                return
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.close()
            with wave.open(tmp.name, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(bytes(buf))
            self._tts_temp_path = tmp.name
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._play_wav(tmp.name, voice_type))

        threading.Thread(target=worker, daemon=True).start()

    def _play_wav(self, path: str, voice_type: str) -> None:
        if self._playing_voice != voice_type:
            return
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()

    def done(self, result: int) -> None:
        self._stop_preview()
        super().done(result)

    def _stop_preview(self) -> None:
        self._preview_token += 1
        if self._sample.isOpen():
            self._player.setSource(QUrl())
            self._sample.close()
        if self._player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            self._player.stop()
        self._playing_voice = ""
        for row in self._rows:
            row.set_playing(False)

    @Slot(QMediaPlayer.PlaybackState)
    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.StoppedState:
            self._playing_voice = ""
            for row in self._rows:
                row.set_playing(False)

    def closeEvent(self, event) -> None:
        self._stop_preview()
        super().closeEvent(event)


_VOICE_DIALOG_QSS = """
QDialog#voiceDialog {
    background: #07131c;
    border: 1px solid rgba(115, 215, 255, 0.28);
}
QLabel#voiceDialogTitle {
    color: #eef7ff;
    font-size: 20px;
    font-weight: 900;
}
QLabel#voiceDialogSubtitle,
QLabel#voiceSelectedLabel {
    color: #7fb7d5;
    font-size: 12px;
}
QPushButton#voiceCloseButton {
    background: rgba(255, 255, 255, 0.06);
    color: #c9d9e5;
    border: 1px solid rgba(163, 207, 255, 0.16);
    border-radius: 8px;
    min-width: 32px; max-width: 32px;
    min-height: 32px; max-height: 32px;
    padding: 0;
    font-size: 20px;
    font-weight: 900;
}
QPushButton#voiceCloseButton:hover {
    background: rgba(255, 255, 255, 0.12);
}
QLineEdit#voiceSearch {
    background: #050d13;
    color: #eef7ff;
    border: 1px solid rgba(115, 164, 194, 0.35);
    border-radius: 8px;
    padding: 8px 12px;
    min-height: 34px;
    font-size: 13px;
}
QLineEdit#voiceSearch:focus {
    border-color: rgba(94, 231, 162, 0.55);
}
QLabel#voiceFilterLabel {
    color: #7fb7d5;
    font-size: 12px;
    font-weight: 800;
    padding: 0 4px;
}
QPushButton#voiceChip {
    background: #0b1a24;
    color: #9ecbe2;
    border: 1px solid rgba(115, 164, 194, 0.28);
    border-radius: 999px;
    min-height: 26px;
    padding: 0 12px;
    font-size: 12px;
    font-weight: 700;
    min-width: 0px;
}
QPushButton#voiceChip:checked {
    background: rgba(94, 231, 162, 0.18);
    color: #c6ffdf;
    border-color: rgba(94, 231, 162, 0.55);
}
QPushButton#voiceChip:hover:!checked {
    background: rgba(255, 255, 255, 0.07);
}
QScrollArea#voiceScroll {
    background: #061018;
    border-top: 1px solid rgba(115, 164, 194, 0.18);
    border-bottom: 1px solid rgba(115, 164, 194, 0.18);
}
QWidget#voiceListHost {
    background: #061018;
}
QFrame#voiceCard {
    background: #0c1c27;
    border: 1px solid rgba(89, 147, 183, 0.30);
    border-radius: 10px;
}
QFrame#voiceCard:hover {
    border-color: rgba(115, 215, 255, 0.52);
    background: #102431;
}
QFrame#voiceCard[selected="true"] {
    border-color: rgba(94, 231, 162, 0.88);
    background: #10281f;
}
QLabel#voiceRadio {
    min-width: 14px; max-width: 14px;
    min-height: 14px; max-height: 14px;
    border: 2px solid #6497b7;
    border-radius: 7px;
    background: transparent;
}
QLabel#voiceRadio[selected="true"] {
    background: #5ee7a2;
    border-color: #5ee7a2;
}
QLabel#voiceEmoji {
    font-size: 22px;
    min-width: 28px;
}
QLabel#voiceName {
    color: #eef7ff;
    font-size: 15px;
    font-weight: 900;
}
QLabel#voiceMetaSmall {
    color: #9ecbe2;
    font-size: 11px;
}
QLabel#voiceType {
    color: #9dffd5;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 11px;
    font-weight: 800;
}
QLabel#voiceDesc {
    color: #b6d5e8;
    font-size: 12px;
}
QLabel#voiceLangFlags {
    font-size: 14px;
}
QLabel#voiceBadgeS2S {
    color: #03140d;
    background: #5ee7a2;
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 11px;
    font-weight: 900;
}
QPushButton#voicePlayBtn {
    background: rgba(94, 231, 162, 0.12);
    color: #c6ffdf;
    border: 1px solid rgba(94, 231, 162, 0.45);
    border-radius: 8px;
    min-height: 32px;
    padding: 0 14px;
    font-weight: 800;
    font-size: 12px;
    min-width: 76px;
}
QPushButton#voicePlayBtn:hover {
    background: rgba(94, 231, 162, 0.22);
}
QPushButton#voicePlayBtn:disabled {
    background: rgba(255, 255, 255, 0.04);
    color: rgba(198, 255, 223, 0.35);
    border-color: rgba(94, 231, 162, 0.15);
}
QLabel#voiceEmpty {
    color: #7fb7d5;
    border: 1px dashed rgba(115, 164, 194, 0.32);
    border-radius: 8px;
    padding: 28px;
}
QPushButton#voiceSecondaryButton {
    background: #0e1c27;
    color: #eef7ff;
    border: 1px solid rgba(115, 164, 194, 0.3);
    border-radius: 10px;
    min-height: 34px;
    padding: 0 18px;
    font-weight: 800;
}
QPushButton#voiceSecondaryButton:hover {
    background: #122a38;
}
QPushButton#voiceApplyButton {
    background: #5ee7a2;
    color: #03140d;
    border: none;
    border-radius: 10px;
    min-height: 34px;
    padding: 0 22px;
    font-weight: 900;
}
QPushButton#voiceApplyButton:hover {
    background: #6df0b1;
}
"""
