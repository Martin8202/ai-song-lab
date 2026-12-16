# 計畫：整合 ACE-Step 1.5 實測結論與競品分析（plan-competitor-insights）

> 狀態：**已實作 Phase A–D**（2026-12-08，使用者拍板：換新段落結構、溫暖詞完全取代、studio 走 ComfyUI、sampler cfg 5.5、參考檔 original_preview.mp3 只做 timbre）
> 前置：`docs/plan-rnb-quality-upgrade.md` 的 Phase 1–3 已由其他工具實作。工作區有 7 個檔案尚未 commit，測試全過。

---

## 1. 目標與範圍

**要做**：把 ACE-Step 實測結論和競品試聽檔的結構分析寫進專案，包含：
- 寫詞模板
- Style Prompt
- draft / studio 雙模式參數
- 參考音訊驗證腳本
- 試聽切片（同時清除 metadata）

**明確不做**：
- 不串接任何商業音樂 API（只確認介面可以抽換，不寫實作）。
- 不用 `task_type="cover"` 搭配競品試聽檔當 `src_audio`。理由：cover 會沿用來源的旋律和結構，等於翻唱付費服務的作品。只做 timbre（音色／風格）參考。
- 不使用從競品 metadata 讀到的歌詞內容，只取它的「結構規則」：段落、行數、字數、押韻。
- 不改 Streamlit UI。
- 不加押韻自動檢查。中文押韻要另外裝 pypinyin，先只寫進 prompt 規則。

---

## 2. 現狀落差（唯讀掃描結果）

| # | 需求 | 現狀（檔案） | 落差 |
|---|---|---|---|
| 1a | draft/studio 雙模式 | `music_engine.py` `DEFAULT_ACE_PRESETS` 已有 | **已完成**。studio 的 `guidance_scale=7.0`，需求是 5.5–6.0 |
| 1b | 兩組 CFG 分開 | diffusers 路徑只有 sampler 的 `guidance_scale` | **diffusers 沒有 5Hz LM**（4B 結構規劃），所以也沒有 text `cfg_scale`。那是 ComfyUI 才有的參數 |
| 1c | Duration 對齊歌詞長度 | `build_lyrics_prompt` 有字數預算 | 沒有反向檢查「歌詞字數和秒數是否相符」 |
| 1d | BPM/Key 數值和文字一致 | `base_style_prompt` 只加 `{bpm} BPM` | Key 沒寫進文字（`keyscale` 只傳數值） |
| 2 | 棄用 ComfyUI ReferenceTimbreAudio | 專案沒用到 | 只要寫進文件。根因已查明：該節點會把參考音當成 cover 的 `src`，參考音結束後補靜音 latent，所以第 14 秒之後崩成雜訊 |
| 3 | 引擎可抽換 | `run.py` 用 `getattr(music_engine, e)` 分派 | 介面形狀已經對了。還差：argparse `choices`、`EngineName` 寫死，`ace_step` 的 CLI 覆寫用 if 判斷 |
| 4a | 寫詞結構 | R&B `structure_hint` 用 intro／pre-chorus／bridge＋括號 Ad-libs | 和新需求（Verse1–3／Chorus×3／Outro、6 行、8–12 字、單一押韻、不用括號）**直接衝突** |
| 4b | 斷句合併器 | 無 | 新增（可開關） |
| 5 | 溫暖系 Style Prompt | R&B tags 已有 Rhodes、warm analog，也有 finger snaps、runs | 換成新的核心詞；`contemporary`、`punchy` 會讓音色變亮（v3–v6 實測過） |
| 6 | 參考音訊驗證腳本 | 無 | 新增 `scripts/test_reference_audio.py`（diffusers，`reference_audio` timbre） |
| 7 | 無損內部格式 | raw／final 都是 wav；`master_loudnorm` 輸出 16-bit | 大致符合；final 可改成 24-bit（選做） |
| 8 | 試聽切片＋剝除 metadata | 無 | 新增 `make_preview()`：60.00s、48kHz、128k MP3、64 碼 hash 檔名、`-map_metadata -1` |

---

## 3. 架構圖（改完後）

