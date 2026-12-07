from datetime import datetime
from typing import Dict, Literal, Optional
from pydantic import BaseModel, Field

VoiceMode = Literal["none", "seed_vc", "rvc"]
EngineName = Literal["ace_step", "jam", "lyria_import"]


class DeliveryConfig(BaseModel):
    engines: list[EngineName] = Field(default_factory=lambda: ["ace_step"])
    voice_mode: VoiceMode = "none"          # none = 保留模型原唱，不換聲
    num_candidates: int = Field(default=2, ge=1, le=5)
    target_duration_sec: int = Field(default=120, ge=30, le=300)


class SongBrief(BaseModel):
    project_id: str = Field(default_factory=lambda: datetime.now().strftime("%Y%m%d_%H%M%S"))
    recipient_role: str
    recipient_name: str = Field(min_length=1)
    occasion: str
    genre: str
    vocal_gender: Literal["男聲", "女聲", "給我驚喜"] = "男聲"
    traits_text: str = Field(min_length=1)
    memories_text: str = Field(min_length=1)
    heartfelt_message: str = Field(min_length=1)
    delivery_config: DeliveryConfig = Field(default_factory=DeliveryConfig)


class SongLyrics(BaseModel):
    """LLM 回傳、經人工審核後存成 lyrics.json；所有引擎都吃這一份。"""
    title: str
    style_prompt: str          # 英文逗號分隔 tags，給 ACE-Step / Lyria / JAM
    bpm: int = Field(ge=50, le=200)
    lyrics: str                # 含 [verse] [chorus] 等段落標籤的純文字


class GenreProfile(BaseModel):
    genre_zh: str
    style_tags_en: str         # 5–8 個 tags：曲風、節奏、樂器、情緒（人聲與語言另外加）
    bpm: int                   # 模型吃單一數字，不吃範圍
    time_signature: str        # ACE-Step 格式："4" = 4/4、"3" = 3/4
    language: Literal["zh", "yue", "en"]
    arrangement_notes: str     # 給作詞 LLM 看的中文編曲方向
    keyscale: Optional[str] = None        # ACE-Step 調性，如 "Eb major"；None＝交給模型決定
    structure_hint: Optional[str] = None  # 曲風專屬段落順序（None＝套用通用段落）
    chars_per_line: Optional[str] = None  # 每句字數與對偶對稱限制（None＝套用通用規則）
    lyric_rules: Optional[str] = None     # 曲風專屬寫詞補充規則（如 R&B 括號 Ad-libs／和聲）


