"""不用畫面的問卷流程：brief.md → 寫詞/BGM規劃 → lyrics.md（你改）→ lyrics.json → export 閉源貼上包。

用法：
  python brief.py lyrics projects/<資料夾>                     # 讀 brief.md，寫詞或純配樂規劃，產出 lyrics.md
  python brief.py lyrics projects/<資料夾> --provider manual   # 產出 prompt.md；AI 回覆存成 reply.txt 再跑一次
  python brief.py approve projects/<資料夾>                    # 改完 lyrics.md 後確認存成 lyrics.json（並產出 export/）
  python brief.py export projects/<資料夾>                     # 匯出 Suno / MiniMax / Lyria 專屬貼上包到 export/
"""
import argparse
import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from core.exporters import EXPORT_TARGETS, export_all
from core.lyrics_engine import build_lyrics_prompt, generate_lyrics, lint_lyrics, parse_lyrics_json
from core.schema import ALL_GENRES, DeliveryConfig, SongBrief, SongLyrics

SECTION = re.compile(r"^##[^\n]*[（(](\w+)[）)][ \t]*\n(.*?)(?=^##[^#]|\Z)", re.M | re.S)
CONFIG_KEYS = ("engines", "voice_mode", "num_candidates", "target_duration_sec")


def read_md_sections(text: str) -> dict[str, str]:
    """`## 任意標題（key）` 下方的文字 → {key: 內容}；HTML 註解視為說明，先去掉。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return {m.group(1): m.group(2).strip() for m in SECTION.finditer(text)}


def brief_from_md(text: str) -> SongBrief:
    s = {k: v for k, v in read_md_sections(text).items() if v}  # 空白欄位交給 pydantic 報缺或用預設值
    if s.get("genre") not in ALL_GENRES:
        raise ValueError(f"曲風「{s.get('genre', '')}」不在清單內，請填其中之一：{'、'.join(ALL_GENRES)}")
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
    print(f"✔ 已存成 lyrics.json")
    if brief is not None:
        written = export_all(brief, lyr, project / "export")
        print(f"✔ 已產出閉源貼上包：{', '.join(p.name for p in written.values())}（位於 {project / 'export'}）")
    print(f"  → 閉源生成：直接複製 export/ 內的提示詞貼到 Suno / MiniMax / Lyria")
    print(f"  → 本機生成：執行 python run.py \"{project}\"")


def cmd_export(project: Path, targets: list[str]) -> None:
    brief = SongBrief.model_validate_json((project / "brief.json").read_text(encoding="utf-8"))
    lyr = SongLyrics.model_validate_json((project / "lyrics.json").read_text(encoding="utf-8"))
    written = export_all(brief, lyr, project / "export", targets=targets)
    print(f"✔ 已匯出 {len(written)} 份閉源提示詞包到 {project / 'export'}：")
    for name, path in written.items():
        print(f"  - {name}: {path}")


def main() -> None:
    cfg_file = Path("config.yaml")
    cfg = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["lyrics", "approve", "export"])
    ap.add_argument("project", type=Path)
    ap.add_argument("--provider", choices=["claude_code", "gemini_cli", "antigravity", "manual"],
                    default=(cfg or {}).get("llm", {}).get("provider", "claude_code"))
    ap.add_argument("--targets", nargs="+", choices=list(EXPORT_TARGETS), default=list(EXPORT_TARGETS),
                    help="export 指令的目標平台（預設全部：suno minimax lyria）")
    ap.add_argument("--force", action="store_true", help="覆寫已存在的 lyrics.md")
    a = ap.parse_args()
    try:
        if a.cmd == "lyrics":
            cmd_lyrics(a.project, a.provider, a.force)
        elif a.cmd == "approve":
            cmd_approve(a.project)
        else:
            cmd_export(a.project, a.targets)
    except (ValueError, ValidationError, FileNotFoundError, RuntimeError) as e:
        raise SystemExit(f"✘ {e}")


if __name__ == "__main__":
    main()
