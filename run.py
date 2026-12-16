"""生成與換聲 CLI（GPU 重活不放在 Streamlit 裡）。

用法：
  python run.py projects/<專案資料夾>                         # 依 brief.json 設定的引擎與換聲模式
  python run.py projects/<專案> --engines ace_step jam --voice seed_vc
  python run.py projects/<專案> --import-audio ~/Downloads/suno.mp3 --import-label suno --voice seed_vc
  python run.py projects/<專案> --import-lyria ~/Downloads/song.mp3 --voice none
  python run.py projects/<專案> --voice-only                  # 不重新作曲，只對 raw/ 既有檔案換聲
  python run.py projects/<專案> --voice-only --voice none --enhance-mix  # 原唱經 Demucs 拆軌精修混音
  python run.py projects/<專案> --engines comfyui_ace           # studio：送本機 ComfyUI 跑 XL SFT（含 4B LM）
  python run.py projects/<專案> --engines comfyui_minimax       # 本機 ComfyUI 跑 MiniMax Music 3
  python run.py projects/<專案> --voice-only --voice none --preview  # 另切 60 秒試聽 MP3（剝除 metadata）
"""
import argparse
from datetime import datetime
from pathlib import Path

import yaml

from core import music_engine, voice_pipeline
from core.schema import SongBrief, SongLyrics, song_vocal_gender