```
[brief.md] -> brief.py -> lyrics_engine.build_lyrics_prompt
                              |  (Phase B: 新段落/6行/8-12字/單韻)
                              v
                     [External: claude/agy CLI]
                              |
                         [lyrics.json]
                              |
        +---------------------+----------------------+
        | run.py  --engines <name>  --quality        |
        |         --merge-lines (Phase B, A/B)       |
        +---------------------+----------------------+
                              | getattr(music_engine, name)
          +-------------------+-------------------+
          v                   v                   v
   +-------------+    +----------------+   +--------------+
   | ace_step    |    | comfyui_ace    |   | <future api> |
   | (diffusers) |    | (Phase D, 選)  |   | minimax/suno |
   +------+------+    +-------+--------+   +------+-------+
          |   [External: HF]  | [External: ComfyUI :8188]
          v                   v                   v
                     [raw/*.wav | *.flac]
                              |
                              v
                 +--------------------------+
                 | voice_pipeline.run       |
                 | Demucs -> VC -> mix      |
                 +------------+-------------+
                              v
                     [final/*.wav (lossless)]
                              |
                              v  (Phase A)
                 +--------------------------+
                 | preview.make_preview     |
                 | ffmpeg -map_metadata -1  |
                 +------------+-------------+
                              v
              [previews/<64hex>.mp3  60s 128k]

 [scripts/test_reference_audio.py] (Phase C, 獨立驗證，不進主流程)
   ref.wav(自有) -> AceStepPipeline(reference_audio) -> scratch wav
```

---

## 4. 流程圖（分階段）

```
Phase A  試聽切片＋metadata 清除（無 GPU、風險最低）
 1. 讀 final wav                 --> make_preview()   core/preview.py
 2. 切 60.00s、48k、128k MP3      --> _ffmpeg()        core/voice_pipeline.py
    -map 0:a -map_metadata -1
    -map_chapters -1 -id3v2_version 0
 3. 以 secrets.token_hex(32) 命名  --> make_preview()   core/preview.py
 4. CLI：run.py --preview         --> main()           run.py
    4a. [例外] 音檔 < 60s        --> 照實際長度切，印警告

Phase B  寫詞模板＋斷句器
 1. R&B 段落改 Verse1-3/Chorus/Outro --> GENRE_MAP     core/schema.py
 2. 規則：6行/段、8-12字、單一押韻    --> build_lyrics_prompt  lyrics_engine.py
 3. lint 加：每段行數≠6、字數超出   --> lint_lyrics()  lyrics_engine.py
 4. 斷句合併器（只在送模型前套用） --> merge_short_lines() lyrics_engine.py
    4a. --merge-lines 開才套用     --> ace_step()     music_engine.py
 5. 同步文件                       --> GENRE_GUIDE.md

Phase C  Style Prompt＋參數對齊
 1. R&B tags 換溫暖核心詞          --> GENRE_MAP      core/schema.py
 2. 文字補上 Key（與 keyscale 一致）--> base_style_prompt lyrics_engine.py
 3. studio cfg 7.0 -> 6.0           --> DEFAULT_ACE_PRESETS music_engine.py
 4. 字數 vs 秒數不符時警告           --> lint_lyrics()  lyrics_engine.py
 5. 參考音訊腳本（timbre，非 cover）--> scripts/test_reference_audio.py
    5a. 檢查第 14s / 30s 後是否崩音 --> 頻譜平坦度＋RMS 斷崖偵測（同腳本）

Phase D  （選做，需拍板）studio 改走 ComfyUI
 1. 組 API prompt（含 4B LM）      --> comfyui_ace()  music_engine.py
 2. POST /prompt、輪詢 /history     --> comfyui_ace()  music_engine.py
    2a. [例外] ComfyUI 沒開        --> 明確錯誤訊息＋啟動指令
 3. 下載 flac 到 raw/               --> comfyui_ace()  music_engine.py
```

沒涵蓋或不確定的地方：
- diffusers 的 `reference_audio`（timbre）在 SFT 上能不能穩定跨過第 30 秒，要 Phase C 實測才知道。
- 單一押韻規則 LLM 會不會遵守，要靠人看。

---

## 5. 關鍵設計決策

| 決策 | 選擇 | 理由 | 放棄 |
|---|---|---|---|
| 引擎抽換 | 沿用「每個引擎一個函式 + `getattr` 分派」 | 已經是 adapter 形狀，介面固定為 `(brief, lyr, out_dir, cfg) -> list[Path]` | Provider 類別階層（目前只有一個實作，是多餘的抽象） |
| 斷句合併器 | 只在送進模型前套用，不改 `lyrics.json` | 保留審核後的原稿，方便 A/B 比較 | 直接改寫歌詞檔 |
| 試聽 hash | `secrets.token_hex(32)` | 標準函式庫，64 碼，不可預測 | UUID（只有 32 碼） |
| 參考音訊 | 只用 `reference_audio`（timbre） | 學音色和質感，不複製旋律 | `task_type="cover"`＋競品 `src_audio` |
| 押韻檢查 | 只寫在 prompt | 不加 pypinyin 依賴 | 自動押韻 lint |

