"""不需 GPU 的自我檢查：python -m pytest tests  或  python tests/test_core.py"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

import core.voice_pipeline as voice_pipeline  # noqa: E402
from brief import brief_from_md, lyrics_to_md, read_md_sections  # noqa: E402
from core.lyrics_engine import base_style_prompt, build_lyrics_prompt, parse_lyrics_json  # noqa: E402
from core.music_engine import naive_word_timing  # noqa: E402
from core.schema import GENRE_MAP, SongBrief, SongLyrics  # noqa: E402
from core.voice_pipeline import auto_semitone_shift, mix, pitch_shift  # noqa: E402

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


def test_rnb_tags_and_lyrics_rules():
    rnb = GENRE_MAP["R&B 節奏藍調"]
    tags = [t.strip() for t in rnb.style_tags_en.split(",")]
    assert 4 <= len(tags) <= 8
    for kw in ("Rhodes", "finger snaps", "rimshot", "sub-bass", "R&B vocal runs and ad-libs", "harmonies"):
        assert kw in rnb.style_tags_en, kw

    p_rnb = build_lyrics_prompt(BRIEF)
    for kw in ("[intro]", "[pre-chorus]", "(hmm... oh yeah...)", "7–11 字", "156–228 字"):
        assert kw in p_rnb, kw

    p_other = build_lyrics_prompt(BRIEF.model_copy(update={"genre": "古風 / 國風"}))
    assert "[intro]" in p_other and "[pre-chorus]" in p_other
    assert "不要加括號註解或編號" in p_other
    assert "oh yeah" not in p_other


def _ffprobe_audio(path: Path) -> tuple[int, int, float]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=sample_rate,channels:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    info = json.loads(out)
    st = info["streams"][0]
    return int(st["sample_rate"]), int(st["channels"]), float(info["format"]["duration"])


def test_mix_rnb_polish_aecho_afir_and_off():
    if not shutil.which("ffmpeg"):
        return
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        vocals, inst, ir = d / "vocals.wav", d / "inst.wav", d / "plate_ir.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", "sine=f=440:d=2:r=48000,pan=stereo|c0=c0|c1=c0", str(vocals)], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", "sine=f=220:d=2:r=48000,pan=stereo|c0=c0|c1=c0", str(inst)], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", "anoisesrc=d=0.3:r=48000:a=0.05,afade=t=out:st=0:d=0.3,pan=stereo|c0=c0|c1=c0",
                        str(ir)], check=True)

        out_aecho = mix(vocals, inst, d / "out_aecho.wav", 0.0, -14.0, {"mix_preset": "rnb_polish"})
        out_afir = mix(vocals, inst, d / "out_afir.wav", 0.0, -14.0,
                       {"mix_preset": "rnb_polish", "reverb_ir": str(ir)})
        out_off = mix(vocals, inst, d / "out_off.wav", 0.0, -14.0, {"mix_preset": "off"})

        for out in (out_aecho, out_afir, out_off):
            sr, ch, dur = _ffprobe_audio(out)
            assert sr == 48000 and ch == 2 and abs(dur - 2.0) < 0.15, (out, sr, ch, dur)

        try:
            mix(vocals, inst, d / "bad.wav", 0.0, -14.0,
                {"mix_preset": "rnb_polish", "reverb_ir": str(d / "missing_ir.wav")})
            assert False, "expected FileNotFoundError"
        except FileNotFoundError:
            pass


def test_voice_run_none_vs_enhance_mix():
    if not shutil.which("ffmpeg"):
        return
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        raw, out_dir = d / "ace_step_1.wav", d / "final"
        out_dir.mkdir()
        vocals, inst = d / "v.wav", d / "i.wav"
        for p, freq in ((raw, 330), (vocals, 440), (inst, 220)):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                            "-i", f"sine=f={freq}:d=2:r=48000,pan=stereo|c0=c0|c1=c0", str(p)], check=True)

        calls = 0
        orig_separate = voice_pipeline.separate

        def fake_separate(src, work, model="htdemucs"):
            nonlocal calls
            calls += 1
            return vocals, inst

        voice_pipeline.separate = fake_separate
        try:
            p_none = voice_pipeline.run(raw, out_dir, "none", {"mix_preset": "rnb_polish"}, 0, enhance_mix=False)
            assert p_none.name == "ace_step_1_none.wav" and p_none.exists() and calls == 0

            p_mix = voice_pipeline.run(raw, out_dir, "none", {"mix_preset": "rnb_polish"}, 0, enhance_mix=True)
            assert p_mix.name == "ace_step_1_none_mix.wav" and p_mix.exists() and calls == 1
            assert p_none.exists()
        finally:
            voice_pipeline.separate = orig_separate


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
