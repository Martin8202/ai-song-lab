"""作詞：問卷 brief → 給 LLM 的 prompt → 解析回 SongLyrics。

LLM 走「已訂閱的 CLI」：Claude Code (`claude -p`) 或 Gemini CLI (`gemini -p`)，
不需要 API key。provider=manual 時只產 prompt，你自己貼到任何聊天介面再貼回結果。
"""
import json
import re
import shutil
import subprocess

from core.schema import GENRE_MAP, LANGUAGE_TAG, VOCAL_TAG, SongBrief, SongLyrics

CLI_COMMANDS = {
    "claude_code": ["claude", "-p"],
    "gemini_cli": ["gemini", "-p"],
    "antigravity": ["agy", "-p"],  # shortcut: 未實測輸出格式，第一次跑確認只回 JSON
}


def base_style_prompt(brief: SongBrief) -> str:
    g = GENRE_MAP[brief.genre]
    tags = [g.style_tags_en, VOCAL_TAG[brief.vocal_gender], LANGUAGE_TAG[g.language], f"{g.bpm} BPM", g.keyscale]
    return ", ".join(t for t in tags if t)


def build_lyrics_prompt(brief: SongBrief) -> str:
    g = GENRE_MAP[brief.genre]
    lang = {"zh": "台灣繁體中文", "yue": "粵語（繁體字）", "en": "英文"}[g.language]
    dur = brief.delivery_config.target_duration_sec
    structure = (
        g.structure_hint.format(recipient_name=brief.recipient_name)
        if g.structure_hint
        else (
            f"[intro] 前奏器樂鋪陳 → [verse] 特質與反差 → [pre-chorus] 情緒鋪墊 → "
            f"[chorus] 情感核心與場合 → [verse] 依時間軸寫回憶 → [pre-chorus] → "
            f"[chorus] → [bridge] 心底的話 → [outro] 溫柔點出名字「{brief.recipient_name}」"
        )
    )
    budget_note = (
        f"全曲中文字數建議控制在約 {int(dur * 1.3)}–{int(dur * 1.9)} 字（不含段落標籤與括號和聲，預留呼吸與過門空間）。"
        if g.language in ("zh", "yue")
        else ""
    )
    rule_line_len = g.chars_per_line or "同段對句字數差 ±2 字內，每句字數精煉對稱，好唱不趕拍。"
    rule_brackets = g.lyric_rules or "歌詞內不要加括號註解或編號。"
    return f"""你是專業詞曲製作人。依下列真實故事寫一首約 {dur} 秒的專屬歌曲。

【對象與場合】對象：{brief.recipient_role}（名字：{brief.recipient_name}）；場合：{brief.occasion}
【曲風】{g.genre_zh}，{g.bpm} BPM。編曲方向：{g.arrangement_notes}
【人聲】{brief.vocal_gender}

【故事素材】
1. 特質與反差：{brief.traits_text}
2. 難忘回憶：{brief.memories_text}
3. 心底的話：{brief.heartfelt_message}

【段落】依序使用這些標籤（小寫英文、方括號）：
{structure}

【規則】
1. 歌詞用自然道地的{lang}，不硬湊韻、不用生硬湊字語助詞。
2. {rule_line_len}{budget_note}
3. {rule_brackets}

【輸出】只輸出一個 JSON 物件，不要任何其他文字：
{{"title": "歌名", "style_prompt": "英文逗號分隔 tags，以此為基礎微調：{base_style_prompt(brief)}", "bpm": {g.bpm}, "lyrics": "依【段落】的標籤順序，標籤獨立一行，每句一行，用 \\n 換行"}}
"""


def parse_lyrics_json(text: str) -> SongLyrics:
    """容忍 LLM 在 JSON 外包 ```json 圍欄或前後多話。"""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("LLM 回覆裡找不到 JSON 物件")
    return SongLyrics.model_validate(json.loads(m.group(0)))


