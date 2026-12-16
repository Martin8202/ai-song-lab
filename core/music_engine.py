"""作曲：lyrics.json → raw/<engine>_<n>.wav。三個引擎各一個函式，互不相依。"""
import ctypes
import gc
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from core.lyrics_engine import merge_short_lines
from core.schema import SongBrief, SongLyrics, get_genre_profile

DEFAULT_ACE_PRESETS: dict[str, dict] = {
    "draft": {
        "model_id": "ACE-Step/acestep-v15-xl-turbo-diffusers",
        "steps": 8,
        "guidance_scale": 1.0,
        "shift": 3.0,
        "cpu_offload": False,
    },
    "studio": {
        "model_id": "ACE-Step/acestep-v15-xl-sft-diffusers",
        "steps": 50,
        "guidance_scale": 5.5,  # 實測 5.5–6.0 質感最佳；更高旋律變僵
        "shift": 3.0,
        "cpu_offload": True,
    },
}


def resolve_ace_config(cfg: dict) -> dict:
    """解析 ACE-Step 品質預設組與 CLI／設定覆寫，並向後相容舊版扁平 config.yaml。"""
    quality = str(cfg.get("quality") or "draft").strip().lower()
    if quality not in DEFAULT_ACE_PRESETS:
        raise ValueError(f"不支援的 quality 模式：{quality}（請選 draft 或 studio）")

    resolved = dict(DEFAULT_ACE_PRESETS[quality])
    presets = cfg.get("presets")
    if isinstance(presets, dict) and isinstance(presets.get(quality), dict):
        for k in ("model_id", "steps", "guidance_scale", "shift", "cpu_offload"):
            if presets[quality].get(k) is not None:
                resolved[k] = presets[quality][k]
    elif not isinstance(presets, dict) and quality == "draft":
        # 向後相容舊版扁平設定（僅有 model_id / steps / cpu_offload，無 presets 區塊）
        for k in ("model_id", "steps", "guidance_scale", "shift", "cpu_offload"):
            if cfg.get(k) is not None:
                resolved[k] = cfg[k]

    # 明確的頂層覆寫（供 CLI 參數覆寫 preset，或 presets 存在時的單次覆寫）
    overrides = cfg.get("_cli_overrides") if isinstance(cfg.get("_cli_overrides"), dict) else {}
    for k in ("model_id", "steps", "guidance_scale", "shift", "cpu_offload"):
        if overrides.get(k) is not None:
            resolved[k] = overrides[k]

    seed_raw = overrides["seed"] if overrides.get("seed") is not None else cfg.get("seed")
    seed = int(seed_raw) if seed_raw is not None else random.SystemRandom().randint(0, 2**31 - 1)

    steps = int(resolved["steps"])
    guidance_scale = float(resolved["guidance_scale"])
    shift = float(resolved["shift"])
    if steps < 1:
        raise ValueError("steps 必須 >= 1")
    if guidance_scale < 1.0:
        raise ValueError("guidance_scale 必須 >= 1.0")
    if shift <= 0:
        raise ValueError("shift 必須 > 0")

    return {
        "quality": quality,
        "model_id": str(resolved["model_id"]),
        "steps": steps,
        "guidance_scale": guidance_scale,
        "shift": shift,
        "cpu_offload": bool(resolved["cpu_offload"]),
        "seed": seed,
    }


def _system_ram_gb() -> Optional[tuple[float, float, float]]:
    """回傳系統 RAM (已用 GB, 總量 GB, 可用 GB)；非 Windows 回傳 None。"""
    if sys.platform != "win32":
        return None

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        return None
    gb = 1024 ** 3
    total = stat.ullTotalPhys / gb
    avail = stat.ullAvailPhys / gb
    return total - avail, total, avail


def _format_mem_usage(torch_mod) -> str:
    parts = []
    if torch_mod.cuda.is_available():
        peak = torch_mod.cuda.max_memory_allocated() / (1024 ** 3)
        alloc = torch_mod.cuda.memory_allocated() / (1024 ** 3)
        parts.append(f"VRAM 峰值={peak:.2f}GB（目前={alloc:.2f}GB）")
    ram = _system_ram_gb()
    if ram is not None:
        used, total, avail = ram
        parts.append(f"系統 RAM 已用={used:.2f}/{total:.2f}GB（可用={avail:.2f}GB）")
    return "｜".join(parts)