---

## 6. 需要你拍板

1. **R&B 段落要整個換掉嗎？** 新結構沒有 `[bridge]`，「心底的話」要放進 Verse 3。另外括號 Ad-libs 也要拿掉，這是上一輪計畫特地加進去的。
2. **溫暖核心詞要完全取代現有 R&B tags，還是只取代裡面的 `contemporary`、`punchy`、`finger snaps`？**
3. **studio 走哪條路？**
   - (a) 維持 diffusers：沒有 4B LM、要 cpu_offload，RAM 會吃緊，210s 還沒實測。
   - (b) 加 ComfyUI 引擎（Phase D）：有 4B LM 和 text `cfg_scale`，今天已實測 210s 約 2 分鐘，但 ComfyUI 要開著。
4. **studio sampler cfg 預設值**：5.5 還是 6.0？
5. **參考音訊腳本的測試檔**：建議用你自己的 Gemini v1《拾年以後》，或其他你有權使用的音檔，不用競品試聽檔。
6. **工作區未 commit 的 7 個檔案**（其他工具改的）：要先 commit 成一版，再開始這次修改嗎？

---

## 7. 每階段驗證指令

```powershell
$PY = "D:\enviremoent_python\my-forever-songs\Scripts\python"
# 全部階段
& $PY tests\test_core.py

# Phase A：metadata 必須全空、規格正確
& $PY run.py projects\<x> --voice-only --voice none --preview
ffprobe -v error -show_entries format=duration,bit_rate:format_tags:stream=sample_rate,channels -of default=nw=1 projects\<x>\previews\<hash>.mp3
#   預期：duration=60.000000、bit_rate≈128000、sample_rate=48000、channels=2、沒有任何 TAG: 行

# Phase B：lint 對 6 行／8–12 字的違規會警告；--merge-lines 前後歌詞送模型的內容不同
& $PY brief.py lyrics projects\<x> --provider manual   # 檢查 prompt.md 內的新規則

# Phase C：參考音訊無崩音
& $PY scripts\test_reference_audio.py --ref <自有音檔> --lyrics projects\<x>\lyrics.json --seconds 65
#   預期：輸出每 5 秒的 RMS 和頻譜平坦度；任一段平坦度 > 0.5 或 RMS 掉 20 dB 以上，就判定崩音
```

---

## 8. 實作結果與偏差（2026-12-08）

| 計畫 | 實際 | 偏差 |
|---|---|---|
| `core/preview.py` 新檔 | `make_preview()` 放進 `core/voice_pipeline.py`（共用 `_ffmpeg`） | 少一個檔案 |
| 剝除 metadata | `-map_metadata -1 -map_chapters -1 -id3v2_version 0 -write_id3v1 0 -fflags +bitexact`；保留 Xing 標頭 | Xing 只含編碼器名稱 `Lavf`，保留它長度才精準 60.000s（拿掉會變 60.024s） |
| R&B 段落 | `GENRE_MAP` 改 Verse1–3／Chorus×3／Outro、6 行、8–12 字、單一押韻、禁括號 | 無 |
| Style tags | 溫暖核心詞取代；`intimate close-mic Mandarin vocal` 不寫性別 | 性別由問卷 `VOCAL_TAG` 自動補，避免女聲歌被寫死成 male |
| lint | 非標準標籤、任何括號、每段≠6 行、每行 <8 或 >12 字、style_prompt BPM 與 bpm 不符、字數過少（Duration 太長）都會警告 | 押韻不檢查（依計畫） |
| 斷句器 | `merge_short_lines()` + `run.py --merge-lines`，ace_step 與 comfyui_ace 都支援 | 無 |
| Phase D | `music_engine.comfyui_ace()` + `build_comfy_prompt()`，stdlib urllib 呼叫 ComfyUI API | 無 |
| studio cfg | diffusers preset 與 comfyui_ace 皆 5.5；comfyui_ace 另有 `text_cfg_scale: 2.0` | 無 |
| 參考音訊腳本 | `scripts/test_reference_audio.py`，同 seed 跑無參考／有參考對照 | 預設用 turbo（sft diffusers 模型要 cpu_offload，RAM 風險高） |
