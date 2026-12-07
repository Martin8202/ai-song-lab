# 個人專屬客製化歌曲系統規格書（Self-Hosted Forever Songs）

## 1. 專案目標
打造一套可自託管、可復刻、隱私不外流的個人專屬歌曲製作工具。保留直覺的 8 步驟故事引導體驗，並在歌曲生成前導入「樂理編曲規格」與「人工審核閘門」，同時支援地端 AI 作曲與個人音色轉換（RVC）。

---

## 2. 8 步驟問卷與狀態機規格

介面嚴格採「單步引導式」呈現，顯示步驟與完成百分比，並提供「返回」與「下一步」導覽（完整選項清單見 `docs/questionnaire_spec.json`）：

| 步驟 | 進度 | 畫面標題 | 欄位 Key | 規格說明 |
| :--- | :--- | :--- | :--- | :--- |
| 第 1 步 | 13% | 這首歌要送給誰？ | `recipient_role` | 單選（共 23 項，含老婆/妻子、老公/丈夫、父母、子女、長輩、朋友、寵物、自己、其他） |
| 第 2 步 | 25% | 他 / 她叫什麼名字？ | `recipient_name` | 短文字輸入（供歌詞與尾奏點名使用） |
| 第 3 步 | 38% | 是什麼樣的場合？ | `occasion` | 單選（共 18 項，含春節/新年、聖誕節、只想對你說、我愛你、生日、紀念日、求婚、婚禮等） |
| 第 4 步 | 50% | 選擇曲風與人聲 | `genre` / `vocal_gender` | **曲風** 12 選 1；**人聲** 3 選 1（男聲、女聲、給我驚喜） |
| 第 5 步 | 63% | 他 / 她有什麼特別的地方？ | `traits_text` | 多行文字（引導描述個性與日常反差，建議 1～2 句） |
| 第 6 步 | 75% | 分享你們最難忘的回憶 | `memories_text` | 多行文字（引導條列 1～3 個時間軸與關鍵回憶） |
| 第 7 步 | 88% | 來自你心底的話 | `heartfelt_message` | 多行文字（引導寫下核心承諾或祝福） |
| 第 8 步 | 100% | 確認摘要與生成設定 | `delivery_config` | 1. 摘要檢視第 1～7 步<br>2. 作曲引擎多選（`ace_step` / `jam` / `lyria_import`）<br>3. 換聲模式（`none` / `seed_vc` / `rvc`）<br>4. 每引擎版本數、歌曲長度 |
| 第 9 步 | — | 審核歌詞 | `lyrics.json` | 選擇寫詞者（Claude Code / Gemini CLI / 手動貼上）→ 編修歌名、Style Prompt、BPM、歌詞 → 儲存 |

---

## 3. 樂理與作詞引擎規格（Stage 2 & 3）

### 3.1 曲式結構與素材對應（目標時長約 2 分鐘）
- `[Intro]`：前奏，建立曲風主樂器氛圍。
- `[Verse 1]`：主歌一，描寫第 5 步的「個性與反差特質」。
- `[Chorus]`：副歌，點出第 1、3 步的「情感核心與場合主題」。
- `[Verse 2]`：主歌二，依時間軸鋪陳第 6 步的「難忘回憶與里程碑」。
- `[Chorus]`：副歌，編曲厚度升級（加入鼓組、弦樂或和聲）。
- `[Bridge]`：橋段，配器收斂留白，帶出第 7 步的「心底的話」。
- `[Outro]`：尾奏，點出第 2 步的「對象名字」溫柔收尾。

### 3.2 曲風對應表
- 唯一來源：`core/schema.py` 的 `GENRE_MAP`（12 種曲風，單一 BPM、5–8 個英文 tags、語言）。
- 寫法依據與對照表：`docs/GENRE_GUIDE.md`。
- 人聲 tag（male / female vocals）與語言 tag（singing in Mandarin Chinese 等）由程式依問卷自動補上。

### 3.3 台灣繁體中文作詞品質紅線
1. 使用自然道地的台灣繁體中文口語與意象，禁止生硬湊韻或無意義語助詞。
2. 同段落對句字數差控制在 ±2 字內，確保旋律節奏好唱、不趕拍。
3. 段落標籤使用小寫 `[verse] [chorus] [bridge] [outro]`；LLM 只回傳 JSON（title / style_prompt / bpm / lyrics）。
4. 必須在第 9 步人工確認、存成 `lyrics.json` 後，`run.py` 才會執行。

---

## 4. 作曲與換聲規格（Stage 4 & 5）

### 4.1 作曲引擎（`core/music_engine.py`，可多選並列比較）
| 引擎 | 執行方式 | 輸出 |
|---|---|---|
| `ace_step` | diffusers `AceStepPipeline`，`enable_model_cpu_offload()` | `raw/ace_step_<n>.wav`（48kHz） |
| `jam` | 呼叫 jamify repo 的 `inference.py`，逐字時間戳暫用平均分配 | `raw/jam_1.wav` |
| `lyria_import` | Gemini app 手動生成後 `--import-lyria` 匯入 | `raw/lyria_<n>.*` |

### 4.2 換聲（`core/voice_pipeline.py`，選配）
- `none`：只做 loudnorm 到 -14 LUFS，保留原唱。
- `seed_vc`：Demucs 拆軌 → Seed-VC 零樣本（`--f0-condition True`、diffusion steps 40、參考音 1–30 秒）→ 混音。
- `rvc`：Demucs 拆軌 → Applio 推論（`rmvpe`）→ 混音；需事先訓練 `.pth` / `.index`。
- 移調：預設依「原唱性別 vs `voice.my_gender`」自動決定 0 或 ±12；可用 `--shift` 手動覆寫。非八度移調時伴奏同步移調。
- 輸出：`final/<raw>_<mode>.wav`，並在 `compare.md` 新增一列待評分。
