import json
from datetime import datetime
from pathlib import Path
import streamlit as st

import sys
sys.path.append(str(Path(__file__).resolve().parent.parent))

import yaml
from pydantic import ValidationError

from core.lyrics_engine import build_lyrics_prompt, generate_lyrics, parse_lyrics_json
from core.schema import DeliveryConfig, SongBrief, SongLyrics

SPEC_PATH = Path(__file__).resolve().parent.parent / "docs" / "questionnaire_spec.json"
ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT / "projects"
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) if (ROOT / "config.yaml").exists() else {}
REQUIRED = {2: "recipient_name", 5: "traits_text", 6: "memories_text", 7: "heartfelt_message"}

st.set_page_config(page_title="My Forever Songs", page_icon="🎵", layout="centered")

with open(SPEC_PATH, "r", encoding="utf-8") as f:
    SPEC = json.load(f)

if "step" not in st.session_state:
    st.session_state.step = 1
if "answers" not in st.session_state:
    st.session_state.answers = {
        "recipient_role": "老婆 / 妻子",
        "recipient_name": "",
        "occasion": "只想對你說",
        "genre": "華語抒情（情歌）",
        "vocal_gender": "男聲",
        "traits_text": "",
        "memories_text": "",
        "heartfelt_message": "",
        "engines": ["ace_step"],
        "voice_mode": "none",
        "num_candidates": 2,
        "target_duration_sec": 120,
    }

step = st.session_state.step
ans = st.session_state.answers

if step == 9:  # 審核歌詞：問卷規格外的額外步驟
    st.caption("問卷已完成｜審核歌詞")
    st.title("審核歌詞")
    project_path = Path(st.session_state.project_path)
    brief = SongBrief.model_validate_json((project_path / "brief.json").read_text(encoding="utf-8"))
    provider = st.radio("由誰寫詞", ["claude_code", "gemini_cli", "manual"], horizontal=True,
                        index=["claude_code", "gemini_cli", "manual"].index(CONFIG.get("llm", {}).get("provider", "claude_code")))
    if provider == "manual":
        st.text_area("把這段貼給任何 AI，再把它回的 JSON 貼到下面", value=build_lyrics_prompt(brief), height=240)
        pasted = st.text_area("貼回 AI 的 JSON 回覆", height=160)
        if st.button("解析") and pasted:
            try:
                st.session_state.lyrics = parse_lyrics_json(pasted).model_dump()
            except (ValueError, ValidationError) as e:
                st.error(f"解析失敗：{e}")
    elif st.button(f"用 {provider} 寫詞", type="primary"):
        with st.spinner("寫詞中…"):
            try:
                st.session_state.lyrics = generate_lyrics(brief, provider).model_dump()
            except Exception as e:  # CLI 未安裝、逾時、JSON 壞掉都在這裡告訴使用者
                st.error(str(e))

    lyr = st.session_state.get("lyrics")
    if lyr:
        lyr["title"] = st.text_input("歌名", lyr["title"])
        lyr["style_prompt"] = st.text_area("Style Prompt（英文 tags）", lyr["style_prompt"], height=80)
        lyr["bpm"] = st.number_input("BPM", 50, 200, int(lyr["bpm"]))
        lyr["lyrics"] = st.text_area("歌詞（可直接改）", lyr["lyrics"], height=420)
        if st.button("✔ 確認歌詞並儲存", type="primary"):
            (project_path / "lyrics.json").write_text(SongLyrics(**lyr).model_dump_json(indent=2), encoding="utf-8")
            st.success("已存成 lyrics.json。接著在終端機執行：")
            st.code(f"python run.py \"{project_path.relative_to(ROOT)}\"", language="bash")
            if "lyria_import" in brief.delivery_config.engines:
                st.info("Lyria：到 Gemini app →「建立音樂」，貼上歌名、Style Prompt 與歌詞，"
                        "下載後執行 `python run.py <專案> --import-lyria <下載的檔案>`")
    if st.button("← 回問卷"):
        st.session_state.step = 8
        st.rerun()
    st.stop()

