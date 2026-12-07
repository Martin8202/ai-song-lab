# ai-song-lab 🎵

> 個人 AI side project：填一份問卷，讓 AI 寫詞、AI 作曲，做出一首送給家人的專屬歌曲，順便實測不同 AI 音樂模型的效果。

以「填問卷就能收到一首專屬歌曲」的線上服務為靈感，用**已訂閱的 AI 與本機 GPU**自己做一套，重點放在比較：

- **寫詞**：Claude Code、Antigravity（agy）、Gemini CLI，誰寫的中文歌詞比較好唱？
- **作曲**：本機開源的 ACE-Step 1.5，和 Google Gemini 的 Lyria，誰的成品比較好聽？
- **換聲**（選配）：用 Seed-VC 把歌手換成自己的聲音。

不需要任何 API key：寫詞走訂閱的 CLI，作曲跑在本機顯卡上。

## 流程

```
brief.md（填問卷）
   │  python brief.py lyrics <專案>          ← Claude / agy / Gemini / 手動貼上
   ▼
lyrics.md（人工審核、直接改字）
   │  python brief.py approve <專案>
   ▼
lyrics.json
   │  python run.py <專案>
   ├─► ACE-Step 1.5（本機 GPU）──┐
   └─► Gemini Lyria（手動匯入）──┴─► raw/*.wav
                                        │ 換聲（none / seed_vc / rvc）＋ -14 LUFS
                                        ▼
                             final/*.wav ＋ compare.md 盲聽打分
```

## 實測結果（RTX 5060 Ti 16GB、RAM 32GB）

| 項目 | 結果 |
|---|---|
| ACE-Step 1.5 XL turbo，30 秒 | 去噪 8 步約 2 秒 |
| ACE-Step 1.5 XL turbo，120 秒 | 約 6 秒，顯存峰值 14.3 GB |
| ACE-Step 1.5 XL turbo，210 秒（完整一首） | 約 18 秒，顯存峰值 13.5–13.9 GB |
| 寫詞：Claude Code / Antigravity | 兩者都能照格式回傳 JSON；Claude 版句長較穩定、畫面感較強 |

踩過的坑與解法：

- **模型放系統 RAM 會被吃爆**：`enable_model_cpu_offload()` 讓 10.5 GB 模型常駐 RAM。16 GB 顯卡放得下整套模型，改成 `pipe.to("cuda")`。
- **長歌 VAE 解碼吃滿顯存**：diffusers 0.43 的 `AceStepPipeline` 沒有預設開啟 VAE tiling，120 秒就吃滿 16 GB。加上 `pipe.vae.enable_tiling()` 後，210 秒峰值降到約 14 GB。
- **50 系列顯卡**：一定要用 CUDA 12.8 以上的 torch（`cu128`）；Seed-VC 官方鎖定的 torch 2.4 不能用。

完整紀錄見 [`docs/ENV_REPORT.md`](docs/ENV_REPORT.md)。

## 快速開始

```powershell
# 1. 環境（venv 建議放在 OneDrive 之外）
py -3.14 -m venv D:\venvs\ai-song-lab
D:\venvs\ai-song-lab\Scripts\activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
copy config.example.yaml config.yaml
python tests\test_core.py                       # 自我檢查，不需 GPU

# 2. 填問卷
mkdir projects\my_song
copy docs\brief_template.md projects\my_song\brief.md   # 打開填寫

# 3. 寫詞 → 審核 → 作曲
python brief.py lyrics  projects\my_song --provider claude_code   # 或 antigravity / gemini_cli / manual
python brief.py approve projects\my_song                          # 改完 lyrics.md 後執行
python run.py projects\my_song
```

常用參數：

```powershell
python run.py projects\my_song --import-lyria song.mp3     # 匯入 Gemini app 產的歌
python run.py projects\my_song --voice seed_vc             # 換成自己的聲音（需參考音）
python run.py projects\my_song --voice-only --shift -2     # 不重新作曲，只換聲並移調
```

換電腦時，把 [`docs/NEW_MACHINE_PROMPT.md`](docs/NEW_MACHINE_PROMPT.md) 貼給 AI coding agent，就能照同樣步驟建置。

## 支援的模型

| 角色 | 模型 | 執行方式 | 授權 |
|---|---|---|---|
| 寫詞 | Claude Code / Antigravity / Gemini CLI | 訂閱的 CLI | 依各服務條款 |
| 作曲 | ACE-Step 1.5 XL turbo | 本機，diffusers | MIT |
| 作曲 | Gemini Lyria | Gemini app 手動生成後匯入 | Google 條款，含 SynthID 浮水印 |
| 作曲 | JAM（實驗） | 本機 | 僅限非商業 |
| 換聲 | Seed-VC | 本機，10–30 秒參考音 | 見原 repo |
| 換聲 | Applio（RVC） | 本機，需訓練 | MIT |

曲風共 12 種（華語抒情、R&B、民謠、古風、粵語流行、爵士……），對照表在 `core/schema.py` 的 `GENRE_MAP`，寫法說明見 [`docs/GENRE_GUIDE.md`](docs/GENRE_GUIDE.md)。

## 目前進度

- [x] Markdown 問卷 → 寫詞 → 人工審核
- [x] Claude Code、Antigravity 寫詞實測
- [x] ACE-Step 本機作曲，210 秒完整歌曲、一次多版本
- [ ] Gemini Lyria 匯入比較
- [ ] Seed-VC 換聲實測
- [ ] JAM、RVC（選配）

## 目錄

```text
brief.py                 問卷 md → 寫詞 → 審核 lyrics.md → lyrics.json
run.py                   作曲＋後製 CLI（GPU 重活都在這裡）
core/schema.py           資料模型、曲風對應表 GENRE_MAP
core/lyrics_engine.py    作詞 prompt、呼叫各家 CLI、解析 JSON
core/music_engine.py     ace_step / jam / lyria_import
core/voice_pipeline.py   Demucs → Seed-VC / RVC → FFmpeg 混音
app/main.py              （舊）Streamlit 版問卷，可不用
docs/                    規劃、安裝、建置紀錄、問卷範本
projects/ voices/        個人故事、歌詞、音檔與聲音模型（已 gitignore，不會上傳）
```

## 隱私

`projects/`（故事、歌詞、音檔）、`voices/`（聲音模型）、`config.yaml` 都在 `.gitignore`，不會進到 repo。範例只用去識別化的假資料。
