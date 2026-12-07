# 規劃書：My Forever Songs

## 1. 目標與範圍

- 復刻「填問卷 → 收到一首專屬歌曲」的體驗，自己用。
- 免費或只用已訂閱的 AI（Claude / Gemini）。
- 可選擇換成自己的聲音，但不強制（`voice_mode=none` 保留原唱）。
- 能比較不同作曲模型，特別是非中國團隊的模型。
- 不做：付款、Email 寄送、多人帳號、雲端部署。

## 2. 架構圖

```
┌──────────────── 你的電腦（RTX 5060 Ti 16GB）────────────────┐
│                                                              │
│  [Streamlit 問卷 app/main.py]                                │
│     │ step 1–8 → projects/<id>/brief.json                    │
│     ▼                                                        │
│  [作詞 core/lyrics_engine.py]                                │
│     │ claude -p / gemini -p / 手動貼上                       │
│     ▼ step 9 人工審核 → lyrics.json                          │
│                                                              │
│  [run.py]                                                    │
│     ├─► ace_step  (diffusers, 本機)      ─┐                  │
│     ├─► jam       (jamify repo, 本機)    ─┼─► raw/*.wav      │
│     └─► lyria     (Gemini app 下載匯入)  ─┘                  │
│                       │                                      │
│  [core/voice_pipeline.py]                                    │
│     ├ none    → loudnorm                                     │
│     ├ seed_vc → demucs → Seed-VC(30 秒參考音) → 混音          │
│     └ rvc     → demucs → Applio(.pth)       → 混音           │
│                       ▼                                      │
│              final/*.wav ＋ compare.md                       │
└──────────────────────────────────────────────────────────────┘
外部：Claude / Gemini（寫詞，走訂閱 CLI）、Gemini app（Lyria，手動）
```

## 3. 流程圖

```
步驟                              函式 / 檔案
① 填 8 步問卷                 ─► app/main.py（第 2/5/6/7 步必填檢查）
② 存 brief.json               ─► SongBrief（core/schema.py）
③ 寫詞                        ─► generate_lyrics()（core/lyrics_engine.py）
   ├ claude_code / gemini_cli → subprocess 呼叫 CLI
   ├ manual → 顯示 prompt，貼回 JSON → parse_lyrics_json()
   └ 失敗（CLI 沒裝／逾時／JSON 壞）→ 畫面顯示錯誤，可改用 manual
④ 審核修改 → lyrics.json      ─► app/main.py 第 9 步
⑤ 作曲（多引擎並列）           ─► run.py → music_engine.ace_step / jam / lyria_import
   └ 任一引擎失敗 → 整個指令中止並顯示錯誤（重跑時用 --engines 跳過）
⑥ 換聲（選配）                 ─► voice_pipeline.run()
   ├ 自動移調：原唱女聲＋你是男聲 → -12（auto_semitone_shift）
   ├ 非八度移調 → 伴奏同步 pitch_shift()
   └ none → 只做 -14 LUFS
⑦ 盲聽打分                     ─► compare.md（append_compare）
```

## 4. 模型選擇（你的決定）

| 角色 | 選項 | 來源 | 授權 | 備註 |
|---|---|---|---|---|
| 作曲 | ACE-Step 1.5 XL turbo | ACE Studio＋階躍星辰（中） | MIT | 基準組；本機、快、中文好 |
| 作曲 | JAM 0.5 | 新加坡 SUTD | 非商業 | 唯一非中國開源選項；中文未知；部分元件取自 DiffRhythm |
| 作曲 | Lyria 3.5 | Google | 封閉 | Gemini app 手動；最長約 3 分鐘 |
| 作曲 | Stable Audio 3 / MusicGen | Stability / Meta | — | 不會唱歌詞，不採用 |
| 換聲 | Seed-VC | 開源 | 見 repo | 零樣本，1–30 秒參考音 |
| 換聲 | Applio (RVC) | AI Hispano | MIT | 需 5 分鐘以上錄音訓練，選配 |
| 寫詞 | Claude Code / Gemini CLI | Anthropic / Google | 訂閱 | 不需 API key |

## 5. 分階段與驗收

| 階段 | 內容 | 驗收標準 |
|---|---|---|
| P0 | 環境安裝（SETUP.md） | `python tests/test_core.py` 全部 ok；`ffmpeg -version` 可執行 |
| P1 | 問卷＋寫詞＋審核 | 用 claude_code 產出 lyrics.json，歌詞段落標籤正確 |
| P2 | ACE-Step 作曲 | 同一份歌詞產出 2 版 wav，長度符合設定 |
| P3 | 匯入 Lyria、試 JAM | compare.md 有三個引擎各一列 |
| P4 | Seed-VC 換聲 | `--voice seed_vc` 產出 final，你自評「像不像你」≥ 3 |
| P5（選配） | RVC、歌詞影片 | 視 P4 結果決定 |

## 6. 盲聽比較方法

1. 用同一份 lyrics.json 跑所有引擎。
2. 把檔名改成 A/B/C 再聽，避免先入為主。
3. 對照組：原網站的 1 分鐘試聽版。
4. 四項 1–5 分：人聲自然、咬字清楚、編曲好聽、像不像你（只有換聲版要評）。

## 7. 已知風險

- JAM 的逐字時間戳目前是平均分配（`naive_word_timing`），可能唱不準。
- Seed-VC 的音色相似度不如 RVC，但你不需要很像。
- Applio CLI 參數與 JAM 的輸入路徑還沒在真機上驗證過，程式中標了 `shortcut:` 註解。