# 寫法依據：Suno / ACE-Step 社群共識 = 曲風 + 情緒 + 具體樂器 + 人聲 + 速度，
# 逗號分隔、5–8 個 tags 最穩（超過 10 個會互相打架）。詳見 docs/GENRE_GUIDE.md。
GENRE_MAP: Dict[str, GenreProfile] = {g.genre_zh: g for g in [
    GenreProfile(genre_zh="華語抒情（情歌）", bpm=74, time_signature="4", language="zh",
                 style_tags_en="Mandopop ballad, emotional, romantic, piano-driven, string arrangement, soft drums, polished mix",
                 arrangement_notes="主歌鋼琴分解和弦營造私密感，副歌疊加弦樂與輕鼓組，橋段收斂留白。"),
    GenreProfile(genre_zh="華語流行", bpm=100, time_signature="4", language="zh",
                 style_tags_en="Mandopop, upbeat, bright piano, synth pad, modern pop drums, catchy chorus, layered harmonies",
                 arrangement_notes="明快現代流行編曲，副歌記憶點明確。"),
    GenreProfile(genre_zh="民謠", bpm=88, time_signature="4", language="zh",
                 style_tags_en="Mandarin indie folk, warm, nostalgic, fingerpicked acoustic guitar, subtle cello, intimate, storytelling",
                 arrangement_notes="木吉他指彈為核心，重敘事感。"),
    GenreProfile(genre_zh="原聲吉他", bpm=86, time_signature="4", language="zh",
                 style_tags_en="acoustic singer-songwriter, gentle, heartfelt, clean fingerstyle guitar, light percussion, close-mic",
                 arrangement_notes="純吉他伴奏，突出人聲呼吸感。"),
    # 依使用者喜歡的參考曲分析（2026-12-07）：約 64 BPM 半拍感、E♭ 大調、鼓與人聲同量、和聲樂器精簡、音色清脆
    # 第 2 次調整：使用者覺得不夠溫暖、想稍快 → 70 BPM，去掉 crisp hi-hats，加回 Rhodes 與 warm analog
    # 第 3 次調整：補齊 finger snaps / rimshot / R&B runs & ad-libs / 副歌和聲與句長／段落控制
    GenreProfile(
        genre_zh="R&B 節奏藍調", bpm=70, time_signature="4", language="zh", keyscale="Eb major",
        style_tags_en=(
            "contemporary Mandopop R&B, warm tender slow jam, mellow Rhodes electric piano, "
            "soft punchy drums with finger snaps and rimshot, warm sub-bass, "
            "breathy close-mic vocals with R&B vocal runs and ad-libs, layered chorus harmonies, warm analog mix"
        ),
        arrangement_notes=(
            "柔和紮實的鼓組搭配彈指（finger snaps）與鼓邊敲擊（rimshot）、溫暖 sub-bass 為骨幹，"
            "Rhodes 電鋼琴柔和鋪底；主歌貼耳氣聲輕唱、中低音域，副歌疊加 R&B 轉音（runs）、即興 Ad-libs 與多層和聲。"
        ),
        structure_hint=(
            "[intro] 前奏（僅寫 1 行輕柔英文／氣聲括號 Ad-libs 建立律動，如 (hmm... oh yeah...)） → "
            "[verse] 主歌一（4 行，特質與反差） → [pre-chorus] 導歌（2 行，推升情緒） → "
            "[chorus] 副歌（4 行，情感核心與場合，句尾可搭括號和聲） → "
            "[verse] 主歌二（4 行，依時間軸寫回憶） → [pre-chorus] 導歌（2 行） → "
            "[chorus] 副歌（4 行，情感與轉音推高） → [bridge] 橋段留白（2–4 行，心底的話＋氣聲轉音） → "
            "[outro] 尾奏（溫柔點出名字「{recipient_name}」，以輕聲括號 Ad-libs 收尾）"
        ),
        chars_per_line=(
            "70 BPM 慢板 R&B 下，中文每句控制在 7–11 字（副歌記憶句可 6–10 字），"
            "同段對偶句字數差嚴格控制在 ±1–2 字內，每段行數固定對稱，避免字數過密導致開源模型咬字跑拍或吞字。"
        ),
        lyric_rules=(
            "允許並鼓勵在 [intro]、[bridge]、[outro] 或 [chorus] 句尾加入少量自然英文／氣聲小括號 R&B Ad-libs 與和聲"
            "（例如 `(hmm... oh yeah...)`、`(ooh, baby...)`、`(yeah...)`），ACE-Step 會將小括號內容唱成背景和聲／襯音；"
            "但嚴禁寫中文說明註解（如 `(主歌)`、`(輕唱)`）或行號。"
        ),
    ),
    GenreProfile(genre_zh="華語搖滾", bpm=128, time_signature="4", language="zh",
                 style_tags_en="Mandarin pop rock, energetic, anthemic, overdriven electric guitars, driving live drums, big chorus",
                 arrangement_notes="主歌推進，副歌電吉他與鼓組全開。"),
    GenreProfile(genre_zh="古風 / 國風", bpm=80, time_signature="4", language="zh",
                 style_tags_en="Chinese traditional pop, poetic, elegant, guzheng, dizi flute, erhu, orchestral strings, pentatonic melody",
                 arrangement_notes="古箏竹笛融合現代弦樂，五聲音階旋律。"),
    GenreProfile(genre_zh="粵語流行（廣東歌）", bpm=76, time_signature="4", language="yue",
                 style_tags_en="Cantopop ballad, emotional, nostalgic, expressive piano, cinematic strings, 90s Hong Kong production",
                 arrangement_notes="港式抒情編曲，注意粵語協音。"),
    GenreProfile(genre_zh="饒舌 / 嘻哈", bpm=90, time_signature="4", language="zh",
                 style_tags_en="melodic hip-hop, chill, boom bap drums, lo-fi electric piano loop, rap verses, sung hook",
                 arrangement_notes="主歌敘事饒舌，副歌轉旋律 Hook。"),
    GenreProfile(genre_zh="電子舞曲", bpm=124, time_signature="4", language="zh",
                 style_tags_en="melodic EDM pop, uplifting, euphoric, shimmering synths, four-on-the-floor beat, big drop",
                 arrangement_notes="合成器漸強鋪陳，副歌釋放能量。"),
    GenreProfile(genre_zh="爵士", bpm=84, time_signature="4", language="zh",
                 style_tags_en="vocal jazz, swing, intimate, romantic, upright bass, brushed drums, jazz piano, lounge",
                 arrangement_notes="七和弦與刷鼓，微醺浪漫。"),
    GenreProfile(genre_zh="英文流行（英文演唱）", bpm=88, time_signature="4", language="en",
                 style_tags_en="modern pop ballad, heartfelt, warm piano, acoustic guitar, soaring chorus, polished mix",
                 arrangement_notes="全英文填詞，歐美當代抒情曲式。"),
]}

LANGUAGE_TAG = {"zh": "singing in Mandarin Chinese", "yue": "singing in Cantonese", "en": "singing in English"}
VOCAL_TAG = {"男聲": "male vocals", "女聲": "female vocals", "給我驚喜": ""}


def song_vocal_gender(brief: SongBrief) -> Optional[str]:
    """歌曲原唱性別：'male' / 'female' / None（給我驚喜＝不確定）。"""
    return {"男聲": "male", "女聲": "female"}.get(brief.vocal_gender)
