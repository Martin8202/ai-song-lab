# 華語 R&B 商業質感升級計畫（ai-song-lab）

> 狀態：**Phase 1、Phase 2、Phase 3（Stage A）與歌詞 Linter（Stage C）已完成並通過單元＋三曲風漸進式真機驗證（2026-12-08）**；Phase 4（`matchering`）與 Phase 5（局部重繪）依決策暫緩。

---

## 1. 目標與範圍

- **本次目標**：將 `ai-song-lab` 本機產出的華語 R&B 歌曲質感，透過「曲風與寫詞結構精準化」、「FFmpeg 分軌精修混音鏈」、「ACE-Step 生成模式與超參控制」、「選配參考軌母帶對齊」及「局部重繪」，分五階段往商業付費平台水準推進。
- **明確不做**：
  - 不重構舊版 Streamlit UI（`app/main.py`）。
  - 不強制將 GPLv3 的 `matchering` 綁進核心必裝依賴（維持選配、延遲 `import`）。
  - 不更動既有 `brief.md` 必填欄位結構，確保完全向後相容。

### 使用者已拍板決策（2026-12-07）
1. **執行範圍**：本次僅實作 **Phase 1 與 Phase 2**，通過驗證後停下來進行實測聽感，確認後再續做 Phase 3–5。
2. **殘響方案**：Phase 2 預設採用零外部檔案的 FFmpeg 並聯濾波 `aecho`，同時實作 `reverb_ir` 設定欄位與 `afir` 卷積殘響路徑，方便後續掛載 CC0 Plate IR。
3. **Studio 模型（Phase 3 預定）**：選用 `ACE-Step/acestep-v15-xl-sft-diffusers`（50 steps、`guidance_scale=7.0`、`shift=3.0`）。
4. **母帶對齊（Phase 4 預定）**：`matchering`（GPLv3）維持選配、延遲 `import`，不寫入必裝依賴。

---

## 2. 環境實證結果摘要

- **本機 venv**：`D:\enviremoent_python\my-forever-songs`（Python `3.14.6` `win_amd64`、`torch 2.11.0+cu128`、`diffusers 0.43.0`、`numpy 2.5.5`、`soundfile 0.14.0`、`demucs 4.1.0`）。
- **FFmpeg 8.1.1（`essentials_build`）**：內建 `highpass`、`deesser`、`equalizer`、`adynamicequalizer`、`acompressor`、`alimiter`、`aecho`、`afir`、`loudnorm`、`rubberband`；無內建演算法型 `freeverb`/`reverb`。
- **`AceStepPipeline.__call__` 實測簽名（`diffusers 0.43.0`）**：
  - 原生支援 `TASK_TYPES = ["text2music", "repaint", "cover", "extract", "lego", "complete"]`，包含 `src_audio`、`repainting_start`、`repainting_end`、`reference_audio`、`guidance_scale`、`shift`。
  - `AutoencoderOobleck.enable_tiling()` 同時作用於 `_tiled_encode` 與 `_tiled_decode`。
  - 非 turbo 模型啟用 `guidance_scale > 1.0` 時會沿 batch 維度拼接 `(cond, null)` 成 `batch=2` 進入 4B DiT（APG 導引），對 16GB VRAM 長歌構成顯著 OOM 風險。
- **`matchering 2.0.6` Python 3.14 相容性**：`pip install --dry-run --no-cache-dir matchering` 解析成功，底層科學套件均有 `cp314-win_amd64` 預編譯 wheel（`scipy 1.18.1`、`statsmodels 0.15.0`、`numba 0.68.1`、`llvmlite 0.50.0`、`wrapt 2.6.0.dev1`），但 `numpy 2.5.5` 執行期穩定度尚待實測。

---

## 3. 現況對照表

