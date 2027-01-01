"""Shared resource selection for Doubao synthesis and interpretation."""

VOICE_RESOURCES = {
    "seed-icl-2.0": "声音复刻 2.0",
    "seed-icl-1.0": "声音复刻 1.0",
    "seed-tts-2.0": "语音合成 2.0",
    "seed-tts-1.0": "语音合成 1.0",
}


def voice_resource(speaker_id: str, selected: str = "") -> str:
    if selected in VOICE_RESOURCES:
        return selected
    # Older libraries only stored a name. The prefix cannot identify the version.
    return "seed-icl-2.0" if speaker_id.startswith("S_") else "seed-tts-2.0"


def voice_error(message: str, resource_id: str) -> str:
    if "resource id is mismatched" not in message.lower():
        return message
    current = VOICE_RESOURCES.get(resource_id, resource_id or "服务默认")
    return (
        f"音色与资源类型不匹配（当前为{current}）。"
        "请在「我的音色」中核对音色 ID、复刻或合成类型及 1.0 / 2.0 版本。"
    )
