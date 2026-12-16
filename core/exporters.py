"""閉源音樂平台格式轉譯器（零 GPU 依賴）：lyrics.json → Suno / MiniMax / Lyria 專屬貼上包。"""
import re
from pathlib import Path
from typing import Iterable

from core.schema import SongBrief, SongLyrics, get_genre_profile

EXPORT_TARGETS = ("suno", "minimax", "lyria")


def strip_section_numbers(lyrics: str) -> str:
    """MiniMax 段落標籤不帶編號（[Verse 1] → [Verse]）。"""
    return re.sub(r"^\[([A-Za-z-]+)\s*\d+\]\s*$", r"[\1]", lyrics, flags=re.MULTILINE)


def export_suno(brief: SongBrief, lyr: SongLyrics) -> dict[str, str]:
    """轉譯為 Suno Custom 模式格式。"""
    is_bgm = brief.mode == "instrumental"
    styles = lyr.style_prompt.strip()
    if is_bgm and "instrumental" not in styles.lower():
        styles = f"instrumental, no vocals, {styles}"

    lyrics_out = "" if is_bgm else lyr.lyrics.strip()
    mode_hint = (
        "進入 Suno Create → 打開 **Custom** 與 **Instrumental** 開關；貼上 Title 與 Styles（Lyrics 留空即可）。"
        if is_bgm
        else "進入 Suno Create → 打開 **Custom** 開關（關閉 Instrumental）；依序貼上 Title、Styles 與 Lyrics。"
    )
    md_parts = [
        f"# Suno Custom 匯出包 — {lyr.title}\n",
        f"> 操作提示：{mode_hint}\n",
        "## Title\n```text",
        lyr.title.strip(),
        "```\n",
        "## Styles\n```text",
        styles,
        "```\n",
    ]
    if is_bgm:
        md_parts += [
            "## 參考段落結構（Instrumental 模式不需貼入 Lyrics，僅供參考）\n```text",
            lyr.lyrics.strip() or "[Instrumental]",
            "```\n",
        ]
    else:
        md_parts += [
            "## Lyrics\n```text",
            lyrics_out,
            "```\n",
        ]
    return {
        "target": "suno",
        "title": lyr.title.strip(),
        "styles": styles,
        "lyrics": lyrics_out,
        "mode_hint": mode_hint,
        "markdown": "\n".join(md_parts),
    }


def export_minimax(brief: SongBrief, lyr: SongLyrics) -> dict[str, str]:
    """轉譯為 MiniMax Music（網頁版 / API / 本機 ComfyUI 共用）三段式 Caption 與無編號標籤。"""
    g = get_genre_profile(brief.genre)
    genre = g.style_tags_en.split(",")[0].strip()
    key = f" Key: {g.keyscale}." if g.keyscale else ""
    dur = brief.delivery_config.target_duration_sec

    if brief.mode == "instrumental":
        scene = brief.scene_text or brief.occasion or "background score"
        mood = brief.mood_arc or "smooth progression with gentle resolution"
        caption = (
            f"Global Metadata: Genre: {genre}. BPM: {lyr.bpm}.{key} "
            f"Full-length instrumental track of about {dur // 60} minutes {dur % 60} seconds. "
            f"Scene: {scene}. Mood arc: {mood}.\n\n"
            "Vocal Details: Pure instrumental only, no vocals, no singing, no spoken words.\n\n"
            f"Arrangement: {lyr.style_prompt.strip()}."
        )
        lyrics_clean = "[Instrumental]"
    else:
        vocal = {"男聲": "Male", "女聲": "Female"}.get(brief.vocal_gender, "Lead")
        lang = {"zh": "Mandarin Chinese", "yue": "Cantonese", "en": "English"}[g.language]
        lyrics_clean = strip_section_numbers(lyr.lyrics).strip()
        sections = re.findall(r"^\[([^\]]+)\]\s*$", lyrics_clean, flags=re.MULTILINE)
        sec_str = f" Song structure in order: {' - '.join(sections)}." if sections else ""
        caption = (
            f"Global Metadata: Genre: {genre}. BPM: {lyr.bpm}.{key} "
            f"Full-length song of about {dur // 60} minutes {dur % 60} seconds. "
            "Building naturally into each chorus and resolving softly at the end.\n\n"
            f"Vocal Details: {vocal} lead vocal singing in {lang} with clear diction, intimate close-mic, "
            "natural phrasing. Sing every lyric line in order; do not skip or shorten any section.\n\n"
            f"Arrangement: {lyr.style_prompt.strip()}.{sec_str}"
        )

    mode_hint = "貼到 MiniMax Music（海螺／官方 API）的 Style/Prompt 與 Lyrics 欄位；段落標籤已自動移除編號。"
    md = "\n".join([
        f"# MiniMax Music 匯出包 — {lyr.title}\n",
        f"> 操作提示：{mode_hint}\n",
        "## Style / Caption\n```text",
        caption,
        "```\n",
        "## Lyrics\n```text",
        lyrics_clean,
        "```\n",
    ])
    return {
        "target": "minimax",
        "title": lyr.title.strip(),
        "styles": caption,
        "lyrics": lyrics_clean,
        "mode_hint": mode_hint,
        "markdown": md,
    }