| 檢查項目 | 現況（附檔名與行號） | 落差說明 | 優先級 |
|---|---|---|---|
| **1a. 模型與品質模式切換** | `config.example.yaml` L6–10 僅設 `acestep-v15-xl-turbo-diffusers` / `steps: 8`；`core/music_engine.py` L18–35 輸出固定 `ace_step_{i+1}.wav` | 缺 `draft` vs `studio` 預設組，切換模式重跑會覆寫既有 `raw/ace_step_*.wav` | **P2** |
| **1b. CFG / Steps / Seed CLI 覆寫** | `core/music_engine.py` L28–34 未傳 `guidance_scale`/`shift` 且 `manual_seed(i)` 寫死；`run.py` L20–28 無生成超參 CLI | 每次重跑永遠抽同一組 seed，且無法由 CLI 調整 `steps`、`guidance_scale`、`shift` | **P2** |
| **1c. 16GB VRAM 與非 Turbo OOM 風險** | `core/music_engine.py` L19–23 已開 `enable_tiling()`，預設 `cpu_offload: false`；turbo 210s 峰值 13.5–14.3 GB | 非 turbo 開 CFG 為 `batch=2`，120–210s 極易 OOM，缺依模式預設 `cpu_offload` 與 OOM 友善提示 | **P2** |
| **2a. 人聲 EQ/去齒音/殘響與伴奏避讓** | `core/voice_pipeline.py` L69–73 僅做 `volume` + `amix` + 單 pass `loudnorm`；L82–84 `mode=="none"` 跳過拆軌混音 | 缺 80Hz 高通、去齒音、5.5kHz 毛邊修整、溫和壓縮、並聯空間殘響、伴奏 2kHz 避讓與 `--voice none` 拆軌精修 | **P1** |
| **2b. 參考軌母帶對齊（Matchering）** | `core/voice_pipeline.py` L71–84 僅做到單 pass `-14 LUFS`；`run.py` 無 `--master-ref` | 尚未整合參考軌頻譜／響度對齊（需維持選配與 GPLv3 隔離） | **P3** |
| **3. 局部重繪（Lyric Repainting）** | `core/music_engine.py` 與 `run.py` 無任何局部重繪流程與參數 | 底層 `AceStepPipeline` 已原生支援 `task_type="repaint"`，專案層尚未串接 | **P3** |
| **4a. 華語 R&B 風格 Tag 具體度** | `core/schema.py` L64–66 已有 Rhodes、sub bass、breathy vocals、70 BPM、`Eb major` | 缺 `finger snaps`、`rimshot`、`R&B vocal runs and ad-libs`、`layered chorus harmonies` | **P1** |
| **4b. 作詞結構、Ad-libs 與字數對稱性** | `core/lyrics_engine.py` L40–46 僅有 `[verse]/[chorus]/[bridge]/[outro]`，且規則 3 禁止括號、缺明確字數限制 | 缺 `[intro]`、`[pre-chorus]`、70 BPM 每句 7–11 字＋曲長總字數預算，且規則 3 封鎖了 R&B 括號 Ad-libs | **P1** |

---

## 4. 系統架構與主流程圖

### 系統架構圖

```text
[brief.md] ---> brief.py ---> [lyrics.json]
                                   |
     +-----------------------------+-----------------------------+
     | Phase 1: R&B tags/lyrics                                  |
     v                                                           |
+----------------------+   Phase 3: draft/studio + seed          |
|  core/schema.py      |   Phase 5: task_type="repaint"          |
|  core/lyrics_engine  |                                         v
+----------------------+                               +-------------------+
                                                       | core/music_engine |
  [External: HF Hub] ----(xl-turbo / xl-sft)---------->| AceStepPipeline   |
  [External: raw/*.wav] --(src_audio for repaint)----->| (diffusers 0.43)  |
                                                       +---------+---------+
                                                                 |
                                                           [raw/*.wav]
                                                                 |
                                                                 v
  [External: ref.wav] ----(Phase 4: --master-ref)----+  +--------------------+
                                                     +->| core/voice_pipeline|
  [External: ffmpeg 8.1 / Demucs / matchering] -------->| Demucs->VC->Mix->  |
                                                        | Master             |
                                                        +---------+----------+
                                                                  |
                                                                  v
                                                        [final/*.wav + compare.md]
```

### 主流程圖

