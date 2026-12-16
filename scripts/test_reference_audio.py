"""獨立驗證：diffusers AceStepPipeline 原生 reference_audio（音色／風格參考）能否穩定跨過參考音結束點不崩音。

只做 timbre 參考（task_type="text2music" + reference_audio），不做 cover（不吃 src_audio，不沿用參考曲旋律）。
同一 seed 各跑一版「無參考」與「有參考」對照，逐 5 秒輸出 RMS 與頻譜平坦度。

用法：
  python scripts/test_reference_audio.py --ref <參考音檔> --lyrics projects/<x>/lyrics.json --seconds 65 --out <輸出資料夾>
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def first_sections(lyrics: str, n: int) -> str:
    """只取前 n 段（例：主歌＋副歌約 65 秒），讓 Duration 對齊歌詞長度。"""
    parts = re.split(r"(?m)^(?=\[)", lyrics.strip())
    return "".join([p for p in parts if p.strip()][:n]).strip()


def load_audio(path: Path, sr: int) -> np.ndarray:
    """任何格式 → [channels, samples] float32（經 ffmpeg 轉成目標取樣率的立體聲 wav）。"""
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "ref.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(sr), str(wav)], check=True)
        data, _ = sf.read(wav, dtype="float32")
    return data.T


def window_stats(audio: np.ndarray, sr: int, win: float = 5.0) -> list[tuple[float, float, float]]:
    """逐窗回傳 (起始秒, RMS dBFS, 頻譜平坦度 0–1；越接近 1 越像白噪音)。"""
    mono = audio.mean(axis=0) if audio.ndim == 2 else audio
    n = int(sr * win)
    out = []
    for i in range(0, len(mono) - n + 1, n):
        seg = mono[i:i + n]
        rms = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)
        mag = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) + 1e-12
        flat = float(np.exp(np.mean(np.log(mag))) / np.mean(mag))
        out.append((i / sr, float(rms), flat))
    return out


def collapse_points(stats: list[tuple[float, float, float]], flat_max: float = 0.5, drop_db: float = 20.0) -> list[str]:
    """崩音判定：頻譜平坦度過高（雜訊化）或 RMS 比中位數掉超過 drop_db（突然沒聲）。"""
    med = float(np.median([s[1] for s in stats]))
    bad = []
    for t, rms, flat in stats:
        if flat > flat_max:
            bad.append(f"{t:.0f}s 平坦度 {flat:.2f} > {flat_max}（疑似雜訊化）")
        if rms < med - drop_db:
            bad.append(f"{t:.0f}s RMS {rms:.1f} dB 比中位數低 {med - rms:.1f} dB（疑似斷音）")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", type=Path, required=True)
    ap.add_argument("--lyrics", type=Path, required=True, help="lyrics.json（取 style_prompt／bpm／lyrics）")
    ap.add_argument("--sections", type=int, default=2, help="取前幾段歌詞（預設 2＝主歌＋副歌）")
    ap.add_argument("--seconds", type=float, default=65.0)
    ap.add_argument("--model", default="ACE-Step/acestep-v15-xl-turbo-diffusers")
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--cfg", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--keyscale", default=None)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    import torch
    from diffusers import AceStepPipeline

    lyr = json.loads(a.lyrics.read_text(encoding="utf-8"))
    lyrics = first_sections(lyr["lyrics"], a.sections)
    a.out.mkdir(parents=True, exist_ok=True)

    pipe = AceStepPipeline.from_pretrained(a.model, torch_dtype=torch.bfloat16)
    pipe.vae.enable_tiling()
    pipe.to("cuda")
    ref = torch.from_numpy(load_audio(a.ref, pipe.sample_rate))
    print(f"參考音：{a.ref.name}（{ref.shape[-1] / pipe.sample_rate:.1f}s）｜歌詞 {len(lyrics)} 字｜{a.seconds}s｜seed={a.seed}")

    report = {}
    for name, extra in (("no_ref", {}), ("with_ref", {"reference_audio": ref})):
        audio = pipe(
            prompt=lyr["style_prompt"], lyrics=lyrics, vocal_language="zh", audio_duration=a.seconds,
            bpm=lyr["bpm"], timesignature="4", keyscale=a.keyscale, num_inference_steps=a.steps,
            guidance_scale=a.cfg, generator=torch.Generator("cpu").manual_seed(a.seed), **extra,
        ).audios[0].float().cpu().numpy()
        wav = a.out / f"{name}_s{a.seed}.wav"
        sf.write(wav, audio.T, pipe.sample_rate)
        stats = window_stats(audio, pipe.sample_rate)
        bad = collapse_points(stats)
        report[name] = {"file": wav.name, "collapse": bad,
                        "windows": [{"t": t, "rms_db": round(r, 1), "flatness": round(f, 3)} for t, r, f in stats]}
        print(f"\n== {name} → {wav.name}")
        for t, r, f in stats:
            print(f"  {t:5.0f}s  RMS {r:6.1f} dB  平坦度 {f:.3f}")
        print("  結果：" + ("無崩音" if not bad else "；".join(bad)))
    (a.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
