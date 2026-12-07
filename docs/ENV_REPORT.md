# 環境建置與試跑紀錄（2026-12-07，第一台電腦）

## 1. 硬體與系統

| 項目 | 值 |
|---|---|
| OS | Windows 11 Home 10.0.26300 |
| GPU | NVIDIA GeForce RTX 5060 Ti 16GB（Blackwell，需 CUDA 12.8 以上的 torch） |
| 驅動 | 610.88 |
| RAM | 31.2 GB（試跑時可用約 12.6 GB） |
| ffmpeg | 8.1.1（winget Gyan.FFmpeg.Essentials） |
| 系統 Python | 3.14.6；另用 `uv` 0.11.30 建 Python 3.10 環境 |

## 2. 環境配置

```
D:\enviremoent_python\
├── my-forever-songs\        本專案 venv（Python 3.14.6）
└── seed-vc\                 git clone Plachtaa/seed-vc（commit 51383ef, 2025-04-20）
    └── .venv\               Seed-VC venv（Python 3.10.20，uv 建立）
模型快取：C:\Users\User\.cache\huggingface（預設，未改 HF_HOME）
專案設定：config.yaml（由 config.example.yaml 複製，~/ai/ 路徑改成 D:/enviremoent_python/）
```

### 本專案 venv 主要套件

| 套件 | 版本 |
|---|---|
| torch / torchaudio | 2.11.0+cu128 |
| diffusers | 0.43.0（含 `AceStepPipeline`） |
| transformers | 5.26.0 |
| accelerate | 1.16.0 |
| demucs | 4.1.0 |
| pydantic | 2.14.4 |
| streamlit | 1.68.0（舊版問卷 UI，可不用） |

安裝順序：`pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128` → `pip install -r requirements.txt`

### Seed-VC venv 主要套件

| 套件 | 版本 |
|---|---|
| torch / torchaudio / torchvision | 2.11.0+cu128 / 2.11.0+cu128 / 0.26.0+cu128 |
| transformers | 4.46.3 |
| librosa | 0.10.2 |
| numpy | 1.26.4 |

## 3. 偏離官方說明的地方（新電腦要照做）

| 問題 | 處理 |
|---|---|
| Seed-VC `requirements.txt` 鎖 torch 2.4.0，50 系列顯卡跑不了 | 先裝 cu128 版 torch/torchvision/torchaudio，再裝 requirements 中**去掉 torch 三行**的其餘套件 |
| `resemblyzer` → `webrtcvad` 需要 MSVC C++ Build Tools 編譯，安裝失敗 | 一併從清單移除；只有 `eval.py` 用到，推論（`inference.py`）不需要 |
| 系統只有 Python 3.14，Seed-VC 建議 3.10 | `uv venv --python 3.10 .venv`（uv 自動下載 3.10） |

Seed-VC `inference.py` 的參數（`--source --target --output --diffusion-steps --length-adjust --inference-cfg-rate --f0-condition --auto-f0-adjust --semi-tone-shift --fp16`）已核對，與 `core/voice_pipeline.py` 的 `seed_vc()` 一致。

## 4. 驗證結果

| 項目 | 結果 |
|---|---|
| `python tests/test_core.py`（10 項） | 全部 ok |
| 兩個 venv `torch.cuda.is_available()` | True |
| `from diffusers import AceStepPipeline` | 成功 |
| `brief.py` manual 流程（假資料）：lyrics → reply.txt → lyrics.md → approve → lyrics.json | 成功；重跑拒絕覆寫、曲風錯誤有清楚訊息 |
| `brief.py --provider claude_code / antigravity` | **未實測**（會耗額度） |
| ACE-Step 試跑（30 秒、1 版、不換聲） | 第 1 次 offload 模式 RAM 不足中斷；改放顯卡＋VAE tiling 後 30／120／210 秒都**成功**，見下節 |
| Seed-VC 換聲 | **未實測**（尚無參考音 `voices/my_voice_ref.wav`） |