def apply_ace_cli_overrides(ace_cfg: dict, args: argparse.Namespace) -> dict:
    """將 run.py 的 ACE-Step CLI 覆寫參數合併進引擎設定（不修改原 dict）。"""
    out = dict(ace_cfg)
    if args.quality is not None:
        out["quality"] = args.quality
    overrides = {
        k: v
        for k, v in {
            "steps": args.steps,
            "guidance_scale": args.cfg,
            "shift": args.ace_shift,
            "seed": args.seed,
            "cpu_offload": args.cpu_offload,
        }.items()
        if v is not None
    }
    if overrides:
        out["_cli_overrides"] = overrides
    if getattr(args, "merge_lines", False):
        out["merge_lines"] = True
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project", type=Path)
    ap.add_argument("--engines", nargs="*", choices=["ace_step", "comfyui_ace", "comfyui_minimax", "jam"])
    ap.add_argument("--quality", choices=["draft", "studio"], help="ACE-Step 品質模式（draft=turbo 8步 / studio=sft 50步）")
    ap.add_argument("--steps", type=int, help="覆寫 ACE-Step 推論步數")
    ap.add_argument("--cfg", type=float, help="覆寫 ACE-Step guidance_scale（非 turbo 模型生效）")
    ap.add_argument("--ace-shift", type=float, help="覆寫 ACE-Step timestep shift（預設 3.0）")
    ap.add_argument("--seed", type=int, help="覆寫 ACE-Step 隨機種子起點（未填則隨機）")
    ap.add_argument("--cpu-offload", action=argparse.BooleanOptionalAction, default=None,
                    help="覆寫 ACE-Step cpu_offload（--cpu-offload / --no-cpu-offload）")
    ap.add_argument("--import-audio", type=Path, help="匯入外部閉源模型（Suno / MiniMax / Lyria 等）下載的音檔（不跑本機作曲）")
    ap.add_argument("--import-label", default="closed", help="搭配 --import-audio 的來源標籤（例：suno、minimax、lyria）")
    ap.add_argument("--import-lyria", type=Path, help="（向後相容）Gemini app 下載的 Lyria 音檔")
    ap.add_argument("--voice", choices=["none", "seed_vc", "rvc"])
    ap.add_argument("--shift", type=int, help="手動指定移調半音數（預設依男女聲自動判斷）")
    ap.add_argument("--voice-only", action="store_true")
    ap.add_argument("--enhance-mix", action="store_true", help="voice=none 時也經 Demucs 拆軌套用精修混音（輸出 *_none_mix.wav）")
    ap.add_argument("--mix-preset", choices=["off", "rnb_polish"], help="覆寫混音預設組（off 或 rnb_polish）")
    ap.add_argument("--merge-lines", action="store_true", help="送模型前同段每兩行併成一行（A/B 測試 ACE-Step 換行硬停頓）")
    ap.add_argument("--preview", action="store_true", help="另切 60 秒試聽 MP3 到 previews/（剝除所有 metadata）")
    ap.add_argument("--config", type=Path, default=Path("config.yaml"))
    a = ap.parse_args()

    cfg = yaml.safe_load(a.config.read_text(encoding="utf-8"))
    brief = SongBrief.model_validate_json((a.project / "brief.json").read_text(encoding="utf-8"))
    lyrics_file = a.project / "lyrics.json"
    if not lyrics_file.exists():
        raise SystemExit("找不到 lyrics.json：請先改好 lyrics.md 再執行 python brief.py approve <資料夾>")
    lyr = SongLyrics.model_validate_json(lyrics_file.read_text(encoding="utf-8"))

    raw_dir, final_dir = a.project / "raw", a.project / "final"
    raw_dir.mkdir(exist_ok=True)
    final_dir.mkdir(exist_ok=True)

    raws: list[Path] = []
    if a.voice_only:
        raws = sorted(p for p in raw_dir.iterdir() if p.suffix.lower() in {".wav", ".mp3", ".m4a", ".flac"})
    else:
        if a.import_audio:
            raws += music_engine.import_audio(a.import_audio, raw_dir, label=a.import_label)
        if a.import_lyria:
            raws += music_engine.lyria_import(a.import_lyria, raw_dir)
        # 若只指定 --import-audio 且未額外指定 --engines，則不重複跑本機作曲
        run_local = a.engines is not None or not a.import_audio
        if run_local:
            engines = a.engines if a.engines is not None else [e for e in brief.delivery_config.engines if e != "lyria_import"]
            for e in engines:
                print(f"▶ 作曲：{e}")
                eng_cfg = apply_ace_cli_overrides(cfg["engines"].get(e, {}), a) if e in ("ace_step", "comfyui_ace", "comfyui_minimax") else cfg["engines"][e]
                raws += getattr(music_engine, e)(brief, lyr, raw_dir, eng_cfg)
    if not raws:
        raise SystemExit("沒有任何原始音檔可處理")

    mode = a.voice or brief.delivery_config.voice_mode
    shift = a.shift if a.shift is not None else auto_shift(brief, cfg)
    voice_cfg = dict(cfg["voice"])
    if a.mix_preset is not None:
        voice_cfg["mix_preset"] = a.mix_preset
    enhance_mix = True if a.enhance_mix else bool(voice_cfg.get("mix_enhance_on_none", False))
    mix_tag = voice_cfg.get("mix_preset", "rnb_polish") if (mode != "none" or enhance_mix) else "loudnorm"
    finals = []
    for r in raws:
        print(f"▶ 後製：{r.name}（換聲={mode}，移調={shift}，混音={mix_tag}）")
        finals.append(voice_pipeline.run(r, final_dir, mode, voice_cfg, shift, enhance_mix=enhance_mix))

    if a.preview:
        for f in finals:
            print(f"▶ 試聽切片：{f.name} → {voice_pipeline.make_preview(f, a.project / 'previews').name}")
    append_compare(a.project / "compare.md", finals)
    print("✔ 完成，請到 compare.md 打分數：")
    for f in finals:
        print("  ", f)


def auto_shift(brief: SongBrief, cfg: dict) -> int:
    return voice_pipeline.auto_semitone_shift(song_vocal_gender(brief), cfg["voice"].get("my_gender", "male"))


def append_compare(path: Path, finals: list[Path]) -> None:
    if not path.exists():
        path.write_text("# 盲聽比較表（1–5 分；對照組＝原網站試聽版）\n\n"
                        "| 時間 | 檔案 | 人聲自然 | 咬字清楚 | 編曲好聽 | 像不像你 | 備註 |\n"
                        "|---|---|---|---|---|---|---|\n", encoding="utf-8")
    now = datetime.now().strftime("%m-%d %H:%M")
    with path.open("a", encoding="utf-8") as f:
        for p in finals:
            f.write(f"| {now} | {p.name} |  |  |  |  |  |\n")


if __name__ == "__main__":
    main()
