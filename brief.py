"""不用畫面的問卷流程：brief.md → 寫詞 → lyrics.md（你改）→ lyrics.json。

用法：
  python brief.py lyrics projects/<資料夾>                     # 讀 brief.md，寫詞，產出 lyrics.md
  python brief.py lyrics projects/<資料夾> --provider manual   # 產出 prompt.md；AI 回覆存成 reply.txt 再跑一次
  python brief.py approve projects/<資料夾>                    # 你改完 lyrics.md 後，確認存成 lyrics.json
"""
import argparse
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from core.lyrics_engine import build_lyrics_prompt, generate_lyrics, lint_lyrics, parse_lyrics_json
from core.schema import GENRE_MAP, DeliveryConfig, SongBrief, SongLyrics

SECTION = re.compile(r"^##[^\n]*[（(](\w+)[）)][ \t]*\n(.*?)(?=^##[^#]|\Z)", re.M | re.S)
CONFIG_KEYS = ("engines", "voice_mode", "num_candidates", "target_duration_sec")


def read_md_sections(text: str) -> dict[str, str]:
    """`## 任意標題（key）` 下方的文字 → {key: 內容}；HTML 註解視為說明，先去掉。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return {m.group(1): m.group(2).strip() for m in SECTION.finditer(text)}


def brief_from_md(text: str) -> SongBrief:
    s = {k: v for k, v in read_md_sections(text).items() if v}  # 空白欄位交給 pydantic 報缺或用預設值
    if s.get("genre") not in GENRE_MAP:
        raise ValueError(f"曲風「{s.get('genre', '')}」不在清單內，請填其中之一：{'、'.join(GENRE_MAP)}")
    cfg = {k: s.pop(k) for k in CONFIG_KEYS if k in s}
    if "engines" in cfg:
        cfg["engines"] = [e.strip() for e in cfg["engines"].split(",") if e.strip()]
    return SongBrief(**s, delivery_config=DeliveryConfig(**cfg))


def lyrics_to_md(lyr: SongLyrics) -> str:
    return (f"# 審核歌詞（改完執行 python brief.py approve <資料夾>）\n\n"
            f"## 歌名（title）\n{lyr.title}\n\n## Style Prompt（style_prompt）\n{lyr.style_prompt}\n\n"
            f"## BPM（bpm）\n{lyr.bpm}\n\n## 歌詞（lyrics）\n{lyr.lyrics}\n")


def cmd_lyrics(project: Path, provider: str, force: bool) -> None:
    out = project / "lyrics.md"
    if out.exists() and not force:  # 保護你已經改過的歌詞
        raise SystemExit(f"{out} 已存在；要重寫請加 --force")
    brief = brief_from_md((project / "brief.md").read_text(encoding="utf-8"))
    (project / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")

    if provider == "manual":
        reply = project / "reply.txt"
        if not reply.exists():
            (project / "prompt.md").write_text(build_lyrics_prompt(brief), encoding="utf-8")
            print(f"已寫出 {project / 'prompt.md'}：貼給任何 AI，把它回的 JSON 存成 {reply}，再跑一次同樣指令")
            return
        lyr = parse_lyrics_json(reply.read_text(encoding="utf-8"))
    else:
        print(f"▶ 用 {provider} 寫詞中…")
        lyr = generate_lyrics(brief, provider)
    out.write_text(lyrics_to_md(lyr), encoding="utf-8")
    print(f"✔ 已寫出 {out}，修改後執行：python brief.py approve \"{project}\"")


def cmd_approve(project: Path) -> None:
    lyr = SongLyrics.model_validate(read_md_sections((project / "lyrics.md").read_text(encoding="utf-8")))
    brief_file = project / "brief.json"
    brief = SongBrief.model_validate_json(brief_file.read_text(encoding="utf-8")) if brief_file.exists() else None
    if brief is not None:
        warns = lint_lyrics(brief, lyr)
        if warns:
            print("⚠ 歌詞格式檢查提醒（不阻斷存檔，建議視情況微調）：")
            for w in warns:
                print(f"  - {w}")
    (project / "lyrics.json").write_text(lyr.model_dump_json(indent=2), encoding="utf-8")
    print(f"✔ 已存成 lyrics.json，接著執行：python run.py \"{project}\"")
    if brief is not None and "lyria_import" in brief.delivery_config.engines:
        print("Lyria：到 Gemini app「建立音樂」貼上歌名、Style Prompt、歌詞，下載後 python run.py <資料夾> --import-lyria <檔案>")


def main() -> None:
    cfg_file = Path("config.yaml")
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["lyrics", "approve"])
    ap.add_argument("project", type=Path)
    ap.add_argument("--provider", choices=["claude_code", "gemini_cli", "antigravity", "manual"],
                    default=(cfg or {}).get("llm", {}).get("provider", "claude_code"))
    ap.add_argument("--force", action="store_true", help="覆寫已存在的 lyrics.md")
    a = ap.parse_args()
    try:
        cmd_lyrics(a.project, a.provider, a.force) if a.cmd == "lyrics" else cmd_approve(a.project)
    except (ValueError, ValidationError, FileNotFoundError, RuntimeError) as e:
        raise SystemExit(f"✘ {e}")


if __name__ == "__main__":
    main()
