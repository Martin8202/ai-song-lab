"""不需 GPU 的自我檢查：python -m pytest tests  或  python tests/test_core.py"""
import argparse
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
import run as run_cli  # noqa: E402
from brief import brief_from_md, lyrics_to_md, read_md_sections  # noqa: E402
from core.exporters import export_all, export_lyria, export_minimax, export_suno  # noqa: E402
from core.lyrics_engine import base_style_prompt, build_lyrics_prompt, lint_lyrics, merge_short_lines, parse_lyrics_json  # noqa: E402
from core.music_engine import build_comfy_prompt, build_minimax_prompt, import_audio, lyria_import, minimax_caption, minimax_lyrics, naive_word_timing, resolve_ace_config  # noqa: E402
from core.schema import BGM_GENRE_MAP, GENRE_MAP, SongBrief, SongLyrics, song_vocal_gender  # noqa: E402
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
    for kw in ("cozy analog mix", "mellow Rhodes electric piano", "warm deep bass", "lush warm harmonies in chorus"):
        assert kw in rnb.style_tags_en, kw
    for bad in ("contemporary", "punchy", "crisp", "clean studio mix", "wind chimes"):
        assert bad not in rnb.style_tags_en, bad

    p_rnb = build_lyrics_prompt(BRIEF)
    for kw in ("[Verse 1]", "[Verse 3]", "[Outro]", "每段固定 6 行", "8–12 個中文字", "單一押韻", "嚴禁任何括號"):
        assert kw in p_rnb, kw
    assert "[intro]" not in p_rnb and "oh yeah" not in p_rnb
    # BPM 與調性同時寫進 style prompt 文字（與數值參數一致）
    assert "70 BPM" in base_style_prompt(BRIEF) and "Eb major" in base_style_prompt(BRIEF)

    p_other = build_lyrics_prompt(BRIEF.model_copy(update={"genre": "古風 / 國風"}))
    assert "[intro]" in p_other and "[pre-chorus]" in p_other
    assert "不要加括號註解或編號" in p_other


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


def test_resolve_ace_config_presets_legacy_and_cli():
    import yaml

    cfg_example = yaml.safe_load((ROOT / "config.example.yaml").read_text(encoding="utf-8"))["engines"]["ace_step"]
    # 1. 預設 draft
    d = resolve_ace_config(cfg_example)
    assert d["quality"] == "draft" and d["steps"] == 8 and d["guidance_scale"] == 1.0 and d["cpu_offload"] is False
    assert isinstance(d["seed"], int)

    # 2. 切到 studio + CLI 覆寫
    args = argparse.Namespace(quality="studio", steps=40, cfg=6.5, ace_shift=2.5, seed=1234, cpu_offload=True)
    merged = run_cli.apply_ace_cli_overrides(cfg_example, args)
    s = resolve_ace_config(merged)
    assert s["quality"] == "studio" and "xl-sft" in s["model_id"]
    assert s["steps"] == 40 and s["guidance_scale"] == 6.5 and s["shift"] == 2.5
    assert s["seed"] == 1234 and s["cpu_offload"] is True

    # 3. 向後相容舊版扁平 config.yaml（無 presets）
    legacy = {"model_id": "ACE-Step/acestep-v15-xl-turbo-diffusers", "steps": 10, "cpu_offload": True}
    ld = resolve_ace_config(legacy)
    assert ld["quality"] == "draft" and ld["steps"] == 10 and ld["cpu_offload"] is True
    # 舊版 config 搭 CLI --quality studio 仍應自動帶入 studio 預設模型與 offload
    ls = resolve_ace_config(run_cli.apply_ace_cli_overrides(
        legacy, argparse.Namespace(quality="studio", steps=None, cfg=None, ace_shift=None, seed=7, cpu_offload=None)
    ))
    assert ls["quality"] == "studio" and "xl-sft" in ls["model_id"] and ls["steps"] == 50 and ls["cpu_offload"] is True

    # 4. 非法參數防呆
    for bad in ({"quality": "ultra"}, {"quality": "draft", "_cli_overrides": {"steps": 0}},
                {"quality": "studio", "_cli_overrides": {"guidance_scale": 0.5}}):
        try:
            resolve_ace_config(bad)
            assert False, bad
        except ValueError:
            pass


def _rnb_block(tag: str, n: int = 6) -> str:
    return f"[{tag}]\n" + "\n".join(["你在海邊笑得很溫柔呀"] * n) + "\n\n"


