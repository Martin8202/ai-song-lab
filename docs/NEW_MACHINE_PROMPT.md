# 新電腦建置用 Prompt

> 用法：在新電腦用 Claude Code（或 Antigravity）開啟本專案資料夾，把下面「---」之間的內容整段貼給它。
> 第一台電腦的完整紀錄在 `docs/ENV_REPORT.md`。

---

請幫我在這台電腦建置 my-forever-songs 的執行環境並試跑。先讀 `README.md`、`AGENTS.md`、`docs/PLAN.md`、`docs/SETUP.md`、`docs/ENV_REPORT.md`，ENV_REPORT 是上一台電腦的建置紀錄與踩過的坑，請照它的做法。

## 規則
- 不可使用任何刪除、移動、重新命名檔案的指令（rm、del、Remove-Item、mv、Move-Item 等）；需要清理時列出完整路徑讓我手動處理。
- 會消耗訂閱額度的動作（呼叫 claude / gemini / agy 寫詞）每次執行前先問我。
- 不要 commit `projects/`、`voices/`、`config.yaml`。
- 用台灣繁體中文回報。

## 步驟
1. **檢查硬體**：GPU 型號與顯存、驅動、RAM 總量與可用量、磁碟空間、Python 版本、`uv`、`git`、`ffmpeg`。
   - GPU 若是 RTX 50 系列（Blackwell）一定要用 cu128 以上的 torch；其他顯卡告訴我建議的 CUDA 版本。
   - RAM 低於 32 GB 或可用量低於 16 GB 時先警告我。
   - 缺 ffmpeg / uv 時告訴我安裝指令，等我同意再裝。
2. **問我 venv 要放哪裡**（上一台是 `D:\enviremoent_python\`，venv 不要放在 OneDrive 裡）。
3. **建本專案 venv**：先 `pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128`，再 `pip install -r requirements.txt`。
4. **建 Seed-VC**：在同一個上層資料夾 `git clone https://github.com/Plachtaa/seed-vc`，用 `uv venv --python 3.10 .venv`；
   先裝 cu128 版 torch/torchvision/torchaudio，再裝它 requirements.txt 中**去掉 torch 三行與 resemblyzer** 的其餘套件（理由見 ENV_REPORT 第 3 節）。
5. **設定 config.yaml**：從 `config.example.yaml` 複製，把 `~/ai/` 換成第 2 步的路徑。
6. **驗證**：
   - 兩個 venv 都要 `torch.cuda.is_available() == True`。
   - `from diffusers import AceStepPipeline` 能 import。
   - `python tests/test_core.py` 全部 ok。
7. **ACE-Step 試跑**：用去識別化假資料建一個 demo 專案（brief.json + lyrics.json，30 秒、1 版、`voice_mode=none`），
   **放在暫存資料夾，不要放 `projects/`**。執行前先提醒我關掉 Ollama / LM Studio 等吃記憶體的程式；
   建議把執行指令給我在自己的終端機跑（上一台在 AI 工具背景執行時因 RAM 不足被終止），跑完我把輸出貼給你判讀。
8. **回報**：比照 `docs/ENV_REPORT.md` 的格式，寫一份這台電腦的紀錄（硬體、套件版本、偏離官方的地方、驗證結果），
   存成 `docs/ENV_REPORT_<電腦名稱>.md`，並列出這次產生、需要我手動刪除的暫存檔完整路徑。

## 還沒做、等我決定的事
- Seed-VC 換聲試跑：需要我先錄 10–30 秒清唱，存成 `voices/my_voice_ref.wav`。
- 用 Ollama 本機 LLM 寫詞：我還在決定，先不要做。
- JAM、Applio（RVC）：選配，先不裝。

---
