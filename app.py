"""
app.py - App Review Insights 主界面

完整的 App Store 评论分析工作流 UI：
1. 数据采集与清洗（采集来源、清洗统计、数据预览）
2. AI 主题分析（动态主题发现、证据评估、置信度展示）
3. PRD 与版本规划（溯源需求、版本拆分、假设标注）
4. 测试用例（可执行测试用例、溯源到需求与评论）
5. 溯源验证（全链路交叉验证）

数据来源说明：
- Apple RSS API（官方免费接口，仅返回最近~50条评论）
- 支持本地 CSV/JSON 导入
- 所有结论标记数据来源和置信度
"""

import streamlit as st
import pandas as pd
import json
import os
import sys
from pathlib import Path
from datetime import datetime

# 添加当前目录到系统路径
sys.path.insert(0, str(Path(__file__).parent))

from analysis import (
    collect_reviews,
    clean_reviews,
    classify_and_analyze,
    evaluate_evidence,
    generate_prd,
    generate_test_cases,
    validate_traceability,
)

st.set_page_config(
    page_title="App Review Insights",
    page_icon="📱",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ================================================================
# 文件导入弹窗
# ================================================================
@st.dialog("📂 导入评论数据")
def show_import_dialog():
    """弹出的文件选择窗口"""
    st.markdown("##### 选择 CSV 或 JSON 文件")
    st.markdown("— CSV 需包含 `content`（评论内容）和 `rating`（评分）列")
    st.markdown("— JSON 可为数组或 `{\"reviews\": [...]}` 格式")

    uploaded_file = st.file_uploader(
        "上传评论数据文件",
        type=["csv", "json"],
        label_visibility="collapsed",
    )

    if uploaded_file is not None:
        try:
            with st.spinner("正在解析文件..."):
                if uploaded_file.name.endswith(".json"):
                    raw_data = json.loads(uploaded_file.read().decode("utf-8"))
                    raw_df = pd.DataFrame(raw_data["reviews"]) if isinstance(raw_data, dict) and "reviews" in raw_data else pd.DataFrame(raw_data)
                else:
                    raw_df = pd.read_csv(uploaded_file)

                cleaned_result = clean_reviews(raw_df)
                st.session_state.cleaned_df = cleaned_result["data"]
                st.session_state.raw_stats = cleaned_result["stats"]
                st.session_state.data_source = f"本地文件: {uploaded_file.name}"

                # 清除旧的分析结果，确保重新导入可以覆盖
                st.session_state.findings = None
                st.session_state.evidence_eval = None
                st.session_state.prd = None
                st.session_state.test_cases = None
                st.session_state.validation = None

                log_step("数据导入", "完成", f"从 {uploaded_file.name} 导入 {len(raw_df)} 条，清洗后 {cleaned_result['stats']['final_count']} 条")

                st.success(f"✅ 导入成功！共 {cleaned_result['stats']['final_count']} 条评论")

                if cleaned_result["warnings"]:
                    for w in cleaned_result["warnings"]:
                        st.caption(f"⚠️ {w}")

        except Exception as e:
            st.error(f"❌ 文件读取失败: {e}")
            st.info("请检查文件格式是否正确。CSV 需包含 content 和 rating 列，JSON 需为 reviews 数组格式。")

    # 底部按钮——始终渲染，不嵌套在条件分支内
    st.markdown("---")
    col1, col2 = st.columns(2)
    with col1:
        btn_confirm = st.button("✅ 确认并关闭", type="primary", use_container_width=True)
    with col2:
        btn_cancel = st.button("取消", use_container_width=True)

    # 点任一按钮都关闭弹窗（不调用 st.rerun()，按钮点击自动触发 rerun）
    if btn_confirm or btn_cancel:
        st.session_state.show_import_dialog = False

st.title("📱 App Review Insights")
st.caption(
    "AI 驱动的 App Store 评论分析 · 动态主题发现 · 全流程可溯源 · 数据驱动产品决策"
)

# ================================================================
# 初始化会话状态
# ================================================================
INIT_STATE = {
    "cleaned_df": None,
    "raw_stats": None,
    "findings": None,
    "evidence_eval": None,
    "prd": None,
    "test_cases": None,
    "validation": None,
    "goal": "",
    "pipeline_log": [],
    "data_source": None,
    "run_id": None,
    "show_import_dialog": False,
}

for key, default_val in INIT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default_val


def log_step(stage: str, status: str, detail: str = ""):
    """记录管道执行日志"""
    st.session_state.pipeline_log.append({
        "time": datetime.now().strftime("%H:%M:%S"),
        "stage": stage,
        "status": status,
        "detail": detail,
    })


def reset_pipeline():
    """重置所有分析结果（保留数据）"""
    st.session_state.findings = None
    st.session_state.evidence_eval = None
    st.session_state.prd = None
    st.session_state.test_cases = None
    st.session_state.validation = None
    st.session_state.pipeline_log = []


# ================================================================
# 弹窗控制器（放在顶层，不嵌套在任何容器内）
# ================================================================
if st.session_state.show_import_dialog:
    show_import_dialog()

# ================================================================
# 侧边栏
# ================================================================
with st.sidebar:
    st.header("⚙️ 数据源设置")

    # 数据源选择
    data_source = st.radio(
        "数据来源",
        ["在线采集 (Apple RSS API)", "导入本地文件 (CSV/JSON)"],
        index=0,
        help="在线采集使用 Apple 官方 RSS API，本地导入支持 CSV 或 JSON 格式",
    )

    country = "us"
    if data_source.startswith("在线采集"):
        country = st.selectbox(
            "App Store 地区",
            [("us", "🇺🇸 美国"), ("cn", "🇨🇳 中国")],
            format_func=lambda x: x[1],
            index=0,
            help="要求：评论数据必须来自美国 App Store",
        )[0]

    st.markdown("---")
    st.header("📊 处理状态")

    # 管道状态指示器
    stages = [
        ("data", "📁 数据", st.session_state.cleaned_df is not None),
        ("analysis", "🔍 分析", st.session_state.findings is not None),
        ("evidence", "📋 证据评估", st.session_state.evidence_eval is not None),
        ("prd", "📝 PRD", st.session_state.prd is not None),
        ("test", "🧪 测试用例", st.session_state.test_cases is not None),
        ("validate", "✅ 验证", st.session_state.validation is not None),
    ]

    for stage_id, stage_label, done in stages:
        st.markdown(f"{'✅' if done else '⏳'} {stage_label}")

    st.markdown("---")

    if st.button("🔄 重置全部", use_container_width=True):
        for key in INIT_STATE:
            st.session_state[key] = INIT_STATE[key]
        st.rerun()

    st.markdown("---")
    st.header("💾 缓存管理")
    cache_dir = Path(__file__).parent / 'data_cache'
    if cache_dir.exists():
        cache_files = sorted(cache_dir.glob("reviews_*.json"))
        st.caption(f"本地缓存: {len(cache_files)} 个 App")
        if cache_files:
            for f in cache_files:
                # filename: reviews_{app_id}_{country}.json 或旧版 reviews_{app_id}.json
                remainder = f.stem.replace("reviews_", "")
                parts = remainder.split("_")
                app_id = parts[0]
                if len(parts) >= 2 and parts[-1] in ("us", "cn"):
                    country_label = "🇺🇸" if parts[-1] == "us" else "🇨🇳"
                else:
                    country_label = ""
                size_kb = f.stat().st_size / 1024
                st.caption(f"  · App {app_id} {country_label} ({size_kb:.0f} KB)")
            if st.button("🗑️ 清除所有缓存", use_container_width=True, type="secondary"):
                for f in cache_files:
                    f.unlink()
                st.rerun()
    else:
        st.caption("暂无缓存")

# ================================================================
# 主界面 Tab
# ================================================================
tabs = st.tabs([
    "📁 1. 数据采集与清洗",
    "🔍 2. AI 主题分析",
    "📋 3. 证据评估",
    "📝 4. PRD 与版本规划",
    "🧪 5. 测试用例",
    "✅ 6. 溯源验证",
    "📜 7. 执行日志",
])

# ================================================================
# Tab 1: 数据采集与清洗
# ================================================================
with tabs[0]:
    st.subheader("阶段1：获取并清洗 App Store 评论数据")

    # 分析目标输入（两种模式共享）
    with st.container():
        st.markdown("##### 分析目标")
        col_g1, col_g2 = st.columns([3, 1])
        with col_g1:
            preset_goals = [
                "自由分析（全面分析所有反馈）",
                "订阅转化相关",
                "健身课程体验",
                "闪退与 Bug 反馈",
                "新手引导体验",
                "功能请求",
                "低评分评论分析",
            ]
            selected_preset = st.selectbox("快速选择分析目标", preset_goals, index=0, label_visibility="collapsed")

        with col_g2:
            if "自由分析" in selected_preset:
                goal = st.text_input("自定义目标（留空则全面分析）", "", placeholder="例如：分析用户对计费方式的反馈")
                if not goal:
                    goal = "全面分析"
            else:
                goal = st.text_input("修改分析目标", selected_preset.replace("（", ": ").replace("）", ""))
                if not goal:
                    goal = selected_preset
            st.session_state.goal = goal

    st.divider()

    # ---- 在线采集模式 ----
    if data_source.startswith("在线采集"):
        default_url = "https://apps.apple.com/us/app/workout-for-women-home-gym/id839285684"
        url = st.text_input("App Store 链接", value=default_url, key="input_url")

        col_s1, col_s2 = st.columns([2, 1])
        with col_s1:
            max_reviews = st.slider("采集评论数量", min_value=50, max_value=500, value=500, step=50,
                                    help="RSS API 每页约 50 条，最大 500 条")
        with col_s2:
            st.caption("")  # vertical spacer
            st.caption(f"≈ {max(1, max_reviews // 50)} 页")

        if st.button("🚀 开始采集数据", type="primary", use_container_width=True):
            reset_pipeline()
            log_step("数据采集", "开始")

            if "/id" not in url:
                st.error("❌ 链接格式不正确，缺少 /id。示例格式：/id839285684")
                st.stop()

            app_id = url.split("/id")[-1].split("?")[0].strip()
            app_id = "".join(c for c in app_id if c.isdigit())

            log_step("数据采集", "进行中", f"App ID: {app_id}, 地区: {country}")

            with st.status("正在采集评论数据...", expanded=True) as status:
                st.write(f"📡 目标 App ID: {app_id}")
                st.write(f"🌍 商店地区: {'美国' if country == 'us' else '中国'}")
                st.write(f"📄 目标采集: {max_reviews} 条（{max(1, max_reviews // 50)} 页）")

                max_pages = max(1, max_reviews // 50)
                result = collect_reviews(app_id=app_id, country=country, use_cache=True, max_pages=max_pages)

                if result["success"]:
                    raw_df = result["data"]
                    st.write(f"✅ {result['message']}")
                    status.update(label="✅ 数据采集完成", state="complete")
                    log_step("数据采集", "完成", f"采集到 {len(raw_df)} 条评论")

                    with st.spinner("正在清洗数据..."):
                        cleaned_result = clean_reviews(raw_df)
                        st.session_state.cleaned_df = cleaned_result["data"]
                        st.session_state.raw_stats = cleaned_result["stats"]
                        source_map = {
                            "rss": f"Apple RSS API ({country})",
                            "cache": "本地缓存 (之前采集的数据)",
                            "sample_data": "示例数据 (sample_reviews.json)",
                        }
                        st.session_state.data_source = source_map.get(result["source"], result["source"])

                    log_step("数据清洗", "完成",
                             f"原始{cleaned_result['stats']['raw_count']}条 → 清洗后{cleaned_result['stats']['final_count']}条")

                    stats = cleaned_result["stats"]
                    col_a, col_b, col_c, col_d = st.columns(4)
                    col_a.metric("原始评论数", stats["raw_count"])
                    col_b.metric("空内容移除", stats["empty_removed"])
                    col_c.metric("重复移除", stats["dedup_removed"])
                    col_d.metric("清洗后数量", stats["final_count"])

                    if cleaned_result["warnings"]:
                        for w in cleaned_result["warnings"]:
                            st.warning(w)
                else:
                    st.error(f"❌ 数据采集失败: {result['message']}")
                    st.info("💡 请检查：① 网络连接是否正常 ② App ID 是否正确 ③ 该地区是否有评论")
                    st.info("📂 或者切换到「导入本地文件」模式使用示例数据")
                    status.update(label="❌ 采集失败", state="error")
                    log_step("数据采集", "失败", result["message"])
                    st.stop()

    # ---- 本地导入模式 ----
    else:
        st.markdown("##### 从本地文件导入评论数据")
        st.markdown("支持 **CSV** 或 **JSON** 格式，评论需包含 `content`（内容）和 `rating`（评分）列")

        if st.button("📂 选择本地文件", type="primary", use_container_width=True):
            st.session_state.show_import_dialog = True
            st.rerun()

    # ---- 数据展示 ----
    if st.session_state.cleaned_df is not None:
        st.markdown("---")
        st.markdown("### 📊 数据预览")

        df = st.session_state.cleaned_df

        # 数据概览指标
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("评论总数", len(df))
        if "rating" in df.columns:
            col2.metric("平均评分", f"{df['rating'].mean():.1f}")
            rating_dist = df["rating"].value_counts().sort_index()
            col3.metric("5星占比", f"{(rating_dist.get(5, 0) / len(df) * 100):.0f}%")
            col4.metric("1星数量", int(rating_dist.get(1, 0)))

        # 评分分布
        if "rating" in df.columns:
            st.markdown("**评分分布**")
            rating_counts = df["rating"].value_counts().sort_index()
            chart_data = pd.DataFrame({"评分": rating_counts.index, "数量": rating_counts.values})
            st.bar_chart(chart_data.set_index("评分"), height=200)

        st.markdown("**评论列表**")
        display_cols = [c for c in ["review_id", "user", "rating", "title", "content", "date"] if c in df.columns]
        st.dataframe(df[display_cols], use_container_width=True)

        # 数据来源标注
        if st.session_state.data_source:
            st.caption(f"📡 数据来源: {st.session_state.data_source}")
        st.caption("⚠️ Apple RSS API 仅返回最近评论，不代表完整历史数据")

# ================================================================
# Tab 2: AI 主题分析
# ================================================================
with tabs[1]:
    st.subheader("阶段2：模型驱动的动态主题发现")

    if st.session_state.cleaned_df is None:
        st.warning("⚠️ 请先在「数据采集与清洗」标签页获取数据")
    else:
        st.markdown(f"**当前数据**: {len(st.session_state.cleaned_df)} 条评论 · 目标: {st.session_state.goal}")

        col1, col2 = st.columns([1, 3])
        with col1:
            analyze_btn = st.button("🔍 开始 AI 分析", type="primary", use_container_width=True)
        with col2:
            st.caption("分析使用大语言模型（LLM）进行动态主题发现，非固定关键词匹配")

        if analyze_btn or (st.session_state.findings is None and st.session_state.cleaned_df is not None):
            if analyze_btn:
                reset_pipeline()
                log_step("主题分析", "开始")

            with st.status("🔍 AI 正在逐批分析评论...", expanded=True) as status:
                # 实时展示 AI 思考过程
                thinking_area = st.empty()
                result_area = st.empty()

                def on_ai_status(phase, msg):
                    if phase == "thinking":
                        thinking_area.markdown(f"🤔 **{msg}**")
                    else:
                        result_area.markdown(f"✅ {msg}")

                findings = classify_and_analyze(
                    st.session_state.cleaned_df,
                    st.session_state.goal,
                    status_callback=on_ai_status,
                )
                st.session_state.findings = findings

                themes = findings.get("themes", [])
                stats = findings.get("deterministic_stats", {})

                st.success(f"✅ 分析完成！共 {stats.get('total_reviews', 0)} 条评论，模型发现 {len(themes)} 个主题")
                log_step("主题分析", "完成", f"发现 {len(themes)} 个主题")

                # 显示分析标记
                st.info("📌 **模型驱动分析**: 主题发现和问题归纳由 LLM 完成，置信度和证据已标注")

                if findings.get("errors"):
                    for err in findings["errors"]:
                        st.warning(f"⚠️ {err}")

                status.update(label="✅ AI 分析完成", state="complete")

        if st.session_state.findings:
            findings = st.session_state.findings
            themes = findings.get("themes", [])
            stats = findings.get("deterministic_stats", {})

            # 确定性统计区块（与模型结论分开展示）
            st.markdown("### 📊 确定性统计数据（规则生成）")
            col1, col2, col3 = st.columns(3)
            col1.metric("评论总数", stats.get("total_reviews", 0))
            col2.metric("平均评分", stats.get("average_rating", "?"))
            col3.metric("处理批次", findings.get("batch_count", 0))

            batch_note = (
                f"💡 **什么是处理批次？** 为适应 LLM 的上下文长度限制，"
                f"{stats.get('total_reviews', 0)} 条评论被分为 {findings.get('batch_count', 0)} 批（每批约 25 条），"
                f"LLM 逐批分析后合并结果。跨批次的相同主题会自动合并。"
            )
            st.caption(batch_note)

            st.markdown("### 🎯 模型发现的主题（LLM 生成）")
            st.caption("以下主题由大语言模型从评论中动态发现并归纳")

            if not themes:
                st.warning("未发现明确的主题。可能原因：① 评论内容过于分散 ② 评论数量不足 ③ LLM 解析异常")
            else:
                for i, theme in enumerate(themes):
                    with st.container():
                        conf = theme.get("confidence", "medium")
                        conf_icon = {"high": "🟢", "medium": "🟡", "low": "🔴"}.get(conf, "⚪")

                        st.markdown(f"#### {conf_icon} {theme.get('theme', '未命名主题')}")

                        col1, col2, col3 = st.columns(3)
                        col1.metric("支持评论数", theme.get("support_count", 0))
                        col2.metric("置信度", conf)
                        col3.metric("批次数", len(theme.get("batches", [])))

                        st.markdown(f"**摘要**: {theme.get('summary', '')}")

                        if theme.get("problems"):
                            st.markdown("**具体问题**:")
                            for prob in theme["problems"]:
                                st.markdown(f"- {prob}")

                        if theme.get("contradictions") and theme["contradictions"] != "无显著矛盾":
                            st.warning(f"⚠️ **矛盾证据**: {theme['contradictions']}")

                        if theme.get("confidence_reason"):
                            st.caption(f"📌 置信度说明: {theme['confidence_reason']}")

                        with st.expander("查看支持评论 Excerpts 和 ID"):
                            if theme.get("sample_excerpts"):
                                st.markdown("**评论摘录**:")
                                for ex in theme["sample_excerpts"]:
                                    st.markdown(f"> {ex}")
                            st.caption(f"评论ID列表: {theme.get('support_review_ids', [])}")
                            st.caption(f"is_deterministic: {theme.get('is_deterministic', False)}")

                        st.divider()

            # 数据质量说明
            if findings.get("data_quality_notes"):
                with st.expander("📋 数据质量说明"):
                    st.markdown(findings["data_quality_notes"])
                    if findings.get("warnings"):
                        st.warning("**告警**: " + " | ".join(findings["warnings"]))

# ================================================================
# Tab 3: 证据评估
# ================================================================
with tabs[2]:
    st.subheader("阶段3：证据充分性评估")

    if st.session_state.findings is None:
        st.warning("⚠️ 请先在「AI 主题分析」标签页完成分析")
    else:
        if st.button("📋 评估证据充分性", type="primary", use_container_width=False):
            log_step("证据评估", "开始")
            with st.status("正在评估证据充分性...", expanded=True) as status:
                evidence_eval = evaluate_evidence(
                    st.session_state.findings,
                    st.session_state.goal,
                )
                st.session_state.evidence_eval = evidence_eval
                status.update(label="✅ 证据评估完成", state="complete")
                log_step("证据评估", "完成")

        if st.session_state.evidence_eval:
            eval_result = st.session_state.evidence_eval

            sufficiency = eval_result.get("overall_sufficiency", "unknown")
            sufficiency_map = {
                "sufficient": ("✅ 充分", "green"),
                "partial": ("🟡 部分充分", "orange"),
                "insufficient": ("🔴 不足", "red"),
            }
            label, color = sufficiency_map.get(sufficiency, ("未知", "gray"))
            st.markdown(f"### 整体评估：{label}")

            st.markdown(f"**评估详情**: {eval_result.get('assessment', '')}")

            # 证据缺口
            if eval_result.get("gaps"):
                st.markdown("### 📌 证据缺口")
                for gap in eval_result["gaps"]:
                    severity_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(gap.get("severity", "low"), "⚪")
                    st.markdown(f"{severity_icon} **{gap.get('gap', '')}**")
                    st.markdown(f"  - 严重程度: {gap.get('severity', '')}")
                    st.markdown(f"  - 建议: {gap.get('suggestion', '')}")

            # 矛盾反馈
            if eval_result.get("conflicting_feedback"):
                st.markdown("### ⚠️ 矛盾反馈")
                for cf in eval_result["conflicting_feedback"]:
                    st.markdown(f"- **{cf.get('topic', '')}**: {cf.get('detail', '')}")

            # 假设
            if eval_result.get("assumptions_made"):
                st.markdown("### 🤔 基于假设的结论")
                for ass in eval_result["assumptions_made"]:
                    st.markdown(f"- **{ass.get('assumption', '')}**: {ass.get('reason', '')}")

            st.markdown(f"**建议方案**: {eval_result.get('recommendation', '')}")

            if not eval_result.get("is_model_driven"):
                st.info("ℹ️ 此评估基于规则逻辑（LLM 不可用时的降级方案）")

# ================================================================
# Tab 4: PRD 与版本规划
# ================================================================
with tabs[3]:
    st.subheader("阶段4：生成 PRD 和版本计划")

    if st.session_state.findings is None:
        st.warning("⚠️ 请先完成「AI 主题分析」")
    else:
        goal = st.session_state.goal
        st.markdown(f"**分析目标**: {goal} | **已发现主题**: {len(st.session_state.findings.get('themes', []))}")

        if st.button("📝 生成 PRD", type="primary", use_container_width=False):
            log_step("PRD 生成", "开始")
            with st.status("正在基于分析结果生成 PRD...", expanded=True) as status:
                prd = generate_prd(
                    st.session_state.findings,
                    st.session_state.goal,
                )
                st.session_state.prd = prd
                status.update(label="✅ PRD 生成完成", state="complete")
                log_step("PRD 生成", "完成")

        if st.session_state.prd:
            prd = st.session_state.prd

            # 数据基础说明
            if "data_basis" in prd:
                st.markdown("### 📋 数据基础")
                db = prd["data_basis"]
                st.markdown(f"- 分析评论数: {db.get('total_reviews_analyzed', 'N/A')}")
                st.markdown(f"- 采集方式: {db.get('data_collection_date', 'N/A')}")
                if db.get("limitations"):
                    for lim in db["limitations"]:
                        st.warning(f"⚠️ {lim}")

            st.markdown(f"## {prd.get('prd_title', '产品需求文档')}")
            st.caption(f"模型驱动: {prd.get('is_model_driven', False)}")

            # 按版本展示
            for ver in prd.get("versions", []):
                with st.container():
                    st.subheader(f"📦 {ver.get('version', '未命名版本')}")
                    st.markdown(f"*{ver.get('description', '')}*")

                    reqs = ver.get("requirements", [])
                    if not reqs:
                        st.info("该版本暂无需求")
                    else:
                        for req in reqs:
                            is_assumption = req.get("assumption", False)
                            priority = req.get("priority", "P2")
                            priority_color = {"P0": "🔴", "P1": "🟡", "P2": "🟢"}.get(priority, "⚪")

                            with st.expander(
                                f"{priority_color} {req.get('id', '')} [{priority}] "
                                f"{'⚠️ 假设' if is_assumption else '✅ 有证据'} - {req.get('description', '')[:60]}"
                            ):
                                st.markdown(f"**描述**: {req.get('description', '')}")
                                st.markdown(f"**理由**: {req.get('rationale', '')}")
                                st.markdown(f"**验收标准**:")
                                for ac in req.get("acceptance_criteria", []):
                                    st.markdown(f"- {ac}")

                                with st.expander("查看溯源信息"):
                                    st.caption(f"**来源评论ID**: {req.get('source_review_ids', [])}")
                                    if is_assumption:
                                        st.warning(f"⚠️ **假设原因**: {req.get('assumption_reason', '未说明')}")

            # Out of scope
            if prd.get("out_of_scope"):
                st.markdown("### 🚫 不在此次规划中")
                for oos in prd["out_of_scope"]:
                    st.markdown(f"- {oos}")

            # Risks
            if prd.get("risks"):
                st.markdown("### ⚡ 风险与缓解措施")
                for risk in prd["risks"]:
                    st.markdown(f"- **{risk.get('risk', '')}** → {risk.get('mitigation', '')}")

# ================================================================
# Tab 5: 测试用例
# ================================================================
with tabs[4]:
    st.subheader("阶段5：生成测试用例")

    if st.session_state.prd is None or st.session_state.findings is None:
        st.warning("⚠️ 请先完成「AI 主题分析」和「PRD 生成」")
    else:
        num_reqs = sum(len(v.get("requirements", [])) for v in st.session_state.prd.get("versions", []))
        st.markdown(f"**PRD 需求数**: {num_reqs}")

        if st.button("🧪 生成测试用例", type="primary", use_container_width=False):
            log_step("测试用例", "开始")
            with st.status("正在根据 PRD 和用户反馈生成测试用例...", expanded=True) as status:
                test_cases = generate_test_cases(
                    st.session_state.prd,
                    st.session_state.findings,
                )
                st.session_state.test_cases = test_cases
                status.update(label="✅ 测试用例生成完成", state="complete")
                log_step("测试用例", "完成", f"生成 {len(test_cases.get('test_cases', []))} 个用例")

        if st.session_state.test_cases:
            tc = st.session_state.test_cases
            case_list = tc.get("test_cases", [])

            st.markdown(f"### 测试用例列表（共 {len(case_list)} 个）")
            st.caption(f"模型驱动: {tc.get('is_model_driven', False)}")

            for case in case_list:
                with st.expander(f"{case.get('id', '')}: {case.get('scenario', '')}"):
                    st.markdown(f"**关联需求**: {case.get('requirement_id', '')}")
                    st.markdown(f"**类型**: {case.get('type', 'functional')}")

                    if case.get("precondition"):
                        st.markdown(f"**前置条件**: {case['precondition']}")

                    steps = case.get("steps", [])
                    if isinstance(steps, list):
                        st.markdown("**测试步骤**:")
                        for i, step in enumerate(steps, 1):
                            st.markdown(f"  {i}. {step}")
                    else:
                        st.markdown(f"**测试步骤**: {steps}")

                    st.markdown(f"**预期结果**: {case.get('expected', '')}")

                    st.caption(f"**源评论ID**: {case.get('review_ids', [])}")

            # 覆盖率分析
            if tc.get("coverage_analysis"):
                st.markdown("### 📊 覆盖率分析")
                st.markdown(tc["coverage_analysis"])

            # 导出
            st.markdown("---")
            export_data = json.dumps(tc, ensure_ascii=False, indent=2)
            st.download_button(
                label="📥 导出测试用例 (JSON)",
                data=export_data,
                file_name="test_cases.json",
                mime="application/json",
                use_container_width=False,
            )

# ================================================================
# Tab 6: 溯源验证
# ================================================================
with tabs[5]:
    st.subheader("阶段6：全链路溯源验证")

    if all(v is not None for v in [st.session_state.findings, st.session_state.prd, st.session_state.test_cases]):
        if st.button("✅ 执行溯源验证", type="primary", use_container_width=False):
            log_step("溯源验证", "开始")
            with st.status("正在验证从评论到需求的完整溯源链...", expanded=True) as status:
                validation = validate_traceability(
                    st.session_state.findings,
                    st.session_state.prd,
                    st.session_state.test_cases,
                )
                st.session_state.validation = validation
                status.update(label="✅ 验证完成", state="complete")
                log_step("溯源验证", "完成")

        if st.session_state.validation:
            val = st.session_state.validation

            # 整体状态
            all_pass = all(v.get("status") == "pass" for v in val.get("validation_results", []))
            all_fail = all(v.get("status") == "fail" for v in val.get("validation_results", []))

            if all_pass:
                st.success("✅ 溯源链验证通过！所有需求均有用户评论支持且有测试用例覆盖")
            elif all_fail:
                st.error("❌ 溯源链存在严重断裂")
            else:
                st.warning("⚠️ 溯源链部分通过，存在需要关注的问题")

            st.markdown(f"**整体评估**: {val.get('overall_assessment', '')}")

            # 逐项验证结果
            st.markdown("### 验证详情")
            for v_result in val.get("validation_results", []):
                status_icon = {
                    "pass": "✅", "warning": "⚠️", "fail": "❌"
                }.get(v_result.get("status", ""), "❓")

                with st.expander(f"{status_icon} {v_result.get('item', '')} ({v_result.get('type', '')})"):
                    st.markdown(f"**有评论支持**: {'是' if v_result.get('has_review_support') else '否'}")
                    if v_result.get("review_ids_found"):
                        st.markdown(f"**找到的评论ID**: {v_result['review_ids_found']}")

                    if v_result.get("issues"):
                        st.warning("**问题**:")
                        for issue in v_result["issues"]:
                            st.markdown(f"- {issue}")

            # 无依据的需求
            if val.get("unsubstantiated_requirements"):
                st.markdown("### ❌ 无依据的需求（需要处理）")
                for unsub in val["unsubstantiated_requirements"]:
                    st.markdown(f"- **{unsub.get('req_id', '')}**: {unsub.get('reason', '')}")
                    st.markdown(f"  → 建议操作: {unsub.get('action', 'review')}")

            # 建议
            if val.get("recommendations"):
                st.markdown("### 💡 改进建议")
                for rec in val["recommendations"]:
                    st.markdown(f"- {rec}")

            if not val.get("is_model_driven"):
                st.info("ℹ️ 此验证基于规则逻辑（LLM 不可用时的降级方案）")
    else:
        st.warning("⚠️ 请先完成所有前置阶段：AI 分析 → PRD → 测试用例")

# ================================================================
# Tab 7: 执行日志
# ================================================================
with tabs[6]:
    st.subheader("📜 管道执行日志")

    if st.session_state.pipeline_log:
        log_df = pd.DataFrame(st.session_state.pipeline_log)
        st.dataframe(log_df, use_container_width=True, hide_index=True)

        st.markdown("### 完整管道状态")
        stages_summary = {
            "数据": st.session_state.cleaned_df is not None,
            "AI 分析": st.session_state.findings is not None,
            "证据评估": st.session_state.evidence_eval is not None,
            "PRD": st.session_state.prd is not None,
            "测试用例": st.session_state.test_cases is not None,
            "溯源验证": st.session_state.validation is not None,
        }
        for stage, done in stages_summary.items():
            st.markdown(f"{'✅' if done else '⏳'} {stage}")
    else:
        st.info("暂无执行记录，请先从数据采集开始")

    # 运行信息
    st.markdown("---")
    st.markdown("### ℹ️ 系统信息")
    st.markdown("**LLM 提供商**: DashScope (通义千问)")
    st.markdown("**模型**: qwen-turbo")
    st.markdown("**数据来源**: Apple RSS API (官方免费接口)")
    st.markdown("**⚠️ 数据限制**: RSS API 仅返回最近 ~50 条评论")

    # 数据导出
    if st.session_state.cleaned_df is not None:
        st.markdown("---")
        csv_data = st.session_state.cleaned_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 导出清洗后评论 (CSV)",
            data=csv_data,
            file_name="cleaned_reviews.csv",
            mime="text/csv",
        )