```text
 1. 讀取問卷並組裝 R&B 曲風標籤       --> base_style_prompt()   core/lyrics_engine.py
 2. 產生含段落/字數/Ad-libs 歌詞      --> build_lyrics_prompt() core/lyrics_engine.py
 3. 依品質模式載入模型與參數          --> ace_step()            core/music_engine.py
    3a. [分支] 全新作曲               --> _run_text2music()     core/music_engine.py
    3b. [分支] 局部重繪 (repaint)     --> ace_step_repaint()    core/music_engine.py
    3c. [例外] 顯存不足提示 offload   --> _load_acestep_pipe()  core/music_engine.py
 4. 決定是否 Demucs 拆軌              --> run()                 core/voice_pipeline.py
    4a. [條件] 換聲或啟用精修混音     --> separate()            core/voice_pipeline.py
    4b. [條件] 原唱不拆軌跳過混音     --> master_loudnorm()     core/voice_pipeline.py
 5. 換聲 (seed_vc / rvc，選配)        --> seed_vc() / rvc()     core/voice_pipeline.py
 6. 人聲 EQ/去齒音/殘響 + 伴奏避讓    --> mix()                 core/voice_pipeline.py
 7. 母帶處理與輸出最終音檔            --> master()              core/voice_pipeline.py
    7a. [分支] 指定參考軌對齊母帶     --> master_matchering()   core/voice_pipeline.py
    7b. [分支] 2-pass -14 LUFS 正規   --> master_loudnorm()     core/voice_pipeline.py
    7c. [例外] 未裝 matchering 提示   --> master_matchering()   core/voice_pipeline.py
 8. 寫入盲聽評分表 compare.md         --> append_compare()      run.py
```
未涵蓋或不確定的地方：未涵蓋 `jam` 引擎與 `lyria_import` 既有不變路徑；Phase 3 非 turbo 210 秒顯存峰值、Phase 4 `matchering` 在 Python 3.14 執行期穩定度、Phase 5 中文詞重繪對齊效果皆待真機驗證。

---

## 5. 分階段實作計畫

### Phase 1：華語 R&B 風格 Tag 與歌詞結構控制（已完成並通過驗證 2026-12-07）
- **修改檔案**：`core/schema.py`、`core/lyrics_engine.py`、`docs/GENRE_GUIDE.md`、`tests/test_core.py`
- **調整內容**：
  - `GenreProfile` 新增選填 `structure_hint`、`chars_per_line`、`lyric_rules`（預設 `None` 不影響其他曲風）。
  - R&B `style_tags_en` 維持 ≤ 8 個 tags，補齊 `finger snaps`、`rimshot`、`warm sub-bass`、`R&B vocal runs and ad-libs`、`layered chorus harmonies`。
  - `build_lyrics_prompt()` 納入 `[intro]` 與 `[pre-chorus]`、依 `target_duration_sec` 估算中文總字數範圍、針對 70 BPM R&B 限定每句 7–11 字與 ±1–2 字對稱，並開放英文／氣聲括號 Ad-libs（仍禁止中文註解與編號）。
- **驗證指令**：`python -B tests/test_core.py`

### Phase 2：FFmpeg 分軌精修混音鏈與 2-Pass Loudnorm（已完成並通過驗證 2026-12-07）
- **修改檔案**：`core/voice_pipeline.py`、`config.example.yaml`、`run.py`、`tests/test_core.py`
- **調整內容**：
  - 新增 `master_loudnorm()` 進行 2-pass 線性 `-14 LUFS`（`TP=-1.5`）正規化，無聲／異常值時自動退回 1-pass。
  - `mix()` 支援 `mix_preset`（`rnb_polish` / `off`）：人聲 80Hz 高通、`deesser`、5.5kHz AI 金屬毛邊衰減、溫和壓縮、並聯 `aecho` 空間殘響（或設定 `reverb_ir` 切換 `afir` 卷積殘響）；伴奏 2kHz 避讓；輸出 24-bit 預混音檔後送入 `master_loudnorm()`。
  - `run()` 與 `run.py` 新增 `--enhance-mix` 與 `--mix-preset`，使 `--voice none` 也能選擇走 Demucs 拆軌混音並另存 `*_none_mix.wav`。