def ace_step(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict) -> list[Path]:
    """ACE-Step 1.5，透過 diffusers 的官方 pipeline 在本機跑（MIT 授權）。"""
    import soundfile as sf
    import torch
    from diffusers import AceStepPipeline

    rcfg = resolve_ace_config(cfg)
    g = get_genre_profile(brief.genre)
    print(
        f"  ACE-Step 設定：quality={rcfg['quality']}｜model={rcfg['model_id']}｜"
        f"steps={rcfg['steps']}｜cfg={rcfg['guidance_scale']}｜shift={rcfg['shift']}｜"
        f"cpu_offload={rcfg['cpu_offload']}｜seed={rcfg['seed']}"
    )

    pipe = None
    try:
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        pipe = AceStepPipeline.from_pretrained(rcfg["model_id"], torch_dtype=torch.bfloat16)
        pipe.vae.enable_tiling()  # 硬性保護：長歌 VAE 解碼分段做，避免吃滿 16GB 顯存
        if rcfg["cpu_offload"]:
            pipe.enable_model_cpu_offload()  # 省顯存（studio 開 CFG batch=2 時防 16GB OOM）
        else:
            pipe.to("cuda")  # XL turbo 整套約 10.5 GB，16GB 顯卡放得下
        # shortcut: 粵語先用 zh 代碼，確認 ACE-Step 是否有 yue 代碼後再改
        lang = {"zh": "zh", "yue": "zh", "en": "en"}[g.language]
        paths = []
        for i in range(brief.delivery_config.num_candidates):
            cur_seed = rcfg["seed"] + i
            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats()
            result = pipe(
                prompt=lyr.style_prompt,
                lyrics=merge_short_lines(lyr.lyrics) if cfg.get("merge_lines") else lyr.lyrics,
                vocal_language=lang,
                audio_duration=float(brief.delivery_config.target_duration_sec),
                bpm=lyr.bpm,
                timesignature=g.time_signature,
                keyscale=g.keyscale,
                num_inference_steps=rcfg["steps"],
                guidance_scale=rcfg["guidance_scale"],
                shift=rcfg["shift"],
                generator=torch.Generator("cpu").manual_seed(cur_seed),
            )
            audio = result.audios
            p = out_dir / f"ace_step_{rcfg['quality']}_s{cur_seed}_{i + 1}.wav"
            sf.write(p, audio[0].T.cpu().float().numpy(), pipe.sample_rate)
            paths.append(p)
            mem_info = _format_mem_usage(torch)
            print(f"  ✔ 產出 {p.name}（seed={cur_seed}）" + (f"｜{mem_info}" if mem_info else ""))
            del result, audio
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        return paths
    except (torch.cuda.OutOfMemoryError, MemoryError) as e:
        mem_info = _format_mem_usage(torch)
        raise RuntimeError(
            f"記憶體不足（OOM），已中止生成以防止系統卡死（{mem_info}）。"
            "建議：確認開啟 --cpu-offload、縮短歌曲時長、調降 --cfg，或改回 --quality draft。"
        ) from e
    finally:
        # 硬性保護：進入後段 Demucs / Seed-VC 前徹底釋放 ACE-Step 權重與顯存
        if pipe is not None:
            del pipe
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            if hasattr(torch.cuda, "ipc_collect"):
                torch.cuda.ipc_collect()


def build_comfy_prompt(tags: str, lyrics: str, seed: int, bpm: int, duration: float, timesignature: str,
                       language: str, keyscale: Optional[str], cfg: dict) -> dict:
    """ComfyUI API 格式的 ACE-Step 1.5 工作流（等同官方 XL SFT 範本，含 4B LM 規劃結構）。"""
    p = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": cfg.get("unet", "acestep_v1.5_xl_sft_bf16.safetensors"),
                                                     "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": cfg.get("shift", 3.0)}},
        "3": {"class_type": "DualCLIPLoader", "inputs": {"clip_name1": cfg.get("clip1", "qwen_0.6b_ace15.safetensors"),
                                                         "clip_name2": cfg.get("clip2", "qwen_4b_ace15.safetensors"),
                                                         "type": "ace", "device": "default"}},
        "4": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
            "clip": ["3", 0], "tags": tags, "lyrics": lyrics, "seed": seed, "bpm": bpm, "duration": duration,
            # ponytail: ComfyUI 的 keyscale 是必填下拉，曲風沒設調性時退回 C major
            "timesignature": timesignature, "language": language, "keyscale": keyscale or "C major",
            "generate_audio_codes": True,
            "cfg_scale": cfg.get("text_cfg_scale", 2.0),  # LM 的 CFG，拉太高旋律會僵；與 sampler cfg 是兩回事
            "temperature": 0.85, "top_p": 1.0, "top_k": 0, "min_p": 0.0}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": duration, "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {
            "model": ["2", 0], "seed": seed, "steps": cfg.get("steps", 50), "cfg": cfg.get("guidance_scale", 5.5),
            "sampler_name": "euler", "scheduler": "simple", "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["6", 0], "denoise": 1.0}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": cfg.get("vae", "ace_1.5_vae.safetensors")}},
        "9": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["7", 0], "vae": ["8", 0]}},
        "10": {"class_type": "SaveAudio", "inputs": {"audio": ["9", 0], "filename_prefix": "ai-song-lab/comfyui_ace"}},
    }
    return p