def export_lyria(brief: SongBrief, lyr: SongLyrics) -> dict[str, str]:
    """轉譯為 Google Gemini App（Lyria）一段式完整指令。"""
    dur = brief.delivery_config.target_duration_sec
    if brief.mode == "instrumental":
        prompt = (
            f"請幫我用 Lyria 生成一首約 {dur} 秒的純背景音樂（純器樂、不要有任何人聲或歌聲），"
            "嚴格依照以下風格與段落演進製作：\n\n"
            f"【曲名】{lyr.title.strip()}\n"
            f"【曲風與編曲風格】\n{lyr.style_prompt.strip()}\n\n"
            f"【段落演進參考】\n{lyr.lyrics.strip() or '[Instrumental]'}"
        )
    else:
        prompt = (
            "請幫我用 Lyria 生成一首完整的歌曲，嚴格依照以下的曲風與歌詞演唱，不要修改或省略段落。\n\n"
            f"【曲名】{lyr.title.strip()}\n"
            f"【曲風與編曲風格】\n{lyr.style_prompt.strip()}\n\n"
            f"【歌詞】\n{lyr.lyrics.strip()}"
        )

    notes = []
    if dur > 180:
        notes.append(f"目標長度 {dur} 秒偏長，若 Lyria 單次生成唱不完，可先刪減一段重複副歌再試。")
    mode_hint = "整段複製貼到 Gemini App／網頁版生成；下載後可用 `python run.py <專案> --import-audio <檔案>` 匯入後製。"
    if notes:
        mode_hint += "（提醒：" + " ".join(notes) + "）"

    md = "\n".join([
        f"# Gemini Lyria 匯出包 — {lyr.title}\n",
        f"> 操作提示：{mode_hint}\n",
        "## 完整貼上指令\n```text",
        prompt,
        "```\n",
    ])
    return {
        "target": "lyria",
        "title": lyr.title.strip(),
        "styles": lyr.style_prompt.strip(),
        "lyrics": lyr.lyrics.strip(),
        "prompt": prompt,
        "mode_hint": mode_hint,
        "markdown": md,
    }


_EXPORTERS = {
    "suno": export_suno,
    "minimax": export_minimax,
    "lyria": export_lyria,
}


def export_all(
    brief: SongBrief,
    lyr: SongLyrics,
    out_dir: Path,
    targets: Iterable[str] = EXPORT_TARGETS,
) -> dict[str, Path]:
    """將指定閉源平台的貼上包寫入 out_dir（如 projects/<id>/export/）。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for t in targets:
        if t not in _EXPORTERS:
            raise ValueError(f"不支援的匯出目標：{t}（可選：{', '.join(EXPORT_TARGETS)}）")
        data = _EXPORTERS[t](brief, lyr)
        p = out_dir / f"{t}.md"
        p.write_text(data["markdown"], encoding="utf-8")
        written[t] = p
    return written