def test_lint_lyrics_rnb_and_other_genres():
    good_rnb = SongLyrics(
        title="海風", style_prompt="Mandopop R&B ballad, 70 BPM", bpm=70,
        lyrics=(_rnb_block("Verse 1") + _rnb_block("Chorus") + _rnb_block("Verse 2") + _rnb_block("Chorus")
                + _rnb_block("Verse 3") + _rnb_block("Chorus") + _rnb_block("Outro", 2)),
    )
    full_song = BRIEF.model_copy(update={"delivery_config": BRIEF.delivery_config.model_copy(update={"target_duration_sec": 210})})
    assert lint_lyrics(full_song, good_rnb) == []
    assert "太長" in "\n".join(lint_lyrics(full_song, SongLyrics(title="短", style_prompt="x", bpm=70, lyrics=_rnb_block("Verse 1"))))

    bad_rnb = SongLyrics(
        title="失衡", style_prompt="R&B, 84 BPM", bpm=70,
        lyrics=(
            "[intro]\n(hmm... oh yeah...)\n\n"
            "[Verse 1]\n這是一句超級無敵霹靂長而且一定會讓模型吞字的中文歌詞\n短句\n"
        ),
    )
    joined = "\n".join(lint_lyrics(BRIEF, bad_rnb))
    assert "[intro] 不在 R&B 標準結構內" in joined
    assert "含括號" in joined
    assert "建議 ≤ 12 字" in joined
    assert "規範每行 8–12 字" in joined
    assert "有 2 行（R&B 規範每段 6 行）" in joined
    assert "缺少必要段落標籤 [chorus]" in joined
    assert "84 BPM，但 bpm 欄位是 70" in joined

    # 其他曲風（古風）不套用 R&B 結構規範，但仍檢查中文括號與超長句
    gufeng_brief = BRIEF.model_copy(update={"genre": "古風 / 國風", "delivery_config": BRIEF.delivery_config.model_copy(
        update={"target_duration_sec": 30})})  # 40 字只夠 30 秒；設 120 秒會觸發「秒數太長」警告
    ok_gufeng = SongLyrics(
        title="長安",
        style_prompt="Chinese traditional pop",
        bpm=80,
        lyrics="[verse]\n明月照窗前故人未歸來\n清風拂袖間相思滿長安\n\n[chorus]\n山河萬里長唯有君在心\n歲月流轉去此情永不渝\n",
    )
    assert lint_lyrics(gufeng_brief, ok_gufeng) == []


def test_merge_short_lines_pairs_within_section():
    src = "[Verse 1]\n第一句\n第二句\n第三句\n\n[Chorus]\n甲\n乙\n"
    assert merge_short_lines(src) == "[Verse 1]\n第一句，第二句\n第三句\n\n[Chorus]\n甲，乙"


def test_comfy_prompt_keeps_two_cfgs_separate():
    p = build_comfy_prompt("tags", "[Verse 1]\n歌", 7, 70, 65.0, "4", "zh", "Eb major",
                           {"guidance_scale": 5.5, "text_cfg_scale": 2.0, "steps": 50})
    assert p["7"]["inputs"]["cfg"] == 5.5 and p["7"]["inputs"]["steps"] == 50
    assert p["4"]["inputs"]["cfg_scale"] == 2.0 and p["4"]["inputs"]["keyscale"] == "Eb major"
    assert p["4"]["inputs"]["duration"] == p["6"]["inputs"]["seconds"] == 65.0
    assert p["4"]["inputs"]["bpm"] == 70 and p["4"]["inputs"]["language"] == "zh"
    assert resolve_ace_config({"quality": "studio", "seed": 1})["guidance_scale"] == 5.5


def test_minimax_caption_and_prompt():
    lyr = SongLyrics(title="t", style_prompt="Mandopop R&B ballad, cozy analog mix", bpm=70, lyrics="[Verse 1]\n歌")
    cap = minimax_caption(BRIEF, lyr)
    for kw in ("Genre: Mandopop R&B ballad. BPM: 70", "Key: Eb major.", "Vocal Details: Female", "Mandarin Chinese",
               "Arrangement: Mandopop R&B ballad, cozy analog mix.", "Song structure in order: Verse"):
        assert kw in cap, kw
    assert minimax_lyrics("[Verse 1]\n歌\n[Chorus]\n詞\n[Verse 2]") == "[Verse]\n歌\n[Chorus]\n詞\n[Verse]"
    p = build_minimax_prompt(cap, lyr.lyrics, 3, 210.0, {})
    assert p["3"]["inputs"]["max_duration"] == 210.0 and p["5"]["inputs"]["seconds"] == ["3", 1]
    assert p["6"]["inputs"]["steps"] == 30 and p["6"]["inputs"]["cfg"] == 1.7 and p["6"]["inputs"]["seed"] == 3