def _comfy_generate(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict, name: str, make_prompt) -> list[Path]:
    """共用：送 API 工作流到本機 ComfyUI（需先啟動）、輪詢完成、下載音檔到 raw/。
    make_prompt(seed, lyrics, run_cfg) 回傳該引擎的 API 格式工作流。"""
    import time
    import urllib.error
    import urllib.parse
    import urllib.request

    url = cfg.get("url", "http://127.0.0.1:8188").rstrip("/")
    ov = cfg.get("_cli_overrides") or {}
    run_cfg = {**cfg, **{k: v for k, v in ov.items() if k in ("steps", "guidance_scale", "shift")}}
    seed0 = ov.get("seed", cfg.get("seed"))
    seed0 = int(seed0) if seed0 is not None else random.SystemRandom().randint(0, 2**31 - 1)
    lyrics = merge_short_lines(lyr.lyrics) if cfg.get("merge_lines") else lyr.lyrics

    def call(path: str, data: Optional[dict] = None):
        req = urllib.request.Request(url + path, data=json.dumps(data).encode() if data else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.URLError as e:
            raise RuntimeError(f"連不到 ComfyUI（{url}）：請先啟動 "
                               r"`cd D:\enviremoent_python\ComfyUI; .venv\Scripts\python main.py`") from e

    paths = []
    for i in range(brief.delivery_config.num_candidates):
        seed = seed0 + i
        pid = json.loads(call("/prompt", {"prompt": make_prompt(seed, lyrics, run_cfg)}))["prompt_id"]
        print(f"  ComfyUI 排程 {name} {pid}（seed={seed}）")
        deadline = time.time() + float(cfg.get("timeout_sec", 1800))
        while True:
            hist = json.loads(call(f"/history/{pid}")).get(pid)
            status = (hist or {}).get("status", {})
            if status.get("status_str") == "error":
                msgs = [m for m in status.get("messages", []) if m[0] == "execution_error"]
                raise RuntimeError(f"ComfyUI 執行失敗：{msgs[-1][1].get('exception_message', '') if msgs else status}")
            if status.get("completed") or status.get("status_str") == "success":
                break
            if time.time() > deadline:
                raise TimeoutError(f"ComfyUI 超過 {cfg.get('timeout_sec', 1800)} 秒未完成（{pid}）")
            time.sleep(5)
        audios = [a for o in hist.get("outputs", {}).values() for a in o.get("audio", [])]
        if not audios:
            raise RuntimeError(f"ComfyUI 完成但沒有音檔輸出（可能被手動中斷）：{pid}")
        a = audios[0]
        q = urllib.parse.urlencode({"filename": a["filename"], "subfolder": a.get("subfolder", ""), "type": a.get("type", "output")})
        dst = out_dir / f"{name}_s{seed}_{i + 1}{Path(a['filename']).suffix}"
        dst.write_bytes(call(f"/view?{q}"))
        print(f"  ✔ 產出 {dst.name}")
        paths.append(dst)
    return paths


def comfyui_ace(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict) -> list[Path]:
    """studio 模式：本機 ComfyUI 跑 ACE-Step 1.5 XL SFT，含 diffusers 沒有的 4B LM。"""
    g = get_genre_profile(brief.genre)
    dur = float(brief.delivery_config.target_duration_sec)
    return _comfy_generate(brief, lyr, out_dir, cfg, "comfyui_ace", lambda seed, lyrics, rc: build_comfy_prompt(
        lyr.style_prompt, lyrics, seed, lyr.bpm, dur, g.time_signature, g.language, g.keyscale, rc))


def minimax_lyrics(lyrics: str) -> str:
    """MiniMax 官方段落標籤不帶編號（[Verse]、[Chorus]…），把 [Verse 1] 這類改成 [Verse]。"""
    import re
    return re.sub(r"^\[([A-Za-z-]+)\s*\d+\]\s*$", r"[\1]", lyrics, flags=re.MULTILINE)


def minimax_caption(brief: SongBrief, lyr: SongLyrics) -> str:
    """MiniMax Music 3 建議的三段式描述（Global Metadata／Vocal Details／Arrangement）。
    BPM／Key 用官方範例的「BPM: 70. Key: Eb major.」寫法，並列出段落順序與總長，要求每段唱完。"""
    import re
    g = get_genre_profile(brief.genre)
    genre = g.style_tags_en.split(",")[0].strip()
    key = f" Key: {g.keyscale}." if g.keyscale else ""
    vocal = {"男聲": "Male", "女聲": "Female"}.get(brief.vocal_gender, "Lead")
    lang = {"zh": "Mandarin Chinese", "yue": "Cantonese", "en": "English"}[g.language]
    sections = re.findall(r"^\[([^\]]+)\]\s*$", minimax_lyrics(lyr.lyrics), flags=re.MULTILINE)
    dur = brief.delivery_config.target_duration_sec
    return (
        f"Global Metadata: Genre: {genre}. BPM: {lyr.bpm}, steady slow tempo throughout.{key} "
        f"Full-length song of about {dur // 60} minutes {dur % 60} seconds. Warm, tender and loving, "
        "building gently into each chorus and resolving softly at the end.\n\n"
        f"Vocal Details: {vocal} lead vocal singing in {lang} with clear diction, intimate close-mic, "
        "relaxed behind-the-beat phrasing, lush warm harmonies in the chorus. "
        "Sing every lyric line in order; do not skip or shorten any section.\n\n"
        f"Arrangement: {lyr.style_prompt}. Song structure in order: {' - '.join(sections)}."
    )


def build_minimax_prompt(caption: str, lyrics: str, seed: int, duration: float, cfg: dict) -> dict:
    """ComfyUI API 格式的 MiniMax Music 3 工作流（等同官方 audio_minimax_music_3 範本，長歌用分段 VAE 解碼）。"""
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": cfg.get("unet", "minimax_music3_dit_fp16.safetensors"),
                                                     "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {
            "clip_name": cfg.get("clip", "minimax_music3_text_encoder_pruned_int8_convrot.safetensors"),
            "type": "minimax", "device": "default"}},
        "3": {"class_type": "MiniMaxMusic3TextEncode", "inputs": {
            "clip": ["2", 0], "caption": caption, "lyrics": lyrics, "seed": seed, "max_duration": duration,
            "cfg_scale": cfg.get("text_cfg_scale", 1.7), "top_k": cfg.get("top_k", 50)}},
        "4": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["3", 0]}},
        "5": {"class_type": "EmptyMiniMaxMusic3LatentAudio", "inputs": {"seconds": ["3", 1], "batch_size": 1}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "seed": seed, "steps": cfg.get("steps", 30), "cfg": cfg.get("guidance_scale", 1.7),
            "sampler_name": "euler", "scheduler": "simple", "positive": ["3", 0], "negative": ["4", 0],
            "latent_image": ["5", 0], "denoise": 1.0}},
        "7": {"class_type": "VAELoader", "inputs": {"vae_name": cfg.get("vae", "minimax_music3_dav.safetensors")}},
        "8": {"class_type": "VAEDecodeAudioTiled", "inputs": {"samples": ["6", 0], "vae": ["7", 0],
                                                              "tile_size": 1536, "overlap": 64}},
        "9": {"class_type": "SaveAudio", "inputs": {"audio": ["8", 0], "filename_prefix": "ai-song-lab/comfyui_minimax"}},
    }