## 5. ACE-Step 試跑紀錄

- 指令：`python run.py <demo 專案> --engines ace_step --voice none`
- 模型 `ACE-Step/acestep-v15-xl-turbo-diffusers` 下載完成（約 11 GB），6 個 pipeline 元件載入成功。
- 提示：`Guidance scale 7.0 is ignored for turbo (guidance-distilled) checkpoints.`（正常，非錯誤）
- 在去噪第 0/8 步時，因**系統 RAM 不足**被 Claude Code 背景工作回收機制終止（非程式錯誤）。
- 推測原因：`enable_model_cpu_offload()` 把 XL 權重放在系統 RAM；當時 Ollama、LM Studio 背景服務也在執行。

### 第 2 次：整套放進顯卡（成功）

- 改法：`core/music_engine.py` 依 `config.yaml` 的 `engines.ace_step.cpu_offload` 決定；預設 `false` → `pipe.to("cuda")`。
- 模型組成（bf16）：transformer 7.8 GB、text_encoder 1.2 GB、condition_encoder 1.2 GB、vae 0.3 GB，合計約 10.5 GB，16 GB 顯卡放得下。
- 結果：8 步去噪約 2 秒；產出 `raw/ace_step_1.wav` 與 `final/ace_step_1_none.wav`，皆 30.0 秒、48 kHz 立體聲，EXIT=0。
- 警告（無害）：`torch_dtype is deprecated`（diffusers 1.0 前要改成 `dtype`）、WeightNorm 提示。

### 第 3 次：120 秒、210 秒長歌（成功）

- 第一次跑 120 秒時，VAE 解碼把顯存吃滿（16006 / 16311 MiB），驅動溢出到系統 RAM，被 Claude Code 背景回收終止。
- 原因：diffusers 0.43 的 `AceStepPipeline` 註解說會開 VAE tiling，實際沒開。修正：`pipe.vae.enable_tiling()`。
- 修正後結果：

| 長度 | 去噪 8 步 | 顯存峰值 | 系統 RAM 最低可用 | 輸出 |
|---|---|---|---|---|
| 30 秒 | 約 2 秒 | — | — | 30.0 秒 48 kHz 立體聲 |
| 120 秒 | 約 6 秒 | 14.3 GB | 4.3 GB（載入模型時） | 120.0 秒 |
| 210 秒 | 約 18 秒 | 13.5 GB | 7.0 GB | 210.0 秒 |

- 長時間測試的跑法：用 PowerShell `Start-Process` 開獨立程式（不受 Claude Code 背景回收影響），
  搭配看門狗：可用 RAM 連續 10 秒 < 1 GB 才終止。本次沒有觸發。
- 音質（含 tiling 接縫）尚待人耳試聽確認。

### 新電腦建議

- 顯卡 16 GB 以上：維持 `cpu_offload: false`。顯卡較小才改 `true`，此時 RAM 要 32 GB 以上並關掉 Ollama / LM Studio。
- 長時間生成建議直接在自己的終端機跑，不放在 AI 工具的背景工作裡。
- 顯存與 RAM 都不足：改用非 XL 的 ACE-Step（官方只有原生格式，diffusers 版為第三方 Runware 轉檔）。

## 6. 本次程式改動摘要

- 新增 `brief.py`、`docs/brief_template.md`：用 Markdown 取代 Streamlit 問卷與審核畫面。
- `core/lyrics_engine.py`：新增寫詞 provider `antigravity`（`agy -p`，標 `shortcut:` 未實測）。
- `core/music_engine.py`、`config*.yaml`：新增 `cpu_offload` 開關，預設整套模型放顯卡；開啟 VAE tiling 支援長歌。
- `run.py`：找不到 lyrics.json 時提示改用 `brief.py approve`。
- `tests/test_core.py`：新增 md 問卷與 lyrics.md 來回轉換測試（共 10 項）。
- `README.md`、`config.example.yaml`：同步新流程與 provider。