_TAG_RE = re.compile(r"^\[\s*([a-zA-Z\-]+)(?:\s+\d+)?\s*\]$")
_BRACKET_RE = re.compile(r"[\(（]([^\)）]*)[\)）]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


RNB_TAGS = {"verse", "chorus", "outro"}


def merge_short_lines(lyrics: str, sep: str = "，") -> str:
    """ACE-Step 遇換行會硬停頓：同段每兩行併成一行（只在送模型前用，不改 lyrics.json）。"""
    out: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        for i in range(0, len(pending), 2):
            out.append(sep.join(pending[i:i + 2]))
        pending.clear()

    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line or _TAG_RE.match(line):
            flush()
            out.append(line)
        else:
            pending.append(line)
    flush()
    return "\n".join(out)


def lint_lyrics(brief: SongBrief, lyr: SongLyrics) -> list[str]:
    """非阻斷式歌詞格式檢查：回傳警告清單（括號中文註解、段落缺漏、單句過長與對偶失衡）。"""
    g = GENRE_MAP[brief.genre]
    warnings: list[str] = []
    seen_tags: set[str] = set()
    cur_section = "開頭"
    section_counts: list[tuple[str, int, int]] = []  # (section, line_no, cjk_len)
    total_cjk = 0
    is_rnb = brief.genre == "R&B 節奏藍調"
    max_line_cjk = 12 if is_rnb else 15
    min_line_cjk = 8 if is_rnb else 0
    blocks: list[list] = []  # R&B 每段行數檢查：[段落標籤, 首行號, 行數]

    for idx, raw_line in enumerate(lyr.lyrics.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m_tag = _TAG_RE.match(line)
        if m_tag:
            tag = m_tag.group(1).lower()
            seen_tags.add(tag)
            cur_section = f"[{tag}]"
            if is_rnb:
                blocks.append([line, idx, 0])
                if tag not in RNB_TAGS:
                    warnings.append(f"第 {idx} 行段落標籤 {line} 不在 R&B 標準結構內（只用 Verse 1/2/3、Chorus、Outro）。")
            continue
        if is_rnb and blocks:
            blocks[-1][2] += 1
        if is_rnb and _BRACKET_RE.search(line):
            warnings.append(f"第 {idx} 行（{cur_section}）含括號：R&B 結構規範不允許任何括號、Ad-libs 或演奏指示。")

        for bm in _BRACKET_RE.finditer(line):
            if _CJK_RE.search(bm.group(1)):
                warnings.append(
                    f"第 {idx} 行（{cur_section}）含中文括號「{bm.group(0)}」："
                    "ACE-Step 會將括號視為背景和聲唱出，請改為英文／氣聲 Ad-libs 或刪除註解。"
                )

        if g.language in ("zh", "yue"):
            no_brackets = _BRACKET_RE.sub("", line)
            cjk_len = len(_CJK_RE.findall(no_brackets))
            if cjk_len > 0:
                total_cjk += cjk_len
                section_counts.append((cur_section, idx, cjk_len))
                if 0 < cjk_len < min_line_cjk:
                    warnings.append(f"第 {idx} 行（{cur_section}）只有 {cjk_len} 個中文字（R&B 規範每行 8–12 字）。")
                if cjk_len > max_line_cjk:
                    warnings.append(
                        f"第 {idx} 行（{cur_section}）有 {cjk_len} 個中文字（建議 ≤ {max_line_cjk} 字），"
                        "開源模型可能咬字跑拍或吞字。"
                    )

    for req in ("verse", "chorus"):
        if req not in seen_tags:
            warnings.append(f"缺少必要段落標籤 [{req}]。")
    if is_rnb:
        for name, first, n in blocks:
            is_outro = name.lower().startswith("[outro")
            if (not is_outro and n != 6) or (is_outro and not 2 <= n <= 4):
                want = "2–4" if is_outro else "6"
                warnings.append(f"第 {first} 行 {name} 有 {n} 行（R&B 規範每段 {want} 行）。")
    m_bpm = re.search(r"(\d+)\s*BPM", lyr.style_prompt, re.I)
    if m_bpm and int(m_bpm.group(1)) != lyr.bpm:
        warnings.append(f"style_prompt 寫 {m_bpm.group(1)} BPM，但 bpm 欄位是 {lyr.bpm}：文字與數值必須一致。")

    if g.language in ("zh", "yue"):
        for (sec_a, line_a, len_a), (sec_b, line_b, len_b) in zip(section_counts, section_counts[1:]):
            if sec_a == sec_b and abs(len_a - len_b) > 3:
                warnings.append(
                    f"{sec_a} 第 {line_a} 行（{len_a} 字）與第 {line_b} 行（{len_b} 字）字數差超過 3 字，旋律對稱性可能不穩。"
                )
        max_total = int(brief.delivery_config.target_duration_sec * 2.1)
        if total_cjk > max_total:
            warnings.append(
                f"全曲中文字數共 {total_cjk} 字，超過 {brief.delivery_config.target_duration_sec} 秒建議上限（約 {max_total} 字），"
                "可能造成整首趕拍。"
            )
        min_total = int(brief.delivery_config.target_duration_sec * 1.0)
        if 0 < total_cjk < min_total:
            warnings.append(
                f"全曲中文字數只有 {total_cjk} 字，{brief.delivery_config.target_duration_sec} 秒太長；"
                f"建議 Duration 改成約 {round(total_cjk / 1.6)} 秒（一段主歌＋副歌約 65 秒）。"
            )

    return warnings


def generate_lyrics(brief: SongBrief, provider: str, timeout: int = 300) -> SongLyrics:
    if provider not in CLI_COMMANDS:
        raise ValueError(f"provider={provider} 不支援自動呼叫；請用 manual 模式貼回結果")
    cmd = CLI_COMMANDS[provider]
    exe = shutil.which(cmd[0])  # Windows 上會解析到 claude.cmd / gemini.cmd
    if not exe:
        raise FileNotFoundError(f"找不到 `{cmd[0]}` 指令，請先安裝並登入對應 CLI")
    out = subprocess.run([exe, *cmd[1:], build_lyrics_prompt(brief)],
                         capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"{cmd[0]} 執行失敗：{out.stderr.strip()[:500]}")
    return parse_lyrics_json(out.stdout)
