# 安裝指南（Windows ＋ RTX 5060 Ti）

外部工具各自放在獨立資料夾、獨立 venv，避免 torch 版本互相打架。路徑寫進 `config.yaml`。

```
~/ai/
├── my-forever-songs/   本專案（.venv：streamlit + diffusers + demucs）
├── seed-vc/            換聲（自己的 .venv）
├── jamify/             JAM（自己的 .venv，選配）
└── Applio/             RVC（選配）
```

## 1. 本專案

```bash
git clone <你的 repo> my-forever-songs && cd my-forever-songs
python -m venv .venv && .venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cu128   # 50 系列顯卡需 CUDA 12.8 以上的版本
pip install -r requirements.txt
copy config.example.yaml config.yaml
python tests/test_core.py
```

另外需要：`ffmpeg` 在 PATH 上；`claude` 或 `gemini` CLI 已安裝並登入。

## 2. Seed-VC（換聲，建議）

```bash
cd ~/ai && git clone https://github.com/Plachtaa/seed-vc && cd seed-vc
python -m venv .venv && .venv\Scripts\activate     # 官方建議 Python 3.10
pip install -r requirements.txt
```

第一次執行會自動下載模型。

## 3. 錄參考音（給 Seed-VC）

- 長度：10–30 秒就好。
- 內容：用你自然的音域清唱一段，唱比說好。
- 環境：安靜、不開冷氣，手機離嘴 15–20 公分，不加任何效果。
- 存成 `voices/my_voice_ref.wav`（44.1kHz 或 48kHz）。
- 效果不好時先換一段參考音再試，通常比調參數有用。

## 4. JAM（選配、實驗）

```bash
cd ~/ai && git clone https://github.com/declare-lab/jamify && cd jamify
python -m venv .venv && .venv\Scripts\activate
bash install.sh        # Windows 請用 Git Bash 執行
```

再準備一段想要的曲風參考音（例如 ACE-Step 產出的版本），存成 `voices/jam_style_ref.wav`。

## 5. Applio / RVC（選配）

只有錄得到 5 分鐘以上乾淨清唱時才值得做。到 github.com/IAHispano/Applio 依官方說明安裝並訓練，
產出的 `.pth`、`.index` 放進 `voices/`。第一次使用前先跑 `python core.py infer -h`，
核對參數名稱與 `core/voice_pipeline.py` 的 `rvc()` 是否一致。
