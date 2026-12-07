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
    tags = [g.style_tags_en, VOCAL_TAG[brief.vocal_gender], LANGUAGE_TAG[g.language], f"{g.bpm} BPM"]
    return ", ".join(t for t in tags if t)


def build_lyrics_prompt(brief: SongBrief) -> str:
    g = GENRE_MAP[brief.genre]
    lang = {"zh": "台灣繁體中文", "yue": "粵語（繁體字）", "en": "英文"}[g.language]
    return f"""你是專業詞曲製作人。依下列真實故事寫一首約 {brief.delivery_config.target_duration_sec} 秒的專屬歌曲。

【對象與場合】對象：{brief.recipient_role}（名字：{brief.recipient_name}）；場合：{brief.occasion}
【曲風】{g.genre_zh}，{g.bpm} BPM。編曲方向：{g.arrangement_notes}
【人聲】{brief.vocal_gender}

【故事素材】
1. 特質與反差：{brief.traits_text}
2. 難忘回憶：{brief.memories_text}
3. 心底的話：{brief.heartfelt_message}

【段落】依序使用這些標籤（小寫英文、方括號）：
[verse] 特質與反差 → [chorus] 情感核心與場合 → [verse] 依時間軸寫回憶 → [chorus] → [bridge] 心底的話 → [outro] 溫柔點出名字「{brief.recipient_name}」

【規則】
1. 歌詞用自然道地的{lang}，不硬湊韻、不用無意義語助詞。
2. 同段對句字數差 ±2 字內，好唱不趕拍。
3. 歌詞內不要加括號註解或編號。

【輸出】只輸出一個 JSON 物件，不要任何其他文字：
{{"title": "歌名", "style_prompt": "英文逗號分隔 tags，以此為基礎微調：{base_style_prompt(brief)}", "bpm": {g.bpm}, "lyrics": "[verse]\\n第一句\\n..."}}
"""


def parse_lyrics_json(text: str) -> SongLyrics:
    """容忍 LLM 在 JSON 外包 ```json 圍欄或前後多話。"""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("LLM 回覆裡找不到 JSON 物件")
    return SongLyrics.model_validate(json.loads(m.group(0)))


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