step_info = SPEC["steps"][step - 1]

st.caption(f"第 {step} 步，共 {SPEC['total_steps']} 步｜已完成 {step_info['progress_pct']}%")
st.progress(step_info["progress_pct"] / 100)
st.title(step_info["title"])
st.write(step_info["subtitle"])

if step == 1:
    ans["recipient_role"] = st.radio("選擇對象", step_info["options"], index=step_info["options"].index(ans["recipient_role"]), horizontal=True)
elif step == 2:
    ans["recipient_name"] = st.text_input("名字或稱呼", value=ans["recipient_name"], placeholder="例如：小美")
elif step == 3:
    ans["occasion"] = st.radio("選擇場合", step_info["options"], index=step_info["options"].index(ans["occasion"]), horizontal=True)
elif step == 4:
    ans["genre"] = st.radio("選擇曲風", step_info["genre_options"], index=step_info["genre_options"].index(ans["genre"]), horizontal=True)
    ans["vocal_gender"] = st.radio("選擇人聲", step_info["vocal_options"], index=step_info["vocal_options"].index(ans["vocal_gender"]), horizontal=True)
elif step == 5:
    ans["traits_text"] = st.text_area("他 / 她的美好特質", value=ans["traits_text"], height=140)
elif step == 6:
    ans["memories_text"] = st.text_area("屬於你們的特別時刻", value=ans["memories_text"], height=160)
elif step == 7:
    ans["heartfelt_message"] = st.text_area("特別的心裡話", value=ans["heartfelt_message"], height=140)
elif step == 8:
    st.subheader("問卷摘要")
    st.json({k: ans[k] for k in ["recipient_role", "recipient_name", "occasion", "genre", "vocal_gender", "traits_text", "memories_text", "heartfelt_message"]})
    ans["engines"] = st.multiselect("作曲引擎（可多選，方便比較）", ["ace_step", "jam", "lyria_import"], default=ans["engines"])
    ans["voice_mode"] = st.radio("換聲", ["none", "seed_vc", "rvc"], index=["none", "seed_vc", "rvc"].index(ans["voice_mode"]),
                                 horizontal=True, help="none＝保留原唱；seed_vc＝30 秒參考音即可；rvc＝需先訓練聲音模型")
    ans["num_candidates"] = st.slider("每個引擎生成幾版", 1, 5, ans["num_candidates"])
    ans["target_duration_sec"] = st.slider("歌曲長度（秒）", 30, 300, ans["target_duration_sec"], step=10)

    if st.button("儲存並進入審核歌詞 →", type="primary"):
        try:
            brief = SongBrief(
                **{k: ans[k] for k in ["recipient_role", "recipient_name", "occasion", "genre", "vocal_gender",
                                       "traits_text", "memories_text", "heartfelt_message"]},
                delivery_config=DeliveryConfig(engines=ans["engines"] or ["ace_step"], voice_mode=ans["voice_mode"],
                                               num_candidates=ans["num_candidates"],
                                               target_duration_sec=ans["target_duration_sec"]),
            )
        except ValidationError as e:
            st.error(f"還有欄位沒填：{e}")
            st.stop()
        project_path = PROJECTS_DIR / f"{brief.project_id}_{brief.recipient_name}"
        project_path.mkdir(parents=True, exist_ok=True)
        (project_path / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        st.session_state.project_path = str(project_path)
        st.session_state.lyrics = None
        st.session_state.step = 9
        st.rerun()

col1, col2 = st.columns(2)
with col1:
    if step > 1 and st.button("← 返回"):
        st.session_state.step -= 1
        st.rerun()
with col2:
    if step < SPEC["total_steps"] and st.button("下一步 →", type="primary"):
        if step in REQUIRED and not ans[REQUIRED[step]].strip():
            st.warning("這一步還沒填喔")
        else:
            st.session_state.step += 1
            st.rerun()
