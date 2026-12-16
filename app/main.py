"""輕量歌詞與風格提示詞工作台（免 GPU）：
1. 支援「唱歌（vocal）」與「純背景音樂（instrumental）」雙模式
2. 支援新建問卷，或直接載入既有 projects/<資料夾>
3. 產出並微調歌詞／風格，提供 Suno / MiniMax / Gemini Lyria 一鍵複製分頁，同時保留本機 run.py 指令
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
import yaml
from pydantic import ValidationError

from core.exporters import export_all, export_lyria, export_minimax, export_suno
from core.lyrics_engine import available_providers, build_lyrics_prompt, generate_lyrics, lint_lyrics, parse_lyrics_json
from core.schema import BGM_GENRE_MAP, GENRE_MAP, DeliveryConfig, SongBrief, SongLyrics

PROJECTS_DIR = ROOT / "projects"
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) if (ROOT / "config.yaml").exists() else {}

st.set_page_config(page_title="ai-song-lab 提示詞工作台", page_icon="🎵", layout="wide")


def list_existing_projects() -> list[Path]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(
        [p for p in PROJECTS_DIR.iterdir() if p.is_dir() and (p / "brief.json").exists()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def load_project_into_state(project_path: Path) -> None:
    brief = SongBrief.model_validate_json((project_path / "brief.json").read_text(encoding="utf-8"))
    st.session_state.brief = brief.model_dump()
    st.session_state.project_path = str(project_path)
    lyr_file = project_path / "lyrics.json"
    if lyr_file.exists():
        st.session_state.lyrics = SongLyrics.model_validate_json(lyr_file.read_text(encoding="utf-8")).model_dump()
    else:
        st.session_state.lyrics = None


# ── 側邊欄：專案切換與模式選擇 ──
with st.sidebar:
    st.title("🎵 ai-song-lab")
    st.caption("歌詞與風格提示詞工作台（免 GPU）")
    existing = list_existing_projects()
    if existing:
        st.subheader("載入既有專案")
        selected = st.selectbox("選擇專案資料夾", existing, format_func=lambda p: p.name)
        if st.button("載入此專案", use_container_width=True):
            load_project_into_state(selected)
            st.success(f"已載入 {selected.name}")

    st.divider()
    if st.button("＋ 建立全新企劃", use_container_width=True):
        st.session_state.pop("brief", None)
        st.session_state.pop("lyrics", None)
        st.session_state.pop("project_path", None)
        st.rerun()

    if st.session_state.get("project_path"):
        st.info(f"目前專案：`{Path(st.session_state.project_path).name}`")


# ── 主畫面 ──
st.title("🎵 歌曲／純配樂提示詞工作台")
st.caption("填寫需求 → AI 產出歌詞或純配樂結構 → 人工微調 → 一鍵複製貼到 Suno / MiniMax / Lyria（或送本機生成）")

tab_brief, tab_edit, tab_export = st.tabs(["1️⃣ 需求問卷", "2️⃣ 寫詞與微調", "3️⃣ 閉源一鍵複製 / 本機執行"])

# ── Tab 1：需求問卷 ──
with tab_brief:
    cur = st.session_state.get("brief") or {}
    mode_label = st.radio(
        "創作類型",
        ["唱歌（有歌詞）", "純背景音樂（BGM／無人聲）"],
        index=1 if cur.get("mode") == "instrumental" else 0,
        horizontal=True,
    )
    mode = "instrumental" if "純背景音樂" in mode_label else "vocal"

    col_left, col_right = st.columns(2)
    if mode == "vocal":
        genre_list = list(GENRE_MAP.keys())
        default_genre = cur.get("genre") if cur.get("genre") in genre_list else genre_list[0]
        with col_left:
            recipient_role = st.text_input("送給誰（關係）", value=cur.get("recipient_role") or "老婆 / 妻子")
            recipient_name = st.text_input("名字或專屬稱呼（必填）", value=cur.get("recipient_name", ""), placeholder="例：小美")
            occasion = st.text_input("場合", value=cur.get("occasion") or "只想對你說")
            genre = st.selectbox("曲風", genre_list, index=genre_list.index(default_genre))
            vocal_opts = ["男聲", "女聲", "給我驚喜"]
            vocal_gender = st.radio("人聲", vocal_opts, index=vocal_opts.index(cur.get("vocal_gender", "男聲")), horizontal=True)
        with col_right:
            traits_text = st.text_area("他／她的特質與反差（必填）", value=cur.get("traits_text", ""), height=95)
            memories_text = st.text_area("難忘回憶（必填）", value=cur.get("memories_text", ""), height=110)
            heartfelt_message = st.text_area("心底的話（必填）", value=cur.get("heartfelt_message", ""), height=95)
        scene_text = mood_arc = instruments_hint = ""
    else:
        genre_list = list(BGM_GENRE_MAP.keys()) + list(GENRE_MAP.keys())
        default_genre = cur.get("genre") if cur.get("genre") in genre_list else genre_list[0]
        with col_left:
            genre = st.selectbox("配樂曲風（前 6 項為 BGM 專屬，其餘會自動去人聲）", genre_list, index=genre_list.index(default_genre))
            scene_text = st.text_area("使用場景與畫面（必填）", value=cur.get("scene_text", ""),
                                      placeholder="例：深夜寫程式、海邊 Vlog 開場、產品簡報過場", height=110)
        with col_right:
            mood_arc = st.text_area("情緒與能量曲線", value=cur.get("mood_arc", ""),
                                    placeholder="例：前 20 秒安靜鋪陳，中段輕快推進，尾聲漸弱", height=110)
            instruments_hint = st.text_area("偏好或避開的樂器（選填）", value=cur.get("instruments_hint", ""),
                                            placeholder="例：溫暖電鋼琴與柔和弦樂，不要刺耳合成器", height=95)
        recipient_role = recipient_name = occasion = traits_text = memories_text = heartfelt_message = ""
        vocal_gender = "男聲"

    dc = cur.get("delivery_config") or {}
    c1, c2 = st.columns(2)
    with c1:
        duration = st.slider("目標長度（秒）", 30, 300, int(dc.get("target_duration_sec", 120)), step=10)
    with c2:
        proj_tag = st.text_input("專案資料夾名稱（留空自動以時間命名）",
                                 value=Path(st.session_state["project_path"]).name if st.session_state.get("project_path") else "")

    if st.button("✔ 儲存問卷（brief.json）", type="primary"):
        try:
            brief = SongBrief(
                mode=mode,
                recipient_role=recipient_role,
                recipient_name=recipient_name,
                occasion=occasion,
                genre=genre,
                vocal_gender=vocal_gender,
                traits_text=traits_text,
                memories_text=memories_text,
                heartfelt_message=heartfelt_message,
                scene_text=scene_text,
                mood_arc=mood_arc,
                instruments_hint=instruments_hint,
                delivery_config=DeliveryConfig(target_duration_sec=duration),
            )
        except ValidationError as e:
            st.error(f"欄位驗證未通過：{e}")
        else:
            folder_name = proj_tag.strip() or f"{brief.project_id}_{'bgm' if mode == 'instrumental' else brief.recipient_name}"
            project_path = PROJECTS_DIR / folder_name
            project_path.mkdir(parents=True, exist_ok=True)
            (project_path / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
            st.session_state.brief = brief.model_dump()
            st.session_state.project_path = str(project_path)
            st.success(f"已儲存至 `{project_path.relative_to(ROOT)}`！請切換到「2️⃣ 寫詞與微調」分頁。")


# ── Tab 2：寫詞與微調 ──
with tab_edit:
    if not st.session_state.get("brief"):
        st.info("請先在「1️⃣ 需求問卷」建立企劃，或從左側載入既有專案。")
    else:
        brief = SongBrief.model_validate(st.session_state.brief)
        project_path = Path(st.session_state.project_path)

        avail = available_providers()
        providers = ["claude_code", "antigravity", "manual"]
        def_prov = CONFIG.get("llm", {}).get("provider", "claude_code")
        if def_prov != "manual" and not avail.get(def_prov, False):
            def_prov = next((p for p in ("claude_code", "antigravity") if avail.get(p)), "manual")
        provider = st.radio(
            "選擇產出方式（走已訂閱 CLI 或手動貼上，不需額外 API Key）",
            providers,
            index=providers.index(def_prov) if def_prov in providers else 0,
            format_func=lambda p: f"{p}（免安裝）" if p == "manual" else f"{p}（{'已安裝' if avail.get(p) else '未安裝'}）",
            horizontal=True,
        )

        if provider == "manual":
            st.caption("步驟 A：複製這段提示詞貼給任何 AI（ChatGPT / Claude / Gemini）")
            st.code(build_lyrics_prompt(brief), language="text")
            pasted = st.text_area("步驟 B：貼回 AI 回覆的 JSON", height=160)
            if st.button("解析 JSON") and pasted.strip():
                try:
                    st.session_state.lyrics = parse_lyrics_json(pasted).model_dump()
                    st.success("解析成功！可在下方直接微調。")
                except (ValueError, ValidationError) as e:
                    st.error(f"解析失敗：{e}")
        else:
            if st.button(f"▶ 呼叫 {provider} 產出{'純配樂結構' if brief.mode == 'instrumental' else '歌詞與風格'}", type="primary"):
                with st.spinner("生成中…"):
                    try:
                        st.session_state.lyrics = generate_lyrics(brief, provider).model_dump()
                        st.success("產出完成！請在下方審核與微調。")
                    except Exception as e:
                        st.error(str(e))

        lyr = st.session_state.get("lyrics")
        if lyr:
            st.divider()
            c1, c2 = st.columns([3, 1])
            with c1:
                lyr["title"] = st.text_input("曲名 / 歌名", lyr["title"])
            with c2:
                lyr["bpm"] = st.number_input("BPM", 50, 200, int(lyr["bpm"]))
            lyr["style_prompt"] = st.text_area("Style Prompt（英文 tags）", lyr["style_prompt"], height=90)
            lyr["lyrics"] = st.text_area(
                "純配樂段落結構" if brief.mode == "instrumental" else "歌詞（可直接修改）",
                lyr["lyrics"],
                height=340,
            )

            try:
                lyr_obj = SongLyrics(**lyr)
                warns = lint_lyrics(brief, lyr_obj)
                if warns:
                    st.warning("格式檢查提醒（不阻斷儲存）：\n" + "\n".join(f"- {w}" for w in warns))
            except ValidationError as e:
                st.error(f"格式錯誤：{e}")
                lyr_obj = None

            if lyr_obj and st.button("✔ 儲存定稿並產出閉源貼上包", type="primary"):
                (project_path / "lyrics.json").write_text(lyr_obj.model_dump_json(indent=2), encoding="utf-8")
                export_all(brief, lyr_obj, project_path / "export")
                st.session_state.lyrics = lyr_obj.model_dump()
                st.success("已存成 `lyrics.json` 並更新 `export/`！請切換到「3️⃣ 閉源一鍵複製 / 本機執行」。")


# ── Tab 3：閉源一鍵複製 / 本機執行 ──
with tab_export:
    if not (st.session_state.get("brief") and st.session_state.get("lyrics")):
        st.info("請先完成「2️⃣ 寫詞與微調」或從左側載入已有 `lyrics.json` 的專案。")
    else:
        brief = SongBrief.model_validate(st.session_state.brief)
        lyr = SongLyrics.model_validate(st.session_state.lyrics)
        project_path = Path(st.session_state.project_path)
        rel_proj = project_path.relative_to(ROOT) if project_path.is_relative_to(ROOT) else project_path

        t_suno, t_minimax, t_lyria = st.tabs(["🔥 Suno（推薦寫歌）", "🎹 MiniMax Music", "✨ Gemini Lyria"])

        with t_suno:
            s = export_suno(brief, lyr)
            st.link_button("↗ 開啟 Suno 網站（suno.com）", "https://suno.com/")
            st.info(s["mode_hint"])
            st.markdown("**Title**")
            st.code(s["title"], language="text")
            st.markdown("**Styles（右上角一鍵複製）**")
            st.code(s["styles"], language="text")
            if brief.mode == "vocal":
                st.markdown("**Lyrics（右上角一鍵複製）**")
                st.code(s["lyrics"], language="text")

        with t_minimax:
            m = export_minimax(brief, lyr)
            st.link_button("↗ 開啟 MiniMax Audio 網站（minimax.io/audio）", "https://www.minimax.io/audio")
            st.info(m["mode_hint"])
            st.markdown("**Style / Caption（三段式）**")
            st.code(m["styles"], language="text")
            st.markdown("**Lyrics（已移除段落編號）**")
            st.code(m["lyrics"], language="text")

        with t_lyria:
            g_out = export_lyria(brief, lyr)
            st.link_button("↗ 開啟 Google Gemini 網站（gemini.google.com）", "https://gemini.google.com/")
            st.info(g_out["mode_hint"])
            st.markdown("**完整貼上指令（直接貼給 Gemini App）**")
            st.code(g_out["prompt"], language="text")

        st.divider()
        with st.expander("🖥️ 改用本機免費開源生成，或把閉源下載的音檔拉回來混音／換聲"):
            st.markdown("**1. 用本機開源模型免費生成（特別適合純背景音樂 BGM）：**")
            st.code(f'python run.py "{rel_proj}" --engines ace_step', language="powershell")
            st.code(f'python run.py "{rel_proj}" --engines comfyui_minimax', language="powershell")
            st.markdown("**2. 把閉源網頁下載的原型歌匯入本機做混音或換成自己的聲音：**")
            st.code(
                f'python run.py "{rel_proj}" --import-audio "<下載的音檔路徑>" --import-label suno --voice seed_vc',
                language="powershell",
            )