def comfyui_minimax(brief: SongBrief, lyr: SongLyrics, out_dir: Path, cfg: dict) -> list[Path]:
    """本機 ComfyUI 跑 MiniMax Music 3（開放權重，8B 結構 LLM；Community License，商用需標示）。"""
    caption = cfg.get("caption") or minimax_caption(brief, lyr)
    dur = float(brief.delivery_config.target_duration_sec)
    return _comfy_generate(brief, lyr, out_dir, cfg, "comfyui_minimax",
                           lambda seed, lyrics, rc: build_minimax_prompt(caption, minimax_lyrics(lyrics), seed, dur, rc))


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
    lrc.write_text(json.dumps(naive_word_timing(lyr.lyrics, duration, get_genre_profile(brief.genre).language),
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


def import_audio(src: Path, out_dir: Path, label: str = "imported") -> list[Path]:
    """匯入外部閉源模型（Suno / MiniMax / Lyria 等）下載的音檔到 raw/，供後續換聲與混音。"""
    src = Path(src).expanduser()
    if not src.exists():
        raise FileNotFoundError(src)
    safe_label = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in (label or "imported")).strip("_") or "imported"
    n = len(list(out_dir.glob(f"{safe_label}_*"))) + 1
    dst = out_dir / f"{safe_label}_{n}{src.suffix.lower()}"
    shutil.copy(src, dst)
    return [dst]


def lyria_import(src: Path, out_dir: Path) -> list[Path]:
    """向後相容別名：匯入 Gemini app 產的歌（Lyria）。"""
    return import_audio(src, out_dir, label="lyria")
