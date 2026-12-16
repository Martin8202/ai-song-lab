# ai-song-lab 🎵

> 個人 AI 音樂實驗專案：復刻「填問卷 → 產出專屬歌曲」的線上客製化服務，用**已訂閱的 AI CLI 與本機 GPU**打造完整管線，並以同一份歌詞橫向實測**閉源（Suno、Gemini Lyria）**與**開源／開放權重（MiniMax Music 3、ACE-Step 1.5）**的真實落差。

---

## 實測結論（TL;DR）

經過多輪寫詞調校、本機顯卡跑圖與跨模型同一份歌詞的橫向實測，總結出四個核心結論：

1. **閉源比開源好很多，特別在「耳朵的捕捉度」**：開源模型拿來做純配樂、背景音尚可應付；但若目標是寫一首**旋律抓耳、人聲動聽的完整歌曲**，目前閉源模型仍明顯領先，開源還無法超越。
2. **整體聽感排序：`Suno > MiniMax > Lyria`**（本機開源 `ACE-Step 1.5` 速度快、可完全免費離線跑，但旋律記憶點與副歌爆發力仍不及前三者）。
3. **「歌詞」與「音樂」必須拆成兩套流程進行**：先透過問卷＋LLM 產出結構工整的歌詞並經人工審核微調，再將定稿歌詞與英文風格配方（Style Prompt）送入音樂模型，成品貼合度與節奏穩定度遠勝單靠音樂模型一句話自動生成。
4. **未來可行的混合方向**：先由閉源模型產出抓耳的歌曲原型（Prototype），再接上開源工具／模型進行分軌、混音、換聲（Seed-VC／RVC）或後續修改，兼顧聽感上限與客製彈性。

---

## 這套系統目前可以做到什麼？

不需要任何付費 API Key（寫詞走已訂閱的 CLI，作曲跑在本機顯卡或手動匯入），已具備端到端運作能力：

- **問卷驅動寫詞／純配樂規劃與審核（`brief.py` + `app/main.py`）**
  - 支援雙模式：**唱歌（`vocal`）** 與 **純背景音樂（`instrumental`／BGM）**；提供 Markdown 問卷範本（`docs/brief_template.md`、`docs/bgm_brief_template.md`）與輕量 Streamlit 工作台（`app/main.py`）。
  - 自動呼叫 `claude_code`、`antigravity`（或 `manual` 手動貼上）產出帶段落標籤的歌詞／編曲結構與英文 Style Prompt；內建 12 種歌曲曲風（`GENRE_MAP`）＋ 6 種純配樂曲風（`BGM_GENRE_MAP`）與格式 Linter。
  - **閉源一鍵匯出（`core/exporters.py` + `brief.py export`）**：定稿後自動編譯成 **Suno Custom**、**MiniMax Music**、**Gemini Lyria** 三份專屬貼上包（網頁面板自帶一鍵複製按鈕）。
- **多引擎本機作曲與閉源音檔匯入（`run.py` + `core/music_engine.py`）**
  - 保留完整本機開源生成：`ace_step`（`draft`／`studio`）、`comfyui_ace`（XL SFT + 4B LM）、`comfyui_minimax`（MiniMax Music 3 + 8B LLM）、`jam`。
  - 支援 `--import-audio <檔案> --import-label suno`（相容舊參數 `--import-lyria`），可直接把閉源網頁下載的原型歌拉回本機做分軌混音或換聲。
- **分軌精修、換聲與盲聽評比（`core/voice_pipeline.py`）**
  - Demucs 人聲伴奏分離 → 選配換聲（`none` 保留原唱／`seed_vc` 零樣本 10–30 秒參考音／`rvc` Applio 模型），支援自動八度移調與伴奏同步移調。
  - FFmpeg 分軌精修混音鏈（高通、去齒音、EQ、壓縮、空間殘響、伴奏人聲頻段避讓）＋ `-14 LUFS` 響度標準化。
  - 自動產出 `compare.md` 盲聽打分表，以及 60 秒無 metadata 試聽切片。

### 主流程

