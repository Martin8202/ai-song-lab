# My Forever Songs（自架版）

個人自用的「問卷 → 專屬歌曲」工具，復刻 foreversongs.com 的 8 步驟體驗：
填問卷 → AI 寫詞 → 你審核 → 多個模型作曲比較 → （選配）換成你的聲音。

- 寫詞：用已訂閱的 **Claude Code** 或 **Gemini CLI**，不需 API key
- 作曲：**ACE-Step 1.5**（本機）、**JAM**（本機、非中國團隊、實驗性質）、**Gemini Lyria**（手動匯入）
- 換聲：`none` 保留原唱／`seed_vc` 30 秒參考音／`rvc` 需訓練模型
- 硬體：RTX 5060 Ti 16GB 可跑

完整規劃與架構圖見 [`docs/PLAN.md`](docs/PLAN.md)，安裝見 [`docs/SETUP.md`](docs/SETUP.md)。

## 架構

```
brief.md（填問卷） → brief.json
      ▼
Claude Code / Gemini CLI → lyrics.json
      ▼ lyrics.md 你審核、修改 → brief.py approve
run.py ─┬ ace_step（本機）
        ├ jam（本機）
        └ --import-lyria（Gemini app 下載的檔）
      ▼ raw/*.wav
voice_pipeline：none / seed_vc / rvc
      ▼
final/*.wav（-14 LUFS）＋ compare.md 盲聽打分
```

## 快速開始

```bash
python -m venv .venv && .venv\Scripts\activate      # Mac/Linux: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
copy config.example.yaml config.yaml                # Mac/Linux: cp

# 1. 複製 docs/brief_template.md 到 projects/<專案資料夾>/brief.md 並填寫
python brief.py lyrics "projects/<專案資料夾>"      # 2. 寫詞 → lyrics.md（--provider manual 可不呼叫 CLI）
python brief.py approve "projects/<專案資料夾>"     # 3. 改完 lyrics.md 後確認 → lyrics.json
python run.py "projects/<專案資料夾>"                # 4. 作曲＋後製
python tests/test_core.py                           # 自我檢查（不需 GPU）
```

常用指令：

```bash
python run.py projects/<專案> --engines ace_step jam          # 兩個本機引擎都跑
python run.py projects/<專案> --import-lyria song.mp3          # 匯入 Gemini 產的歌
python run.py projects/<專案> --voice-only --voice seed_vc     # 不重作曲，只換聲
python run.py projects/<專案> --voice seed_vc --shift -2       # 手動移調
```

## 目錄

```text
brief.py                 問卷 md → 寫詞 → 審核 lyrics.md → lyrics.json
docs/brief_template.md   問卷範本
app/main.py              （舊）Streamlit 版問卷，可不用
core/schema.py           資料模型、曲風對應表（GENRE_MAP）
core/lyrics_engine.py    作詞 prompt、呼叫 claude/gemini CLI、解析 JSON
core/music_engine.py     ace_step / jam / lyria_import
core/voice_pipeline.py   Demucs → Seed-VC / RVC → FFmpeg 混音
run.py                   作曲＋後製 CLI
tests/test_core.py       自我檢查
docs/                    PLAN、SETUP、GENRE_GUIDE、問卷規格
voices/ projects/        你的聲音與個人故事（已 gitignore）
```

## 授權提醒（個人使用 OK）

- ACE-Step 1.5：MIT，可商用
- JAM：僅限非商業／娛樂用途
- Lyria：依 Google 條款，輸出含 SynthID 浮水印
- Seed-VC / Applio：使用前請看各自 repo 的 LICENSE