def test_make_preview_strips_metadata():
    if not shutil.which("ffmpeg"):
        return
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "src.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=440:d=70", "-ac", "2",
                        "-metadata", "title=SECRET", "-metadata", "lyrics-eng=全部歌詞", str(src)], check=True)
        dst = voice_pipeline.make_preview(src, Path(td) / "previews")
        assert len(dst.stem) == 64 and dst.suffix == ".mp3"
        info = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration,bit_rate:format_tags:stream=sample_rate,channels",
             "-of", "json", str(dst)], capture_output=True, text=True, check=True).stdout)
        assert abs(float(info["format"]["duration"]) - 60.0) < 0.01
        assert int(info["streams"][0]["sample_rate"]) == 48000 and int(info["streams"][0]["channels"]) == 2
        assert abs(int(info["format"]["bit_rate"]) - 128000) < 2000
        assert not info["format"].get("tags")
        raw = dst.read_bytes()
        assert not raw.startswith(b"ID3") and b"SECRET" not in raw


def test_bgm_brief_prompt_and_lint():
    md = (ROOT / "docs/bgm_brief_template.md").read_text(encoding="utf-8")
    for key, val in [("scene_text", "深夜寫程式與整理筆記"), ("mood_arc", "前奏舒緩，中段微幅推進，尾聲漸弱")]:
        md = re.sub(rf"(（{key}）\n(?:<!--.*?-->\n)?)", rf"\g<1>{val}", md, flags=re.S)
    b = brief_from_md(md)
    assert b.mode == "instrumental" and b.genre == "Lo-Fi 讀書放鬆" and song_vocal_gender(b) is None
    assert "instrumental" in base_style_prompt(b).lower() and "no vocals" in base_style_prompt(b).lower()
    assert "深夜寫程式" in build_lyrics_prompt(b) and "純背景音樂" in build_lyrics_prompt(b)

    # 歌曲曲風切 instrumental 時也應自動去人聲關鍵字
    b_rnb_bgm = SongBrief(mode="instrumental", genre="R&B 節奏藍調", scene_text="咖啡廳午後")
    sp = base_style_prompt(b_rnb_bgm)
    assert "instrumental" in sp.lower() and "no vocals" in sp.lower() and "Mandarin vocal" not in sp

    # 純配樂 linter：正確設定應無警告；誤留 male vocals 應跳警告
    good = SongLyrics(title="夜讀", style_prompt="lo-fi instrumental, no vocals, 78 BPM", bpm=78, lyrics="[Intro]\n(soft piano)")
    assert lint_lyrics(b, good) == []
    bad = SongLyrics(title="夜讀", style_prompt="lo-fi, male vocals, 90 BPM", bpm=78, lyrics="[Intro]")
    warns = lint_lyrics(b, bad)
    assert len(warns) == 3, warns


def test_exporters_vocal_and_bgm():
    lyr_vocal = SongLyrics(
        title="海邊的約定",
        style_prompt="Mandopop R&B ballad, cozy analog mix, 70 BPM, Eb major",
        bpm=70,
        lyrics="[Verse 1]\n牽起你的手在海邊散步\n\n[Chorus]\n謝謝你一直在我身旁",
    )
    s_v = export_suno(BRIEF, lyr_vocal)
    m_v = export_minimax(BRIEF, lyr_vocal)
    g_v = export_lyria(BRIEF, lyr_vocal)
    assert s_v["title"] == "海邊的約定" and "[Verse 1]" in s_v["lyrics"]
    assert "[Verse]" in m_v["lyrics"] and "[Verse 1]" not in m_v["lyrics"] and "Global Metadata:" in m_v["styles"]
    assert "請幫我用 Lyria 生成一首完整的歌曲" in g_v["prompt"] and "海邊的約定" in g_v["prompt"]

    b_bgm = SongBrief(mode="instrumental", genre="電影感弦樂配樂", scene_text="紀錄片開場", mood_arc="由靜轉澎湃")
    lyr_bgm = SongLyrics(title="啟程", style_prompt="cinematic orchestral score, 72 BPM", bpm=72, lyrics="[Intro]\n(piano)")
    s_b = export_suno(b_bgm, lyr_bgm)
    m_b = export_minimax(b_bgm, lyr_bgm)
    g_b = export_lyria(b_bgm, lyr_bgm)
    assert "instrumental" in s_b["styles"].lower() and s_b["lyrics"] == ""
    assert m_b["lyrics"] == "[Instrumental]" and "Pure instrumental only" in m_b["styles"]
    assert "純背景音樂" in g_b["prompt"]

    with tempfile.TemporaryDirectory() as td:
        written = export_all(BRIEF, lyr_vocal, Path(td) / "export")
        assert set(written) == {"suno", "minimax", "lyria"}
        for p in written.values():
            assert p.exists() and len(p.read_text(encoding="utf-8")) > 20


def test_import_audio_generic_and_lyria_alias():
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "demo.mp3"
        src.write_bytes(b"fake-mp3")
        out_dir = Path(td) / "raw"
        out_dir.mkdir()
        p1 = import_audio(src, out_dir, label="suno")[0]
        p2 = import_audio(src, out_dir, label="suno")[0]
        p3 = lyria_import(src, out_dir)[0]
        assert p1.name == "suno_1.mp3" and p2.name == "suno_2.mp3" and p3.name == "lyria_1.mp3"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