```text
brief.md（填問卷）
   │  python brief.py lyrics <專案>          ← Claude / agy / Gemini / 手動貼上
   ▼
lyrics.md（人工審核、直接改字）
   │  python brief.py approve <專案>
   ▼
lyrics.json（定稿歌詞 + 英文 Style Prompt + BPM）
   │  python run.py <專案> --engines <引擎>
   ├─► ace_step        (本機 diffusers：XL turbo / XL SFT)  ─┐
   ├─► comfyui_ace     (本機 ComfyUI：XL SFT + 4B LM)       ─┤
   ├─► comfyui_minimax (本機 ComfyUI：MiniMax Music 3 + 8B) ─┼─► raw/*.wav | *.flac
   ├─► jam             (本機實驗：SUTD JAM)                 ─┤
   └─► lyria_import    (手動匯入 Gemini Lyria 音檔)         ─┘
                                                                  │
                                 Demucs 拆軌 → 換聲（選配）→ FFmpeg 混音 → -14 LUFS
                                                                  ▼
                                                   final/*.wav ＋ compare.md 盲聽表
```

---

## 實驗過程紀錄

整個實驗依序走過四個階段，每次改動皆以實際生成與聽感對照驗證：

### 階段一：問卷寫詞與華語 R&B 結構優化
- 實測 **Claude Code** 與 **Antigravity** 照 JSON 規格寫詞：兩者皆可穩定輸出結構化結果，Claude 版句長較工整、畫面感較強。
- 參考商業客製歌曲的段落規律，重構華語 R&B 的寫詞提示詞（固定段落結構、每行字數上限、單一押韻與溫暖系 Style Prompt），並加入斷句合併器（`--merge-lines`）做 A/B 測試，避免模型因行長參差導致節奏崩壞。

### 階段二：本機 ACE-Step 1.5 跑通、顯存調校與 ComfyUI 升級
- **硬體環境**：Windows 11、RTX 5060 Ti 16GB（Blackwell）、RAM 32GB、Python 3.14、`torch 2.11+cu128`、`diffusers 0.43`。
- **踩坑與解法**：
  - **50 系列顯卡相容**：必須使用 CUDA 12.8 以上的 PyTorch（`cu128`）；Seed-VC 官方鎖定的 torch 2.4 無法直接跑，需改用獨立 Python 3.10 venv 並改裝 `cu128` 版。
  - **RAM 被吃爆**：`enable_model_cpu_offload()` 會把 10.5 GB 模型常駐系統 RAM 導致中斷；16GB 顯卡其實放得下 turbo 整套模型，改為預設 `pipe.to("cuda")`。
  - **長歌 VAE OOM**：`diffusers 0.43` 的 `AceStepPipeline` 預設沒開 VAE tiling，120 秒就吃滿 16GB；加上 `pipe.vae.enable_tiling()` 後，210 秒完整歌曲穩定壓在 14GB 內。
- **品質升級（ComfyUI）**：diffusers 版缺少 4B 結構規劃 LM，因此新增 `comfyui_ace` 呼叫本機 ComfyUI 跑 **ACE-Step 1.5 XL SFT（50 steps）+ 4B LM**，實測 sampler `cfg=5.5` 質感最自然（拉高反而讓旋律僵硬）。
- **參考音訊驗證**：撰寫獨立腳本 `scripts/test_reference_audio.py` 測試 timbre 參考音訊，確認 ComfyUI 舊節點 `ReferenceTimbreAudio` 會在參考音結束後（約第 14 秒）補靜音 latent 導致崩成雜訊，故不納入主流程。

### 階段三：本機導入 MiniMax Music 3（開放權重）
- 透過本機 ComfyUI 串接 **MiniMax Music 3**（DiT FP16 + 8B 結構編碼器 + 分段 VAE 解碼），依官方建議實作三段式 Caption（`Global Metadata` / `Vocal Details` / `Arrangement`）並將段落標籤正規化（移除編號），讓本機可免費產出長達 3 分半的華語歌曲。

### 階段四：同詞跨模型橫向實測（閉源 vs 開源）
- 將專案定稿的同一份華語 R&B 歌詞與 `style_prompt`，分別輸入 **Suno**（Custom 模式 `v5-mini`／`v5.5` 試聽）、**本機 MiniMax Music 3**、**Google Gemini Lyria** 與 **本機 ACE-Step 1.5** 進行盲聽與對照，歸納出開頭的四項核心結論。

---

## 測試效果對照

### 1. 各模型聽感與實務表現對照