- **新增設定 / CLI**：`mix_preset`、`mix_enhance_on_none`、`vocal_highpass_hz`、`deesser_intensity`、`vocal_harsh_cut_db`、`inst_carve_db`、`reverb_wet`、`reverb_ir`；CLI `--enhance-mix`、`--mix-preset {off,rnb_polish}`。
- **驗證指令**：`python -B tests/test_core.py` 及 `python -B run.py projects/<專案> --voice-only --voice none --enhance-mix`

### Phase 3（Stage A）：生成品質模式（`draft` vs `studio`）與超參／Seed／防卡死保護（已完成並通過三曲風真機驗證 2026-12-08）
- **修改檔案**：`config.example.yaml`、`core/music_engine.py`、`run.py`、`tests/test_core.py`
- **實作內容**：
  - 新增 `DEFAULT_ACE_PRESETS` 與 `resolve_ace_config()`，支援 `quality: draft | studio`（`studio` 為 `ACE-Step/acestep-v15-xl-sft-diffusers`、50 steps、`guidance_scale=7.0`、`shift=3.0`、`cpu_offload=True`），向後相容舊版扁平 `config.yaml`。
  - CLI 新增 `--quality`、`--steps`、`--cfg`、`--ace-shift`、`--seed`、`--cpu-offload / --no-cpu-offload`，檔名含模式與 seed（`ace_step_<quality>_s<seed>_<n>.wav`）。
  - 防卡死保護：常駐 `pipe.vae.enable_tiling()`、捕捉 `OutOfMemoryError`/`MemoryError` 優雅中止、`finally` 強制 `del pipe` + `gc.collect()` + `torch.cuda.empty_cache()`、每首產出即印 VRAM 峰值與系統 RAM 用量。
- **與原計畫偏差**：實作時同步補齊 Stage C 歌詞格式防呆 Linter（`core/lyrics_engine.py` 的 `lint_lyrics()` 與 `brief.py approve` 非阻斷警告），並實測發現本機背景常用 ~20 GB RAM，30s `studio` 開 `cpu_offload=True` 會吃滿系統 RAM（僅剩 0.28 GB），而 60s `studio` 用 `--no-cpu-offload` 僅佔 VRAM 12.23 GB 且系統 RAM 保留 10.48 GB 可用。
- **驗證結果**：15 項單元測試全過；古風 30s (`draft`)、R&B 30s (`studio`, offload=True)、華語抒情 60s (`studio`, offload=False) 均正常產出 48 kHz 立體聲 WAV。

### Phase 4：參考軌母帶對齊（`matchering` + `--master-ref`）（待聽感確認後實作）
- **修改檔案**：`requirements.txt`（僅註解提示選配）、`core/voice_pipeline.py`、`config.example.yaml`、`run.py`、`tests/test_core.py`
- **預定設計**：新增 `--master-ref <ref.wav>` 與延遲 `import matchering` 的 `master_matchering()`，維持選配隔離（GPLv3）。

### Phase 5：局部重繪（Lyric Repainting / 段落重唱）（待聽感確認後實作）
- **修改檔案**：`core/music_engine.py`、`run.py`、`tests/test_core.py`
- **預定設計**：串接 `AceStepPipeline(..., task_type="repaint", src_audio=..., repainting_start=..., repainting_end=...)`，提供 WAV 層級短 crossfade 縫合以保留未重繪區段無損音質。

---

## 6. 不確定項清單（待驗證）

| 項目 | 說明 | 驗證方式 |
|---|---|---|
| 1. `xl-sft` 120–210s + CFG 7.0 顯存峰值 | 非 turbo 開 CFG 為 `batch=2`（**待驗證**） | Phase 3 下載模型後依序實測 30s / 120s / 210s VRAM 峰值 |
| 2. `matchering 2.0.6` + `numpy 2.5.5` 執行期 | `cp314` wheel 存在但未實測 `mg.process()`（**待驗證**） | Phase 4 以短測試 WAV 實跑 `mg.process()` |
| 3. `repaint` 中文咬字與接縫自然度 | 需實測整首詞 vs 局部詞與縫合邊界（**待驗證**） | Phase 5 固定 15–20 秒副歌實聽 A/B 比較 |
| 4. R&B 新 tags 與 Ad-libs 模型遵循度 | 需人耳聽感確認（**待驗證**） | Phase 1–2 完成後用固定專案實跑盲聽 |
