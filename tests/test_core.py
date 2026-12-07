"""不需 GPU 的自我檢查：python -m pytest tests  或  python tests/test_core.py"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from brief import brief_from_md, lyrics_to_md, read_md_sections  # noqa: E402
from core.lyrics_engine import base_style_prompt, build_lyrics_prompt, parse_lyrics_json  # noqa: E402
from core.music_engine import naive_word_timing  # noqa: E402
from core.schema import GENRE_MAP, SongBrief, SongLyrics  # noqa: E402
from core.voice_pipeline import auto_semitone_shift, pitch_shift  # noqa: E402

BRIEF = SongBrief(recipient_role="老婆 / 妻子", recipient_name="小美", occasion="紀念日", genre="R&B 節奏藍調",
                  vocal_gender="女聲", traits_text="外剛內柔", memories_text="一起看海", heartfelt_message="謝謝你")


def test_every_questionnaire_genre_has_profile():
    spec = json.loads((ROOT / "docs/questionnaire_spec.json").read_text(encoding="utf-8"))
    assert set(spec["steps"][3]["genre_options"]) == set(GENRE_MAP)


def test_style_tags_stay_short():
    for g in GENRE_MAP.values():
        assert 4 <= len(g.style_tags_en.split(",")) <= 8, g.genre_zh


def test_prompt_contains_story_and_tags():
    p = build_lyrics_prompt(BRIEF)
    assert "小美" in p and "一起看海" in p
    assert "female vocals" in base_style_prompt(BRIEF) and "Mandarin" in base_style_prompt(BRIEF)


def test_parse_tolerates_code_fence():
    reply = '好的！\n```json\n{"title":"海","style_prompt":"R&B","bpm":84,"lyrics":"[verse]\\n你好"}\n```'
    assert parse_lyrics_json(reply).bpm == 84


def test_brief_md_template_fills_into_brief():
    md = (ROOT / "docs/brief_template.md").read_text(encoding="utf-8")
    for key, val in [("recipient_name", "小美"), ("traits_text", "外剛內柔"),
                     ("memories_text", "- 一起看海\n- 第一次露營"), ("heartfelt_message", "謝謝你")]:
        md = re.sub(rf"(（{key}）\n(?:<!--.*?-->\n)?)", rf"\g<1>{val}", md, flags=re.S)
    b = brief_from_md(md.replace("ace_step\n", "ace_step, jam\n"))
    assert b.recipient_name == "小美" and b.genre == "華語抒情（情歌）" and "第一次露營" in b.memories_text
    assert b.delivery_config.engines == ["ace_step", "jam"] and b.delivery_config.target_duration_sec == 120


def test_brief_md_reports_missing_and_bad_genre():
    for bad in ["## 曲風（genre）\n不存在的曲風\n", "## 曲風（genre）\n爵士\n"]:  # 第二個缺名字等必填欄位
        try:
            brief_from_md(bad)
            assert False, bad
        except (ValueError, ValidationError):
            pass


def test_lyrics_md_roundtrip():
    lyr = SongLyrics(title="海", style_prompt="R&B, female vocals", bpm=84, lyrics="[verse]\n你好\n\n[chorus]\n愛你")
    assert SongLyrics.model_validate(read_md_sections(lyrics_to_md(lyr))) == lyr


def test_auto_shift():
    assert auto_semitone_shift("female", "male") == -12
    assert auto_semitone_shift("male", "male") == 0
    assert auto_semitone_shift(None, "male") == 0


def test_naive_timing_skips_tags_and_is_monotonic():
    t = naive_word_timing("[verse]\n你好世界\n[chorus]\n愛你", 60, "zh")
    assert [w["word"] for w in t] == list("你好世界愛你")
    assert all(a["end"] <= b["start"] + 1e-9 for a, b in zip(t, t[1:])) and t[-1]["end"] <= 60


def test_pitch_shift_keeps_duration(tmp_path=None):
    if not shutil.which("ffmpeg"):
        return
    tmp = Path(tmp_path or ROOT / "projects" / "_test")
    tmp.mkdir(parents=True, exist_ok=True)
    src = tmp / "tone.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=440:d=3", str(src)], check=True)
    dst = pitch_shift(src, tmp / "shifted.wav", 2)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(dst)], capture_output=True, text=True).stdout)
    assert abs(dur - 3.0) < 0.1
    shutil.rmtree(tmp, ignore_errors=True) if tmp_path is None else None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
