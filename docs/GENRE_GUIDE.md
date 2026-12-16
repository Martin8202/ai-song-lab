# 曲風 Style Prompt 寫法（整理自網路常見做法）

`core/schema.py` 的 `GENRE_MAP` 依照下列原則撰寫。要改曲風，只改那張表。

## 一般人怎麼寫

1. **公式**：曲風 ＋ 情緒 ＋ 具體樂器 ＋ 人聲 ＋ 速度，用英文逗號分隔。
   例：`Slow R&B, smooth male vocals, Rhodes piano, soft pads, warm analog mix, 84 BPM`
2. **5–8 個 tags 最穩**。超過 10 個，互相矛盾的描述（如 lo-fi ＋ loud drums）會被模型平均成一團。
3. **樂器要具體**：寫 `Rhodes piano`、`fingerpicked acoustic guitar`，不寫「溫暖的樂器」。
4. **BPM 給單一數字**。ACE-Step 的 `bpm` 參數只吃整數，範圍沒用。
   調性可選填 `keyscale`（如 `Eb major`）。BPM 與調性會同時寫進 style prompt 文字與 ACE-Step 數值參數，兩者必須一致。
5. **中文歌要明講語言**：只寫 Mandopop 不夠，要加 `singing in Mandarin Chinese`；粵語寫 `singing in Cantonese`。
6. **人聲另外加**：`male vocals` / `female vocals`，程式依問卷第 4 步自動補上。
7. **歌詞段落用標籤**：`[intro]` `[verse]` `[pre-chorus]` `[chorus]` `[bridge]` `[outro]`。ACE-Step 文件用小寫；Suno、Lyria 大小寫都接受。
8. **ACE-Step 特有技巧**：拉長音可寫成重複字母（如 `heeere`），括號內文字會被當成和聲／R&B Ad-libs（如 `(hmm... oh yeah...)`），全大寫會唱得比較用力。R&B 依實測改用乾淨段落、不放括號（見下）。
9. **避開會讓音色變冷、變亮的詞**：`contemporary`、`punchy`、`crisp`、`clean studio mix`、`wind chimes`；要溫暖就集中用 `cozy analog mix`、`mellow Rhodes`、`warm deep bass`。

## 各曲風對照

| 曲風 | BPM | 核心樂器 |
|---|---|---|
| 華語抒情 | 74 | 鋼琴、弦樂、輕鼓 |
| 華語流行 | 100 | 明亮鋼琴、合成器、現代鼓組 |
| 民謠 | 88 | 指彈木吉他、大提琴 |
| 原聲吉他 | 86 | 指彈吉他、輕打擊 |
| R&B | 70（E♭ 大調） | 溫暖類比混音、柔和 Rhodes 電鋼琴、溫暖低音、貼耳近錄人聲、副歌溫暖和聲。歌詞：Verse1–3／Chorus×3／Outro，每段 6 行、每行 8–12 字、單一押韻、不用括號 |
| 華語搖滾 | 128 | 破音電吉他、現場鼓 |
| 古風 | 80 | 古箏、笛、二胡、弦樂 |
| 粵語流行 | 76 | 鋼琴、電影感弦樂、90 年代港式製作 |
| 嘻哈 | 90 | boom bap 鼓、lo-fi 電鋼琴 |
| 電子舞曲 | 124 | 合成器、四拍大鼓、drop |
| 爵士 | 84 | 低音提琴、刷鼓、爵士鋼琴 |
| 英文流行 | 88 | 鋼琴、木吉他 |

## 參考來源

- Suno 官方範例（經整理）：「速度 → 曲風 → 節奏 → 樂器 → 情緒」排序、短句。layer3labs.io/guides/how-to-write-suno-prompts
- Suno 中文歌寫法：hookgenius.app/learn/suno-chinese-prompts
- tag 數量 5–8 個：roo.beehiiv.com（Suno prompt guide 2026）
- ACE-Step tags 與歌詞結構：deapi.ai ACE-Step 1.5 prompting guide、Hugging Face diffusers ACE-Step 文件
