"""換聲（選配）：Demucs 拆軌 → Seed-VC 或 RVC 換成你的聲音 → FFmpeg 混音 + -14 LUFS。
voice_mode=none 時只做響度標準化，保留模型原唱。"""
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


def auto_semitone_shift(song_gender: Optional[str], my_gender: str) -> int:
    """原唱與你同性別不移調；跨性別移一個八度（伴奏不用跟著移，八度音和聲相容）。"""
    if song_gender is None or song_gender == my_gender:
        return 0
    return -12 if my_gender == "male" else 12


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def separate(src: Path, work: Path, model: str = "htdemucs") -> tuple[Path, Path]:
    subprocess.run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", model, "-o", str(work), str(src)],
                   check=True)
    stem_dir = work / model / src.stem
    return stem_dir / "vocals.wav", stem_dir / "no_vocals.wav"


def _newest_wav(folder: Path, before: set) -> Path:
    new = sorted(set(folder.rglob("*.wav")) - before, key=lambda p: p.stat().st_mtime)
    if not new:
        raise RuntimeError(f"{folder} 沒有產出新的 wav")
    return new[-1]


def seed_vc(vocals: Path, work: Path, cfg: dict, shift: int) -> Path:
    """零樣本換聲：只要 voice.reference_audio 一段 1–30 秒的你的聲音。"""
    repo, ref = Path(cfg["repo_dir"]).expanduser(), Path(cfg["reference_audio"]).expanduser()
    out = work / "seed_vc"
    out.mkdir(exist_ok=True)
    before = set(out.rglob("*.wav"))
    subprocess.run([str(Path(cfg.get("python", sys.executable)).expanduser()), "inference.py",
                    "--source", str(vocals.resolve()), "--target", str(ref.resolve()), "--output", str(out.resolve()),
                    "--diffusion-steps", str(cfg.get("diffusion_steps", 40)), "--length-adjust", "1.0",
                    "--inference-cfg-rate", "0.7", "--f0-condition", "True", "--auto-f0-adjust", "False",
                    "--semi-tone-shift", str(shift), "--fp16", "True"], cwd=repo, check=True)
    return _newest_wav(out, before)  # Seed-VC 未固定輸出檔名，抓最新的


def rvc(vocals: Path, work: Path, cfg: dict, shift: int) -> Path:
    """Applio (RVC) 推論，需要先訓練好 .pth / .index。
    shortcut: 參數名依 Applio core.py infer 撰寫，安裝後用 `python core.py infer -h` 核對一次。"""
    repo = Path(cfg["applio_dir"]).expanduser()
    out = work / "rvc_vocals.wav"
    subprocess.run([str(Path(cfg.get("python", sys.executable)).expanduser()), "core.py", "infer",
                    "--input_path", str(vocals.resolve()), "--output_path", str(out.resolve()),
                    "--pth_path", str(Path(cfg["pth"]).expanduser().resolve()),
                    "--index_path", str(Path(cfg["index"]).expanduser().resolve()),
                    "--pitch", str(shift), "--f0_method", "rmvpe"], cwd=repo, check=True)
    return out


def pitch_shift(src: Path, dst: Path, semitones: int, sr: int = 44100) -> Path:
    """非八度移調時伴奏要跟著移（asetrate 法，不需 rubberband）。"""
    r = 2 ** (semitones / 12)
    _ffmpeg("-i", str(src), "-af", f"aresample={sr},asetrate={sr * r:.0f},aresample={sr},atempo={1 / r:.6f}", str(dst))
    return dst


def mix(vocals: Path, inst: Path, dst: Path, vocal_db: float, lufs: float) -> Path:
    _ffmpeg("-i", str(vocals), "-i", str(inst), "-filter_complex",
            f"[0:a]volume={vocal_db}dB[v];[v][1:a]amix=inputs=2:normalize=0,loudnorm=I={lufs}:TP=-1.5:LRA=11",
            "-ar", "48000", str(dst))
    return dst


def run(raw: Path, out_dir: Path, mode: str, cfg: dict, shift: int) -> Path:
    """回傳 final/<raw 名稱>_<mode>.wav。"""
    if not shutil.which("ffmpeg"):
        raise FileNotFoundError("需要 ffmpeg 在 PATH 上")
    final = out_dir / f"{raw.stem}_{mode}.wav"
    lufs = cfg.get("target_lufs", -14.0)
    if mode == "none":
        _ffmpeg("-i", str(raw), "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11", "-ar", "48000", str(final))
        return final
    work = out_dir / f"work_{raw.stem}_{mode}"
    work.mkdir(exist_ok=True)
    vocals, inst = separate(raw, work, cfg.get("demucs_model", "htdemucs"))
    converted = seed_vc(vocals, work, cfg["seed_vc"], shift) if mode == "seed_vc" else rvc(vocals, work, cfg["rvc"], shift)
    if shift % 12:
        inst = pitch_shift(inst, work / "inst_shifted.wav", shift)
    return mix(converted, inst, final, cfg.get("vocal_gain_db", 0.0), lufs)
