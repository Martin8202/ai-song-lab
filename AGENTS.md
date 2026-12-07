# AGENTS.md — 開發協作規範

## 1. 開發原則
- **意圖優先與先規劃後實作**：任何跨模組改動或新功能開發前，先提出實作計畫（涉及檔案、資料結構變更、驗證方式），確認後再寫程式。
- **模組解耦**：問卷 UI (`app/`)、資料模型 (`core/schema.py`)、作詞引擎 (`core/lyrics_engine.py`)、作曲引擎 (`core/music_engine.py`)、換聲管線 (`core/voice_pipeline.py`) 之間僅透過標準資料結構與本地檔案路徑溝通，不互相寫死實作細節。
- **實證驗證**：每次修改後需執行實際測試（如 `pydantic` schema 驗證、Streamlit 啟動測試或單元測試），不得僅靠靜態閱讀宣告完成。

## 2. 隱私與安全紅線
- **嚴禁提交個人隱私資料**：`projects/` 內的個人故事、歌詞、音檔，以及 `voices/` 內的個人聲音模型（`.pth` / `.index`）與 API Key（`.env` / `config.yaml`）皆不可 commit 至 Git。
- 範例測試檔僅可使用去識別化的假資料。

## 3. 實作階段約束
- 依 `docs/PLAN.md` 的 P0→P5 順序進行，每階段達成驗收標準才往下。
- GPU 重活只放在 `run.py`，Streamlit 只負責問卷與審核。
- 新增或修改曲風只改 `core/schema.py` 的 `GENRE_MAP`，並同步 `docs/GENRE_GUIDE.md`。
- 標有 `shortcut:` 的程式是已知簡化，真機驗證後再升級。
- 修改後至少執行 `python tests/test_core.py`。
