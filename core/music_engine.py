"""作曲：lyrics.json → raw/<engine>_<n>.wav。三個引擎各一個函式，互不相依。"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

from core.schema import GENRE_MAP, SongBrief, SongLyrics


def ace_step(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict) -> list[Path]:
    """ACE-Step 1.5，透過 diffusers 的官方 pipeline 在本機跑（MIT 授權）。"""
    import soundfile as sf
    import torch
    from diffusers import AceStepPipeline

    g = GENRE_MAP[brief.genre]
    pipe = AceStepPipeline.from_pretrained(cfg["model_id"], torch_dtype=torch.bfloat16)
    pipe.vae.enable_tiling()  # 長歌 VAE 解碼分段做；不開時 120 秒就吃滿 16GB 顯存（diffusers 0.43 預設沒開）
    if cfg.get("cpu_offload", False):
        pipe.enable_model_cpu_offload()  # 省顯存但整套模型常駐系統 RAM（約 10.5 GB）
    else:
        pipe.to("cuda")  # XL 整套約 10.5 GB，16GB 顯卡放得下；長歌顯存不足時改開 cpu_offload
    # shortcut: 粵語先用 zh 代碼，確認 ACE-Step 是否有 yue 代碼後再改
    lang = {"zh": "zh", "yue": "zh", "en": "en"}[g.language]
    paths = []
    for i in range(brief.delivery_config.num_candidates):
        audio = pipe(
            prompt=lyr.style_prompt, lyrics=lyr.lyrics, vocal_language=lang,
            audio_duration=float(brief.delivery_config.target_duration_sec),
            bpm=lyr.bpm, timesignature=g.time_signature, keyscale=g.keyscale,
            num_inference_steps=cfg.get("steps", 8),
            generator=torch.Generator("cpu").manual_seed(i),
        ).audios
        p = out_dir / f"ace_step_{i + 1}.wav"
        sf.write(p, audio[0].T.cpu().float().numpy(), pipe.sample_rate)
        paths.append(p)
    return paths


def naive_word_timing(lyrics: str, duration: float, lang: str, intro: float = 8.0) -> list[dict]:
    """JAM 要逐字時間戳。這裡把字平均攤在 intro 之後。
    shortcut: 平均分配不貼合旋律，效果差再改成先用 ACE-Step 產 LRC 對齊。"""
    words = []
    for line in lyrics.splitlines():
        line = line.strip()
        if not line or line.startswith("["):
            continue
        words += line.split() if lang == "en" else [c for c in line if not c.isspace()]
    if not words:
        return []
    step = (duration - intro - 4.0) / len(words)
    return [{"start": round(intro + i * step, 2), "end": round(intro + (i + 1) * step, 2), "word": w}
            for i, w in enumerate(words)]


def jam(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict) -> list[Path]:
    """JAM（新加坡 SUTD）。需先 clone declare-lab/jamify 並 bash install.sh。
    授權：僅限非商業／娛樂用途。官方未說明中文支援，屬實驗性質。"""
    repo = Path(cfg["repo_dir"]).expanduser()
    ref = Path(cfg["reference_audio"]).expanduser()
    if not repo.exists() or not ref.exists():
        raise FileNotFoundError("請在 config.yaml 設定 jam.repo_dir 與 jam.reference_audio（一段想要的曲風參考音）")
    duration = float(min(brief.delivery_config.target_duration_sec, 230))  # JAM 上限 3:50
    work = out_dir / "jam_input"
    work.mkdir(exist_ok=True)
    lrc = work / "lyrics.json"
    lrc.write_text(json.dumps(naive_word_timing(lyr.lyrics, duration, GENRE_MAP[brief.genre].language),
                              ensure_ascii=False), encoding="utf-8")
    (work / "prompt.txt").write_text(lyr.style_prompt, encoding="utf-8")
    entry = [{"id": brief.project_id, "audio_path": str(ref.resolve()), "lrc_path": str(lrc.resolve()),
              "duration": duration, "prompt_path": str((work / "prompt.txt").resolve())}]
    # shortcut: 直接覆寫 jamify 的 inputs/input.json（官方預設輸入位置）；確認 config 覆寫參數後改傳路徑
    (repo / "inputs" / "input.json").write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
    before = set((repo / "outputs").rglob("*.wav")) if (repo / "outputs").exists() else set()
    subprocess.run([str(Path(cfg.get("python", sys.executable)).expanduser()), "inference.py"], cwd=repo, check=True)
    new = sorted(set((repo / "outputs").rglob("*.wav")) - before, key=lambda p: p.stat().st_mtime)
    if not new:
        raise RuntimeError("JAM 跑完但 outputs/ 沒有新的 wav")
    dst = out_dir / "jam_1.wav"
    shutil.copy(new[-1], dst)
    return [dst]


def lyria_import(src: Path, out_dir: Path) -> list[Path]:
    """Gemini app 產的歌（Lyria）手動下載後匯入。Lyria 不開源，只能走 App 或付費 API。"""
    src = Path(src).expanduser()
    if not src.exists():
        raise FileNotFoundError(src)
    n = len(list(out_dir.glob("lyria_*"))) + 1
    dst = out_dir / f"lyria_{n}{src.suffix.lower()}"
    shutil.copy(src, dst)
    return [dst]
