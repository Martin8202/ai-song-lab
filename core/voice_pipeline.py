"""換聲與後製（選配）：Demucs 拆軌 → Seed-VC / RVC → FFmpeg 分軌精修混音 → 2-pass -14 LUFS 母帶。
voice_mode=none 時預設僅做響度標準化；開啟 enhance_mix 時同樣拆軌並套用人聲／伴奏精修混音。"""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional


def auto_semitone_shift(song_gender: Optional[str], my_gender: str) -> int:
    """原唱與你同性別不移調；跨性別移一個八度（伴奏不用跟著移，八度音和聲相容）。"""
    if song_gender is None or song_gender == my_gender:
        return 0
    return -12 if my_gender == "male" else 12


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_preview(src: Path, out_dir: Path, seconds: float = 60.0, start: float = 0.0) -> Path:
    """從無損成品切試聽：48kHz／128k 立體聲 MP3、64 碼隨機檔名，並剝除所有 metadata（防歌詞從 ID3 外洩）。
    保留 Xing 標頭讓長度精準為 60.000s；它只含編碼器名稱，不含任何使用者資料。"""
    import secrets
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{secrets.token_hex(32)}.mp3"
    _ffmpeg("-ss", f"{start:.3f}", "-i", str(src), "-t", f"{seconds:.3f}",
            "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
            "-fflags", "+bitexact", "-flags:a", "+bitexact", "-id3v2_version", "0", "-write_id3v1", "0",
            "-ac", "2", "-ar", "48000", "-c:a", "libmp3lame", "-b:a", "128k", str(dst))
    return dst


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


def master_loudnorm(src: Path, dst: Path, lufs: float = -14.0, tp: float = -1.5, lra: float = 11.0) -> Path:
    """2-pass 線性 EBU R128 響度標準化；無聲音檔（-inf）時自動退回 1-pass。"""
    # loudnorm 的 print_format=json 輸出在 info 層級，Pass 1 不可加 -v error
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(src),
         "-af", f"loudnorm=I={lufs}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    m = re.search(r"\{\s*\"input_i\".*?\}", proc.stderr, re.S)
    keys = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    if m:
        stats = json.loads(m.group(0))
        if all(k in stats and math.isfinite(float(stats[k])) for k in keys):
            _ffmpeg(
                "-i", str(src),
                "-af", (
                    f"loudnorm=I={lufs}:TP={tp}:LRA={lra}"
                    f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
                    f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
                    f":offset={stats['target_offset']}:linear=true"
                ),
                "-ar", "48000", str(dst),
            )
            return dst
    _ffmpeg("-i", str(src), "-af", f"loudnorm=I={lufs}:TP={tp}:LRA={lra}", "-ar", "48000", str(dst))
    return dst


