from datetime import datetime
from typing import Dict, Literal, Optional
from pydantic import BaseModel, Field, model_validator

SongMode = Literal["vocal", "instrumental"]
VoiceMode = Literal["none", "seed_vc", "rvc"]
EngineName = Literal["ace_step", "comfyui_ace", "comfyui_minimax", "jam", "lyria_import"]


class DeliveryConfig(BaseModel):
    engines: list[EngineName] = Field(default_factory=lambda: ["ace_step"])
    voice_mode: VoiceMode = "none"          # none = 保留模型原唱，不換聲
    num_candidates: int = Field(default=2, ge=1, le=5)
    target_duration_sec: int = Field(default=120, ge=30, le=300)


class SongBrief(BaseModel):
    project_id: str = Field(default_factory=lambda: datetime.now().strftime("%Y%m%d_%H%M%S"))
    mode: SongMode = "vocal"
    recipient_role: str = ""
    recipient_name: str = ""
    occasion: str = ""
    genre: str
    vocal_gender: Literal["男聲", "女聲", "給我驚喜"] = "男聲"
    traits_text: str = ""
    memories_text: str = ""
    heartfelt_message: str = ""
    # 純配樂（mode="instrumental"）專用欄位
    scene_text: str = ""
    mood_arc: str = ""
    instruments_hint: str = ""
    delivery_config: DeliveryConfig = Field(default_factory=DeliveryConfig)

    @model_validator(mode="after")
    def _validate_by_mode(self) -> "SongBrief":
        if self.mode == "vocal":
            missing = [
                k for k in ("recipient_role", "recipient_name", "occasion", "traits_text", "memories_text", "heartfelt_message")
                if not getattr(self, k).strip()
            ]
            if missing:
                raise ValueError(f"唱歌模式缺少必填欄位：{', '.join(missing)}")
        else:
            if not (self.scene_text.strip() or self.mood_arc.strip() or self.occasion.strip()):
                raise ValueError("純配樂模式至少需填寫「使用場景（scene_text）」或「情緒曲線（mood_arc）」")
        return self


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
    # 第 4 次調整（2026-12-08，plan-competitor-insights）：v3–v6 實測 contemporary/punchy/finger snaps 會讓音色變亮，
    # 改為溫暖系核心詞；段落改為競品高完成度結構（Verse1–3／Chorus×3／Outro、每段 6 行、8–12 字、單一押韻、不用括號）
    GenreProfile(
        genre_zh="R&B 節奏藍調", bpm=70, time_signature="4", language="zh", keyscale="Eb major",
        style_tags_en=(
            "Mandopop R&B ballad, cozy analog mix, mellow Rhodes electric piano, warm deep bass, "
            "intimate close-mic Mandarin vocal, lush warm harmonies in chorus"
        ),
        arrangement_notes=(
            "溫暖類比質感：Rhodes 電鋼琴柔和鋪底、溫暖低音為骨幹、鼓組退到背景；"
            "人聲貼耳近錄、中低音域輕唱，副歌疊加溫暖和聲。"
        ),
        structure_hint=(
            "[Verse 1] 主歌一（特質與反差） → [Chorus] 副歌（情感核心與場合） → "
            "[Verse 2] 主歌二（依時間軸寫回憶） → [Chorus] → "
            "[Verse 3] 主歌三（心底的話） → [Chorus] → "
            "[Outro] 尾奏（溫柔點出名字「{recipient_name}」）。三段 [Chorus] 歌詞相同。"
        ),
        chars_per_line=(
            "每段固定 6 行（[Outro] 可 2–4 行），每行 8–12 個中文字，"
            "每段維持單一押韻（同一段的行尾押同一個韻），讓各類音樂模型都容易唱出穩定律動。"
        ),
        lyric_rules=(
            "只用上述乾淨段落標籤，主副歌內嚴禁任何括號、Ad-libs、中文演奏指示或行號。"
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

# 純配樂（BGM / Instrumental）專屬曲風；不混入 GENRE_MAP 以維持歌曲問卷規格相容
BGM_GENRE_MAP: Dict[str, GenreProfile] = {g.genre_zh: g for g in [
    GenreProfile(genre_zh="Lo-Fi 讀書放鬆", bpm=78, time_signature="4", language="en", keyscale="F major",
                 style_tags_en="lo-fi hip-hop instrumental, warm Rhodes piano, dusty vinyl crackle, mellow boom bap drums, cozy study beats",
                 arrangement_notes="柔和電鋼琴循環搭配輕柔鼓組與溫暖底噪，適合專注工作與深夜讀書。"),
    GenreProfile(genre_zh="溫馨 Vlog 輕音樂", bpm=104, time_signature="4", language="en", keyscale="C major",
                 style_tags_en="bright acoustic instrumental, cheerful ukulele, light acoustic guitar, glockenspiel, soft handclaps, sunny vlog background",
                 arrangement_notes="明亮輕快的原聲吉他與烏克麗麗，節奏俐落不搶人聲旁白。"),
    GenreProfile(genre_zh="電影感弦樂配樂", bpm=72, time_signature="4", language="en", keyscale="D minor",
                 style_tags_en="cinematic orchestral score, emotional piano, sweeping strings, subtle french horn, atmospheric pads, building climax",
                 arrangement_notes="鋼琴獨奏開場，中段弦樂群層層堆疊推進至高潮，尾聲收斂留白。"),
    GenreProfile(genre_zh="咖啡廳爵士鋼琴", bpm=86, time_signature="4", language="en", keyscale="Bb major",
                 style_tags_en="smooth jazz trio instrumental, warm grand piano, walking upright bass, soft brushed drums, cozy cafe ambience",
                 arrangement_notes="慵懶爵士三重奏，鋼琴即興線條流暢，適合對話與日常背景。"),
    GenreProfile(genre_zh="電子科技 / 簡報配樂", bpm=118, time_signature="4", language="en", keyscale="A minor",
                 style_tags_en="modern corporate electronic instrumental, clean synth arpeggios, crisp percussion, pulsing bassline, uplifting tech vibe",
                 arrangement_notes="俐落合成器琶音與現代感節奏，具前進感與專業科技氛圍。"),
    GenreProfile(genre_zh="古風純器樂", bpm=76, time_signature="4", language="zh", keyscale="G major",
                 style_tags_en="Chinese traditional instrumental, expressive guzheng, bamboo dizi flute, warm erhu, soft orchestral strings, serene atmosphere",
                 arrangement_notes="古箏與竹笛交織五聲音階主旋律，二胡與弦樂襯托空間層次。"),
]}

ALL_GENRES: Dict[str, GenreProfile] = {**GENRE_MAP, **BGM_GENRE_MAP}


def get_genre_profile(genre_zh: str) -> GenreProfile:
    """同時支援歌曲曲風（GENRE_MAP）與純配樂曲風（BGM_GENRE_MAP）。"""
    if genre_zh not in ALL_GENRES:
        raise ValueError(f"曲風「{genre_zh}」不在清單內，請填其中之一：{'、'.join(ALL_GENRES)}")
    return ALL_GENRES[genre_zh]


LANGUAGE_TAG = {"zh": "singing in Mandarin Chinese", "yue": "singing in Cantonese", "en": "singing in English"}
VOCAL_TAG = {"男聲": "male vocals", "女聲": "female vocals", "給我驚喜": ""}


def song_vocal_gender(brief: SongBrief) -> Optional[str]:
    """歌曲原唱性別：'male' / 'female' / None（純配樂或給我驚喜＝不確定）。"""
    if brief.mode == "instrumental":
        return None
    return {"男聲": "male", "女聲": "female"}.get(brief.vocal_gender)