| 模型 | 類型 | 執行方式 | 實測表現與優缺點 |
|---|---|---|---|
| **[Suno](https://suno.com/)** | 閉源商業 | 網頁版（Custom 模式） | **聽感第一**。旋律抓耳度、副歌推進感與流行人聲自然度明顯領先；缺點是無官方公開 API、免費方案下載額度為 0，需付費才能下載音檔或商用。 |
| **[MiniMax Music](https://www.minimax.io/audio)** | 開放權重／商業 | 本機 ComfyUI（免費）或網頁／API | **聽感第二（開源／開放權重組表現最佳）**。8B 結構規劃對中文咬字與華語流行語感掌握佳，本機可無限制輸出無損檔；但副歌記憶點與編曲細膩度仍略遜 Suno。 |
| **[Google Lyria（Gemini）](https://gemini.google.com/)** | 閉源商業 | Gemini App／網頁手動匯入 | **聽感第三**。音色與編曲乾淨、不需額外音樂訂閱（走既有 Gemini 額度）；但中文流行歌曲的抓耳度不及 Suno 與 MiniMax，且單次生成有長度限制、需手動匯入。 |
| **ACE-Step 1.5** | 開源（MIT） | 本機 diffusers / ComfyUI | **速度最快、最省資源的本機基準**（XL turbo 18 秒出 210 秒整首歌，XL SFT + 4B LM 質感有提升）。做純配樂或草稿堪用，但人聲流行歌曲的旋律吸引力明顯落後閉源。 |

### 2. 本機硬體效能實測（RTX 5060 Ti 16GB、RAM 32GB）

| 測試項目 | 實測數據 |
|---|---|
| ACE-Step 1.5 XL turbo，30 秒（8 steps） | 約 2 秒 |
| ACE-Step 1.5 XL turbo，120 秒（8 steps） | 約 6 秒，VRAM 峰值 14.3 GB |
| ACE-Step 1.5 XL turbo，210 秒完整歌曲（8 steps） | 約 18 秒，VRAM 峰值 13.5–13.9 GB |
| ComfyUI ACE-Step 1.5 XL SFT + 4B LM（50 steps） | 結構與細節優於 turbo，`cfg=5.5` 表現最佳 |
| ComfyUI MiniMax Music 3（分段 VAE 解碼） | 16GB 顯卡可穩定跑完完整華語長歌 |

完整環境建置與踩坑紀錄見 [`docs/ENV_REPORT.md`](docs/ENV_REPORT.md)、[`docs/plan-rnb-quality-upgrade.md`](docs/plan-rnb-quality-upgrade.md) 與 [`docs/plan-competitor-insights.md`](docs/plan-competitor-insights.md)。

---

## 快速開始

```powershell
# 1. 建立輕量環境（免 GPU，只需寫詞＋匯出給 Suno / MiniMax / Lyria 裝這樣就夠）
py -3.14 -m venv D:\venvs\ai-song-lab
D:\venvs\ai-song-lab\Scripts\activate
pip install -r requirements.txt
copy config.example.yaml config.yaml
python tests\test_core.py                       # 單元測試，不需 GPU

# （選配）若要在本機 GPU 跑開源作曲（ACE-Step）或 Demucs 拆軌換聲，再加裝：
# pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
# pip install -r requirements-gpu.txt

# 2A. 網頁工作台（推薦：填問卷 → 改詞 → Suno / MiniMax / Lyria 一鍵複製）
streamlit run app\main.py

# 2B. 或用 CLI 流程（唱歌用 brief_template.md；純配樂用 bgm_brief_template.md）
mkdir projects\my_song
copy docs\brief_template.md projects\my_song\brief.md
python brief.py lyrics  projects\my_song --provider claude_code   # 或 antigravity / manual
python brief.py approve projects\my_song                          # 存成 lyrics.json 並自動產出 export/
python brief.py export  projects\my_song                          # 重新匯出 Suno / MiniMax / Lyria 貼上包
```

常用本機生成與後製參數：

```powershell
python run.py projects\my_song                                    # 本機 ACE-Step 生成（特別適合純配樂）
python run.py projects\my_song --engines comfyui_minimax          # 透過本機 ComfyUI 跑 MiniMax Music 3
python run.py projects\my_song --engines comfyui_ace              # 透過本機 ComfyUI 跑 ACE-Step XL SFT + 4B LM
python run.py projects\my_song --import-audio suno.mp3 --import-label suno --voice seed_vc  # 閉源原型匯入換聲
python run.py projects\my_song --voice-only --shift -2            # 不重新作曲，只換聲並移調
```

換電腦建置時，可將 [`docs/NEW_MACHINE_PROMPT.md`](docs/NEW_MACHINE_PROMPT.md) 直接貼給 AI coding agent 照步驟還原環境。

### 寫詞 AI 設定說明（不需額外 API Key）

本工具產出歌詞與風格 Prompt 時，**消耗的是你已訂閱的本機 AI CLI 額度**（或完全免費的 `manual` 手動模式）：

| 模式 | 需要安裝的指令 | 說明 |
|---|---|---|
| `manual`（最簡單） | **免安裝** | 複製工具產出的提示詞貼給任何聊天網頁（ChatGPT／Claude／Gemini），再把回傳的 JSON 貼回解析即可。 |
| `claude_code` | `claude` | 先安裝並登入 Claude Code CLI（憑證過期時執行 `claude auth login`），透過 `claude -p`（stdin）呼叫。 |
| `antigravity` | `agy` | 先安裝並登入 Antigravity CLI，透過 `agy --disable-slash-commands --effort medium -p` 呼叫。 |

可在 `config.yaml` 的 `llm.provider` 設定預設值；Streamlit 面板也會自動偵測本機已安裝的 CLI 並標示狀態。

### 閉源音樂生成網站（匯出貼上目標）

- **Suno（推薦寫歌）**：https://suno.com/ （Create → 打開 Custom 模式貼上 Title、Styles、Lyrics）
- **MiniMax Audio / Music**：https://www.minimax.io/audio
- **Google Gemini（Lyria）**：https://gemini.google.com/

---

## 支援的模型一覽

| 角色 | 模型 | 執行方式 | 授權／備註 |
|---|---|---|---|
| 寫詞 | Claude Code / Antigravity / Gemini CLI | 已訂閱 CLI / 手動 | 依各服務條款 |
| 作曲 | ACE-Step 1.5 XL（turbo / SFT + 4B LM） | 本機 diffusers / ComfyUI | MIT |
| 作曲 | MiniMax Music 3 | 本機 ComfyUI | Community License（開放權重，商用需標示） |
| 作曲 | Gemini Lyria | Gemini App 手動匯入 | Google 條款，含 SynthID 浮水印 |
| 作曲 | JAM（實驗） | 本機 | 僅限非商業 |
| 換聲 | Seed-VC | 本機，10–30 秒參考音 | 見原 repo |
| 換聲 | Applio（RVC） | 本機，需訓練 `.pth` | MIT |

---

## 目前進度

- [x] Markdown 問卷 → LLM 寫詞 → 人工審核流程與歌詞 Linter
- [x] Claude Code、Antigravity 寫詞實測與華語 R&B 結構優化
- [x] ACE-Step 1.5 本機作曲（diffusers `draft`/`studio` 與 ComfyUI `XL SFT + 4B LM`）
- [x] MiniMax Music 3 本機 ComfyUI 串接與實測
- [x] Suno / MiniMax Music 3 / Gemini Lyria / ACE-Step 1.5 跨模型橫向對比與結論
- [x] FFmpeg 分軌精修混音鏈與 60 秒無 metadata 試聽切片
- [ ] Seed-VC / RVC 換聲實測（未來結合閉源原型＋開源後製）
- [ ] JAM（選配）

---

## 目錄結構

```text
requirements.txt                    輕量核心依賴（免 GPU，寫詞／匯出／Streamlit 面板）
requirements-gpu.txt                選配 GPU 依賴（ACE-Step diffusers、Demucs）
brief.py                            問卷 md → 寫詞/BGM規劃 → 審核 → export 閉源貼上包
run.py                              本機作曲 / --import-audio 閉源音檔匯入 / 分軌混音換聲
app/main.py                         輕量 Streamlit 工作台（唱歌/BGM 雙模式＋三家一鍵複製）
config.example.yaml                 設定檔範本（實際設定存於 config.yaml，不進版控）
core/schema.py                      資料模型（vocal / instrumental）、12 種歌曲＋6 種 BGM 曲風
core/lyrics_engine.py               作詞與純配樂規劃 prompt、呼叫各家 CLI、JSON 解析與 Linter
core/exporters.py                   閉源格式編譯器（Suno / MiniMax / Lyria 貼上包）
core/music_engine.py                ace_step / comfyui_ace / comfyui_minimax / jam / import_audio
core/voice_pipeline.py              Demucs → Seed-VC / RVC → FFmpeg 分軌精修混音 → -14 LUFS
scripts/test_reference_audio.py     獨立驗證 ACE-Step 參考音訊（timbre）穩定度
tests/test_core.py                  核心模組單元測試（不需 GPU）
docs/                               規劃書、唱歌與 BGM 問卷範本、環境實證與實驗紀錄
projects/ voices/                   個人故事、歌詞、音檔與聲音模型（已 gitignore，不會上傳）
```

## 隱私保護

`projects/`（個人故事、歌詞、音檔）、`voices/`（個人聲音模型）、`config.yaml` 皆列於 `.gitignore`，不會提交至 GitHub。範例與測試僅使用去識別化的假資料。