def _build_mix_graph(vocal_db: float, cfg: Optional[dict]) -> tuple[str, Optional[Path]]:
    """組裝 FFmpeg 分軌混音 filter_complex 與選填殘響 IR 路徑。"""
    c = cfg or {}
    preset = c.get("mix_preset", "rnb_polish")
    if preset not in ("off", "rnb_polish"):
        raise ValueError(f"不支援的 mix_preset: {preset}")
    if preset == "off":
        return f"[0:a]volume={vocal_db:g}dB[v];[v][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.891:level=false", None

    highpass_hz = float(c.get("vocal_highpass_hz", 80.0))
    deesser_i = float(c.get("deesser_intensity", 0.4))
    harsh_cut_db = float(c.get("vocal_harsh_cut_db", -2.5))
    inst_carve_db = float(c.get("inst_carve_db", -2.0))
    reverb_wet = float(c.get("reverb_wet", 0.12))
    reverb_ir_str = str(c.get("reverb_ir", "") or "").strip()

    if not 0.0 <= deesser_i <= 1.0:
        raise ValueError("deesser_intensity 必須在 0.0–1.0 之間")
    if not 0.0 <= reverb_wet <= 1.0:
        raise ValueError("reverb_wet 必須在 0.0–1.0 之間")

    ir_path: Optional[Path] = None
    if reverb_wet > 0 and reverb_ir_str:
        ir_path = Path(reverb_ir_str).expanduser()
        if not ir_path.exists():
            raise FileNotFoundError(f"找不到殘響 IR 音檔：{ir_path}")

    vocal_stages = [f"highpass=f={highpass_hz:g}"]
    if deesser_i > 0:
        vocal_stages.append(f"deesser=i={deesser_i:g}:m=0.5:f=0.5")
    if harsh_cut_db != 0:
        vocal_stages.append(f"equalizer=f=5500:t=q:w=1.4:g={harsh_cut_db:g}")
    vocal_stages.append("acompressor=threshold=-18dB:ratio=2.5:attack=15:release=180:makeup=1.5dB")
    vocal_stages.append(f"volume={vocal_db:g}dB")
    vocal_chain = ",".join(vocal_stages)

    if reverb_wet > 0 and ir_path is not None:
        vocal_bus = (
            f"[0:a]{vocal_chain},asplit=2[vdry][vwet0];"
            f"[2:a]aformat=channel_layouts=stereo,aresample=48000[ir];"
            f"[vwet0][ir]afir=dry=1:wet=1,highpass=f=350,lowpass=f=5000,volume={reverb_wet:g}[vwet];"
            f"[vdry][vwet]amix=inputs=2:duration=first:normalize=0[v]"
        )
    elif reverb_wet > 0:
        vocal_bus = (
            f"[0:a]{vocal_chain},asplit=2[vdry][vwet0];"
            f"[vwet0]highpass=f=350,lowpass=f=5000,aecho=0.8:0.88:29|47|73:0.35|0.25|0.15,"
            f"volume={reverb_wet:g}[vwet];"
            f"[vdry][vwet]amix=inputs=2:duration=first:normalize=0[v]"
        )
    else:
        vocal_bus = f"[0:a]{vocal_chain}[v]"

    inst_bus = f"[1:a]equalizer=f=2000:t=q:w=1.2:g={inst_carve_db:g}[inst]" if inst_carve_db != 0 else "[1:a]anull[inst]"
    return f"{vocal_bus};{inst_bus};[v][inst]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.891:level=false", ir_path


def mix(vocals: Path, inst: Path, dst: Path, vocal_db: float, lufs: float, cfg: Optional[dict] = None) -> Path:
    """混音人聲與伴奏，並接續 2-pass loudnorm 母帶輸出。"""
    graph, ir_path = _build_mix_graph(vocal_db, cfg)
    inputs = ["-i", str(vocals), "-i", str(inst)]
    if ir_path is not None:
        inputs += ["-i", str(ir_path)]
    with tempfile.TemporaryDirectory() as td:
        pre_master = Path(td) / "pre_master.wav"
        _ffmpeg(*inputs, "-filter_complex", graph, "-c:a", "pcm_s24le", "-ar", "48000", str(pre_master))
        return master_loudnorm(pre_master, dst, lufs=lufs)


def run(raw: Path, out_dir: Path, mode: str, cfg: dict, shift: int, enhance_mix: Optional[bool] = None) -> Path:
    """回傳 final/<raw 名稱>_<mode>.wav（原唱精修混音則為 *_none_mix.wav）。"""
    if not shutil.which("ffmpeg"):
        raise FileNotFoundError("需要 ffmpeg 在 PATH 上")
    do_enhance = enhance_mix if enhance_mix is not None else bool(cfg.get("mix_enhance_on_none", False))
    lufs = float(cfg.get("target_lufs", -14.0))
    if mode == "none" and not do_enhance:
        final = out_dir / f"{raw.stem}_none.wav"
        return master_loudnorm(raw, final, lufs=lufs)
    if mode == "none":
        final = out_dir / f"{raw.stem}_none_mix.wav"
        work = out_dir / f"work_{raw.stem}_none_mix"
        work.mkdir(exist_ok=True)
        vocals, inst = separate(raw, work, cfg.get("demucs_model", "htdemucs"))
        return mix(vocals, inst, final, float(cfg.get("vocal_gain_db", 0.0)), lufs, cfg)
    final = out_dir / f"{raw.stem}_{mode}.wav"
    work = out_dir / f"work_{raw.stem}_{mode}"
    work.mkdir(exist_ok=True)
    vocals, inst = separate(raw, work, cfg.get("demucs_model", "htdemucs"))
    converted = seed_vc(vocals, work, cfg["seed_vc"], shift) if mode == "seed_vc" else rvc(vocals, work, cfg["rvc"], shift)
    if shift % 12:
        inst = pitch_shift(inst, work / "inst_shifted.wav", shift)
    return mix(converted, inst, final, float(cfg.get("vocal_gain_db", 0.0)), lufs, cfg)
