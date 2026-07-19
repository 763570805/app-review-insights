"""
analysis.py - App Store 评论分析核心逻辑

模块设计说明：
1. 数据采集：使用 Apple RSS API（官方免费接口，无需认证）
2. 数据清洗：确定性规则（去重、空值处理、字段格式化）
3. 语义分析：模型驱动的动态主题发现（非固定分类）
4. 证据溯源：每个结论都关联源评论ID
5. 不确定性评估：区分确定性统计与模型推断

数据源限制：
- Apple RSS API 仅返回最近 ~50 条评论，无法获取历史数据
- 评论数据会标明采集时间，避免误解为完整数据
"""

import pandas as pd
import json
import os
import logging
import time
import re
from pathlib import Path
from typing import Optional
import requests
from dotenv import load_dotenv

# 加载环境变量
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# ============================================================
# 第1阶段：数据采集（确定性规则）
# ============================================================

def fetch_reviews_via_rss(app_id: str, country: str = "us", max_pages: int = 10) -> pd.DataFrame:
    """
    使用 Apple RSS API 采集评论（官方免费接口）

    API 说明：
    - 接口地址: https://itunes.apple.com/{country}/rss/customerreviews/page={page}/id={app_id}/sortby=mostrecent/json
    - 限制: 每页约 5 条，最多 10 页，仅返回最近评论
    - 无需认证，但有频率限制（建议间隔 0.5s）

    参数:
        app_id: App Store ID（如 839285684）
        country: 商店地区（us=美国, cn=中国等）
        max_pages: 最大页数

    返回: DataFrame，包含字段 [user, rating, title, content, date]
    """
    all_entries = []

    for page in range(1, max_pages + 1):
        url = (
            f"https://itunes.apple.com/{country}/rss/customerreviews"
            f"/page={page}/id={app_id}/sortby=mostrecent/json"
        )
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            entries = data.get("feed", {}).get("entry", [])

            # 第一条通常是 app 元数据（不含 im:rating），需要过滤
            reviews = [e for e in entries if "im:rating" in e]
            all_entries.extend(reviews)

            logging.info(f"RSS 第 {page} 页: 获取到 {len(reviews)} 条评论")

            if len(reviews) == 0:
                logging.info("RSS 无更多评论，停止分页")
                break

            time.sleep(0.5)  # 频率限制

        except requests.exceptions.RequestException as e:
            logging.warning(f"RSS 第 {page} 页请求失败: {e}")
            break
        except json.JSONDecodeError as e:
            logging.warning(f"RSS 第 {page} 页 JSON 解析失败: {e}")
            break

    if not all_entries:
        logging.warning("RSS API 未返回任何评论")
        return pd.DataFrame()

    records = []
    for entry in all_entries:
        records.append({
            "user": entry.get("author", {}).get("name", {}).get("label", "unknown"),
            "rating": int(entry.get("im:rating", {}).get("label", 0)),
            "title": entry.get("title", {}).get("label", ""),
            "content": entry.get("content", {}).get("label", ""),
            "date": entry.get("updated", {}).get("label", ""),
        })

    df = pd.DataFrame(records)
    logging.info(f"RSS 共采集到 {len(df)} 条评论")
    return df


def cache_reviews_locally(df: pd.DataFrame, app_id: str, country: str = "us"):
    """将采集的评论数据缓存到本地 data_cache/"""
    try:
        cache_dir = Path(__file__).parent / 'data_cache'
        cache_dir.mkdir(exist_ok=True)
        cache_path = cache_dir / f'reviews_{app_id}_{country}.json'
        data = {
            'app_id': app_id,
            'country': country,
            'collected_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'count': len(df),
            'reviews': df.to_dict(orient='records'),
        }
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logging.info(f"评论数据已缓存到 {cache_path}")
    except Exception as e:
        logging.warning(f"缓存评论数据失败: {e}")


def load_cached_reviews(app_id: str, country: str = "us") -> pd.DataFrame:
    """加载本地缓存的评论数据"""
    try:
        cache_path = Path(__file__).parent / 'data_cache' / f'reviews_{app_id}_{country}.json'
        if cache_path.exists():
            with open(cache_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            df = pd.DataFrame(data['reviews'])
            logging.info(f"从缓存加载了 {len(df)} 条评论 (app_id={app_id}, country={country})")
            return df
    except Exception as e:
        logging.warning(f"加载缓存失败: {e}")
    return pd.DataFrame()


def collect_reviews(app_id: str, country: str = "us", use_cache: bool = True, max_pages: int = 10) -> dict:
    """
    采集评论数据的统一入口

    使用 Apple RSS API 采集，支持本地缓存和自动降级。
    采集失败时自动尝试以下替代方案：
    1. 本地缓存 (data_cache/)
    2. 示例数据 (sample_reviews.json)

    参数:
        app_id: App Store ID
        country: 商店地区（us/cn）
        use_cache: 是否优先使用缓存
        max_pages: 采集页数（每页约 50 条）

    返回: {
        "success": True/False,
        "data": DataFrame,
        "message": "状态信息",
        "source": "rss/cache/sample_data/fallback"
    }
    """
    result = {"success": False, "data": pd.DataFrame(), "message": "", "source": ""}

    # Step 0: 检查本地缓存（按 App + 地区分别缓存）
    if use_cache:
        cached = load_cached_reviews(app_id, country)
        if not cached.empty:
            result["success"] = True
            result["data"] = cached
            result["message"] = f"从本地缓存加载 {len(cached)} 条评论"
            result["source"] = "cache"
            return result

    # Step 1: RSS API
    rss_failed = False
    try:
        df = fetch_reviews_via_rss(app_id, country, max_pages=max_pages)
        if not df.empty:
            cache_reviews_locally(df, app_id, country)
            result["success"] = True
            result["data"] = df
            result["message"] = f"成功从 RSS API 采集到 {len(df)} 条评论"
            result["source"] = "rss"
            return result
        else:
            rss_failed = True
    except Exception as e:
        logging.error(f"RSS 采集失败: {e}")
        rss_failed = True

    # Step 2: RSS 失败时，检查本地示例数据
    if rss_failed:
        sample_path = Path(__file__).parent / 'sample_reviews.json'
        if sample_path.exists():
            try:
                with open(sample_path, 'r', encoding='utf-8') as f:
                    sample_data = json.load(f)
                df = pd.DataFrame(sample_data['reviews'])
                result["success"] = True
                result["data"] = df
                result["message"] = (
                    f"Apple RSS API 暂时不可用，已自动切换到本地示例数据（{len(df)} 条）。"
                    f"如需分析其他 App，请通过「导入本地文件」功能上传评论数据。"
                )
                result["source"] = "sample_data"
                return result
            except Exception as e:
                logging.warning(f"加载示例数据失败: {e}")

    result["message"] = "所有采集方式均失败。Apple RSS API 可能暂时不可用，请尝试导入本地文件。"
    return result


# ============================================================
# 第二阶段：数据清洗（确定性规则）
# ============================================================

# 常见列名映射（用户导入的数据可能用不同的列名）
# 每个标准字段对应一组可能的别名，支持精确匹配和关键词子串匹配
COLUMN_ALIASES = {
    "content": [
        "content", "review", "review_text", "review_content",
        "text", "comment", "body", "feedback", "message",
        "description", "detail", "remarks", "opinion",
        # 中文常见列名
        "评论内容", "评论", "内容", "评价内容", "反馈",
    ],
    "rating": [
        "rating", "rate", "score", "star", "stars",
        "review_score", "customer_rating", "user_rating",
        # 中文常见列名
        "评分", "星级", "分数", "评价",
    ],
    "user": [
        "user", "username", "user_name", "author", "reviewer",
        "nickname", "customer", "customer_name", "reviewer_name",
        # 中文常见列名
        "用户", "用户名", "作者", "昵称", "评价人",
    ],
    "title": [
        "title", "subject", "review_title", "heading",
        "headline", "summary", "short_description",
        # 中文常见列名
        "标题", "主题", "概要",
    ],
    "date": [
        "date", "datetime", "timestamp", "time",
        "created_at", "updated_at", "review_date",
        "posted", "post_date", "submitted",
        # 中文常见列名
        "日期", "时间", "创建时间", "更新时间", "评价时间",
    ],
}


def _normalize_columns(df: pd.DataFrame) -> tuple:
    """
    将不同列名智能映射为标准列名。

    两阶段策略：
    1. 精确匹配：直接查别名表
    2. 模糊匹配：关键词子串匹配（处理未预见到的列名变体）
    """
    warnings = []
    rename_map = {}
    df_cols_lower = {c.lower().strip(): c for c in df.columns}

    # Phase 1: 精确匹配别名
    for standard_name, aliases in COLUMN_ALIASES.items():
        if standard_name in df.columns:
            continue
        for alias in aliases:
            if alias in df.columns:
                rename_map[alias] = standard_name
                break
            elif alias in df_cols_lower:
                rename_map[df_cols_lower[alias]] = standard_name
                break

    # Phase 2: 关键词子串模糊匹配（处理不在别名表中的列名）
    # 构建关键词倒排索引：keyword → standard_name
    keyword_index = {}
    for std_name, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            # 只取有区分度的关键词（长度 >= 3）
            if len(alias) >= 3 and alias not in keyword_index:
                keyword_index[alias] = std_name

    # 按关键词长度降序匹配（更长的关键词更精确，优先匹配）
    sorted_keywords = sorted(keyword_index.items(), key=lambda x: -len(x[0]))

    already_mapped_cols = set(rename_map.keys())
    # 还没被映射的标准字段
    mapped_std = set(rename_map.values())
    if "content" in df.columns:
        mapped_std.add("content")
    needed_std = {s for s in ["content", "rating", "user", "title", "date"] if s not in mapped_std}

    if needed_std:
        for col_lower, col_orig in df_cols_lower.items():
            # 跳过已映射的列，或已经是标准名的列
            if col_orig in already_mapped_cols or col_lower in rename_map:
                continue
            if col_lower in {"content", "rating", "user", "title", "date"}:
                continue

            for keyword, std_name in sorted_keywords:
                if std_name not in needed_std:
                    continue
                if keyword in col_lower:
                    rename_map[col_orig] = std_name
                    if std_name in needed_std:
                        needed_std.remove(std_name)
                    break

    if rename_map:
        df = df.rename(columns=rename_map)
        msg = f"规则匹配映射列名: {rename_map}"
        warnings.append(msg)

    # Phase 3: LLM 兜底——如果 content 或 rating 仍未找到，让 LLM 分析数据样例
    still_missing = [c for c in ["content", "rating"] if c not in df.columns]
    if still_missing:
        llm_map, explanation = _guess_columns_via_llm(df)
        if llm_map:
            df = df.rename(columns=llm_map)
            detail = f"LLM 推断映射: {llm_map}"
            if explanation:
                detail += f"（{explanation}）"
            warnings.append(detail)

    return df, warnings


def clean_reviews(df: pd.DataFrame) -> dict:
    """
    清洗评论数据，返回清洗统计和结果。

    清洗规则（全部为确定性操作）：
    1. 自动适配不同列名（如 review→content, rate→rating）
    2. 去除内容为空的评论
    3. 基于(user, content)去重
    4. 去除无效评分（不在1-5范围内）
    5. 生成唯一 review_id
    6. 截断过长的评论
    7. 填充缺失字段

    返回: {
        "data": 清洗后的 DataFrame,
        "stats": {...},
        "warnings": [...]
    }
    """
    warnings = []

    # 0. 自动适配列名
    df, col_warnings = _normalize_columns(df)
    warnings.extend(col_warnings)

    raw_count = len(df)

    # 1. 确保关键字段存在
    missing_required = []
    for col in ["content", "rating"]:
        if col not in df.columns:
            missing_required.append(col)
    if missing_required:
        mapping_hint = col_warnings[0] if col_warnings else "无匹配"
        warnings.append(
            f"缺少必要字段: {missing_required}。"
            f"文件中的列名: {list(df.columns)}。"
            f"系统已尝试自动匹配（{mapping_hint}），但未能找到评论内容(content)和评分(rating)列。"
            f"请确保数据包含评论内容和评分信息。"
        )
        return {"data": pd.DataFrame(), "stats": {"raw_count": raw_count, "final_count": 0},
                "warnings": warnings}

    # 2. 去除内容为空的评论
    before = len(df)
    df = df.dropna(subset=["content"])
    df = df[df["content"].astype(str).str.strip() != ""]
    empty_removed = before - len(df)
    if empty_removed > 0:
        warnings.append(f"移除了 {empty_removed} 条空内容评论")

    # 3. 基于(user, content)去重（如果 user 字段不存在，仅基于 content 去重）
    dedup_cols = ["user", "content"] if "user" in df.columns else ["content"]
    before = len(df)
    df = df.drop_duplicates(subset=dedup_cols, keep="first")
    dedup_removed = before - len(df)
    if dedup_removed > 0:
        warnings.append(f"移除了 {dedup_removed} 条重复评论")

    # 4. 无效评分过滤
    before = len(df)
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df = df[(df["rating"] >= 1) & (df["rating"] <= 5)]
    invalid_rating = before - len(df)
    if invalid_rating > 0:
        warnings.append(f"移除了 {invalid_rating} 条无效评分评论")

    # 5. 截断过长的评论
    df["content"] = df["content"].astype(str).apply(lambda x: x[:2000])

    # 6. 生成唯一 review_id
    df = df.reset_index(drop=True)
    df["review_id"] = range(1, len(df) + 1)

    # 7. 填充缺失的可选字段
    for col in ["user", "title", "date"]:
        if col not in df.columns:
            df[col] = ""

    stats = {
        "raw_count": raw_count,
        "empty_removed": empty_removed,
        "dedup_removed": dedup_removed,
        "invalid_rating_removed": invalid_rating,
        "final_count": len(df),
    }

    return {"data": df, "stats": stats, "warnings": warnings}


# ============================================================
# LLM 调用工具
# ============================================================

def call_llm(messages: list, model: str = "qwen-turbo") -> Optional[str]:
    """
    调用 DashScope API (通义千问)

    使用环境变量 DASHSCOPE_API_KEY 进行认证。
    如果 API Key 未配置或调用失败，返回 None。

    参数:
        messages: OpenAI 格式的消息列表 [{"role": "...", "content": "..."}]
        model: 模型名称，默认 qwen-turbo

    返回: 模型响应文本，或 None（失败时）
    """
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        logging.error("DASHSCOPE_API_KEY 未配置")
        return None

    url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,         # 降低温度，减少幻觉
        "max_tokens": 4096,
        "top_p": 0.9,
    }

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        result = resp.json()
        return result["choices"][0]["message"]["content"]
    except requests.exceptions.RequestException as e:
        logging.error(f"LLM 调用失败: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logging.error(f"响应内容: {e.response.text[:500]}")
        return None
    except (KeyError, json.JSONDecodeError) as e:
        logging.error(f"LLM 响应解析失败: {e}")
        return None


def _parse_llm_json(text: str) -> Optional[dict]:
    """从 LLM 响应中提取并解析 JSON"""
    if not text:
        return None
    # 移除 markdown 代码块标记
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logging.warning(f"JSON 解析失败: {e}")
        # 尝试修复常见问题：尾随逗号
        try:
            text = re.sub(r',\s*([\]}])', r'\1', text)
            return json.loads(text)
        except json.JSONDecodeError:
            return None


def _guess_columns_via_llm(df: pd.DataFrame) -> tuple:
    """
    LLM 兜底——让模型看数据样例猜测列名映射。

    当规则匹配无法找到 content/rating 时调用。
    返回 (rename_map_dict, explanation_or_None)。
    """
    from prompts import get_guess_columns_prompt

    cols = list(df.columns)
    # 取前 3 行作为样例
    sample_df = df.head(3).astype(str)
    sample_lines = []
    for i, row in sample_df.iterrows():
        line = " | ".join(f"{c}={row[c]}" for c in cols)
        sample_lines.append(line)
    sample_text = "\n".join(sample_lines)

    messages = get_guess_columns_prompt(cols, sample_text)
    response = call_llm(messages)

    if not response:
        return {}, None

    try:
        parsed = _parse_llm_json(response)
        if not parsed:
            return {}, None
        mapping = parsed.get("mapping", {})
        explanation = parsed.get("explanation", "")

        valid = {"content", "rating", "user", "title", "date"}
        rename_map = {}
        for col, target in mapping.items():
            if col in df.columns and target in valid:
                rename_map[col] = target

        return rename_map, explanation if rename_map else None

    except (json.JSONDecodeError, TypeError):
        return {}, None


def summarize_reviews_for_llm(df: pd.DataFrame, max_chars: int = 8000) -> str:
    """
    将评论 DataFrame 转换为 LLM 友好的 JSON 字符串。
    控制总字符数避免超出上下文限制。
    """
    records = df.to_dict(orient="records")
    # 控制每条评论的字符数
    trimmed = []
    for r in records:
        entry = {
            "review_id": r.get("review_id"),
            "user": str(r.get("user", ""))[:30],
            "rating": r.get("rating", 0),
            "title": str(r.get("title", ""))[:100],
            "content": str(r.get("content", ""))[:500],
            "date": str(r.get("date", ""))[:20],
        }
        trimmed.append(entry)

    result = json.dumps(trimmed, ensure_ascii=False, indent=1)
    # 如果超过最大字符数，分批截断
    if len(result) > max_chars:
        # 减少每条评论的字符数
        for r in trimmed:
            r["content"] = r["content"][:200]
            r["title"] = r["title"][:50]
        result = json.dumps(trimmed, ensure_ascii=False, indent=1)

    return result


# ============================================================
# 第三阶段：模型驱动的动态主题发现
# ============================================================

def classify_and_analyze(reviews_df: pd.DataFrame, goal: str = "", batch_size: int = 25,
                         status_callback=None) -> dict:
    """
    使用 LLM 进行动态主题发现和问题分析。

    处理策略：
    - 如果评论过多，分批处理然后合并结果
    - 合并时保留各批次的置信度和矛盾证据
    - 所有主题都关联到具体的源评论ID

    参数:
        reviews_df: 清洗后的评论 DataFrame（必须含 review_id）
        goal: 用户指定的分析目标
        batch_size: 每批处理的评论数量
        status_callback: 可选回调函数(phase, msg)，用于实时展示 AI 处理过程

    返回: {
        "themes": [...],
        "summary": "...",
        "data_quality_notes": "...",
        "batch_count": 处理的批次数,
        "total_reviews": 评论总数,
        "deterministic_stats": { 由规则生成的统计数据 },
        "is_model_driven": true
    }
    """
    from prompts import get_classify_prompt

    total = len(reviews_df)
    df = reviews_df.copy()
    total_batches = (total + batch_size - 1) // batch_size

    all_themes = []
    errors = []

    # 确定性统计（与模型分开）
    deterministic_stats = {
        "total_reviews": total,
        "rating_distribution": df["rating"].value_counts().sort_index().to_dict(),
        "average_rating": round(df["rating"].mean(), 2),
        "recent_review_count": total,
    }

    batch_count = 0
    for start in range(0, total, batch_size):
        batch = df.iloc[start:start + batch_size]
        batch_count += 1

        if status_callback:
            status_callback("thinking", f"分析第 {batch_count}/{total_batches} 批（{len(batch)} 条评论）")

        reviews_json = summarize_reviews_for_llm(batch)

        messages = get_classify_prompt(goal, reviews_json, len(batch))
        response = call_llm(messages)

        if response:
            parsed = _parse_llm_json(response)
            if parsed and "themes" in parsed:
                for theme in parsed["themes"]:
                    theme["batch"] = batch_count
                    theme["is_deterministic"] = theme.get("is_deterministic", False)
                all_themes.extend(parsed["themes"])
                logging.info(f"批次 {batch_count} 解析成功，发现 {len(parsed['themes'])} 个主题")

                if status_callback:
                    names = [t.get("theme", "?")[:40] for t in parsed["themes"]]
                    status_callback("result", f"第 {batch_count} 批 → 发现 {len(parsed['themes'])} 个主题: {'、'.join(names)}")
            else:
                err_msg = f"批次 {batch_count} 解析结果格式不正确"
                errors.append(err_msg)
                logging.warning(err_msg)
                if status_callback:
                    status_callback("result", f"第 {batch_count} 批 → 格式异常，已跳过")
        else:
            err_msg = f"批次 {batch_count} LLM 调用失败"
            errors.append(err_msg)
            logging.warning(err_msg)
            if status_callback:
                status_callback("result", f"第 {batch_count} 批 → LLM 调用失败，跳过")

    if status_callback:
        status_callback("thinking", "合并跨批次的相似主题...")
    merged_themes = merge_themes(all_themes)
    if status_callback:
        status_callback("result", f"合并完成：{len(all_themes)} 个细粒度主题 → {len(merged_themes)} 个最终主题")

    # 评估置信度
    for theme in merged_themes:
        review_ids = theme.get("support_review_ids", [])
        theme["support_count"] = len(review_ids)
        if not review_ids:
            theme["confidence"] = "low"
            theme["confidence_reason"] = "无法确定支持该主题的具体评论"
        elif len(review_ids) < 3:
            # 自动修正低样本量的置信度
            if theme.get("confidence") == "high":
                theme["confidence"] = "medium"
                theme["confidence_reason"] = f"仅 {len(review_ids)} 条评论支持，不足以达到高置信度"

    # 构建返回结果
    result = {
        "themes": merged_themes,
        "summary": f"基于 {total} 条评论分析完成，目标: '{goal}'，发现 {len(merged_themes)} 个主题。",
        "data_quality_notes": (
            f"评论数据来自 App Store RSS API，仅包含最近评论。"
            f"共 {total} 条有效评论。"
        ),
        "batch_count": batch_count,
        "total_reviews": total,
        "deterministic_stats": deterministic_stats,
        "is_model_driven": True,
        "errors": errors,
    }

    if errors:
        result["warnings"] = errors

    return result


def merge_themes(themes: list) -> list:
    """
    合并跨批次出现的相同主题。
    保留所有证据、置信度取最严格的。
    """
    if not themes:
        return []

    merged_map = {}
    for t in themes:
        name = t.get("theme", "").lower().strip()
        if not name:
            continue

        # 尝试模糊匹配相似主题名
        found = False
        for key in merged_map:
            # 简单匹配：共享关键词
            key_words = set(key.split())
            name_words = set(name.split())
            common = key_words & name_words
            if len(common) >= max(1, min(len(key_words), len(name_words)) // 2):
                found = True
                existing = merged_map[key]
                # 合并 review_ids
                existing_ids = set(existing.get("support_review_ids", []))
                new_ids = set(t.get("support_review_ids", []))
                existing["support_review_ids"] = list(existing_ids | new_ids)
                existing["support_count"] = len(existing["support_review_ids"])

                # 合并矛盾证据
                existing_contra = existing.get("contradictions", "")
                new_contra = t.get("contradictions", "")
                if new_contra and new_contra != "无显著矛盾":
                    if existing_contra and existing_contra != "无显著矛盾":
                        existing["contradictions"] = f"{existing_contra} | {new_contra}"
                    else:
                        existing["contradictions"] = new_contra

                # 合并 sample_excerpts
                existing_excerpts = existing.get("sample_excerpts", [])
                new_excerpts = t.get("sample_excerpts", [])
                all_excerpts = list(dict.fromkeys(existing_excerpts + new_excerpts))  # 去重保持顺序
                existing["sample_excerpts"] = all_excerpts[:5]  # 最多5条

                # 置信度取严格
                confidence_levels = {"high": 3, "medium": 2, "low": 1}
                existing_conf = confidence_levels.get(existing.get("confidence", "low"), 1)
                new_conf = confidence_levels.get(t.get("confidence", "low"), 1)
                if new_conf < existing_conf:
                    existing["confidence"] = t["confidence"]
                    existing["confidence_reason"] = t.get("confidence_reason", "")

                existing["batches"] = list(set(existing.get("batches", []) + [t.get("batch", 0)]))
                break

        if not found:
            t["batches"] = [t.get("batch", 0)]
            merged_map[name] = t

    result = list(merged_map.values())
    # 按支持评论数排序
    result.sort(key=lambda x: x.get("support_count", 0), reverse=True)
    return result


# ============================================================
# 第四阶段：证据充分性评估
# ============================================================

def evaluate_evidence(findings: dict, goal: str) -> dict:
    """
    评估证据是否充分，识别矛盾和数据缺口。

    使用 LLM 进行评估，返回结构化评估结果。
    如果 LLM 不可用，返回基于规则的默认评估。
    """
    from prompts import get_evaluate_prompt

    themes_json = json.dumps(findings.get("themes", []), ensure_ascii=False, indent=2)
    total = findings.get("total_reviews", 0)

    messages = get_evaluate_prompt(goal, themes_json, total)
    response = call_llm(messages)

    if response:
        parsed = _parse_llm_json(response)
        if parsed:
            parsed["is_model_driven"] = True
            return parsed

    # LLM不可用时的默认评估
    themes = findings.get("themes", [])
    low_conf = sum(1 for t in themes if t.get("confidence") == "low")
    total_themes = len(themes)

    if total < 5:
        return {
            "overall_sufficiency": "insufficient",
            "assessment": f"仅有 {total} 条评论，不足以进行可靠的产品分析。建议收集更多数据。",
            "gaps": [{"gap": "数据量不足", "severity": "high", "needs_more_data": True, "suggestion": "需要更多评论数据"}],
            "conflicting_feedback": [],
            "assumptions_made": [],
            "recommendation": "停止：数据量不足以支持产品决策",
            "is_model_driven": False,
        }
    elif low_conf > total_themes / 2:
        return {
            "overall_sufficiency": "partial",
            "assessment": f"{total_themes} 个主题中 {low_conf} 个置信度较低。部分结论需要更多数据验证。",
            "gaps": [],
            "conflicting_feedback": [],
            "assumptions_made": [],
            "recommendation": "谨慎使用现有结论，建议补充更多数据",
            "is_model_driven": False,
        }
    else:
        return {
            "overall_sufficiency": "sufficient",
            "assessment": f"基于 {total} 条评论的分析，识别出 {total_themes} 个主要主题，证据基本充分。",
            "gaps": [],
            "conflicting_feedback": [],
            "assumptions_made": [],
            "recommendation": "可以基于当前分析继续推进",
            "is_model_driven": False,
        }


# ============================================================
# 第五阶段：PRD 生成
# ============================================================

def generate_prd(findings: dict, goal: str) -> dict:
    """
    基于分析结果生成 PRD。

    使用 LLM 生成结构化的 PRD，包含版本规划、需求溯源和假设标记。
    如果 LLM 不可用，返回基于规则的默认 PRD。
    """
    from prompts import get_prd_prompt

    # 提取分析结果（排除 deterministic_stats 减少 token 消耗）
    prd_input = {
        "themes": findings.get("themes", []),
        "summary": findings.get("summary", ""),
        "data_quality_notes": findings.get("data_quality_notes", ""),
        "total_reviews": findings.get("total_reviews", 0),
    }
    findings_json = json.dumps(prd_input, ensure_ascii=False, indent=2)

    messages = get_prd_prompt(findings_json, goal)
    response = call_llm(messages)

    if response:
        parsed = _parse_llm_json(response)
        if parsed and "versions" in parsed:
            parsed["is_model_driven"] = True
            return parsed

    # 默认 PRD（LLM 不可用时）
    return generate_default_prd(findings, goal)


def generate_default_prd(findings: dict, goal: str) -> dict:
    """LLM 不可用时的降级 PRD 生成"""
    themes = findings.get("themes", [])
    total = findings.get("total_reviews", 0)

    requirements = []
    for i, theme in enumerate(themes):
        requirements.append({
            "id": f"REQ-{i+1:03d}",
            "description": f"优化: {theme.get('theme', '未命名主题')}",
            "rationale": f"基于用户反馈: {theme.get('summary', theme.get('theme', ''))}",
            "priority": "P1" if theme.get("confidence") == "high" else "P2",
            "source_review_ids": theme.get("support_review_ids", []),
            "assumption": theme.get("confidence") == "low",
            "assumption_reason": "证据置信度较低" if theme.get("confidence") == "low" else "",
            "acceptance_criteria": [f"解决'{theme.get('theme', '')}'相关用户反馈"],
        })

    return {
        "prd_title": f"产品优化计划 - {goal if goal else '全面优化'}",
        "analysis_goal": goal,
        "data_basis": {
            "total_reviews_analyzed": total,
            "data_collection_date": "通过 Apple RSS API 采集",
            "limitations": ["RSS API 仅返回最近评论", "数据量有限"],
        },
        "versions": [
            {
                "version": "V1",
                "description": "核心问题修复",
                "requirements": [r for r in requirements if r["priority"] == "P1"],
            },
            {
                "version": "V2",
                "description": "体验优化与功能增强",
                "requirements": [r for r in requirements if r["priority"] != "P1"],
            },
        ],
        "out_of_scope": ["其他非用户反馈相关问题"],
        "risks": [{"risk": "数据量有限", "mitigation": "持续收集更多评论"}],
        "is_model_driven": False,
    }


# ============================================================
# 第六阶段：测试用例生成
# ============================================================

def generate_test_cases(prd: dict, findings: dict) -> dict:
    """
    基于 PRD 和用户反馈生成测试用例。

    使用 LLM 生成，确保每个测试用例关联到需求ID和源评论ID。
    如果 LLM 不可用，返回基于规则的默认测试用例。
    """
    from prompts import get_testcase_prompt

    prd_json = json.dumps(prd, ensure_ascii=False, indent=2)
    # 精简 findings（只含 themes）
    findings_short = {"themes": findings.get("themes", [])}
    findings_json = json.dumps(findings_short, ensure_ascii=False, indent=2)

    messages = get_testcase_prompt(prd_json, findings_json)
    response = call_llm(messages)

    if response:
        parsed = _parse_llm_json(response)
        if parsed and "test_cases" in parsed:
            parsed["is_model_driven"] = True
            return parsed

    # 默认测试用例（LLM 不可用时）
    return generate_default_test_cases(prd, findings)


def generate_default_test_cases(prd: dict, findings: dict) -> dict:
    """LLM 不可用时的降级测试用例生成"""
    test_cases = []
    for version in prd.get("versions", []):
        for req in version.get("requirements", []):
            req_id = req.get("id", "REQ-000")
            source_ids = req.get("source_review_ids", [])
            test_cases.append({
                "id": f"TC-{req_id.split('-')[1]}",
                "requirement_id": req_id,
                "scenario": f"验证: {req.get('description', '')[:50]}",
                "precondition": "应用已安装并登录",
                "steps": ["1. 打开应用", f"2. 检查 {req.get('description', '')} 相关功能", "3. 验证功能表现"],
                "expected": req.get("acceptance_criteria", ["功能正常"])[0],
                "review_ids": source_ids,
                "type": "functional",
            })

    return {
        "test_cases": test_cases,
        "coverage_analysis": f"生成了 {len(test_cases)} 个测试用例，覆盖所有需求",
        "is_model_driven": False,
    }


# ============================================================
# 第七阶段：溯源链验证
# ============================================================

def validate_traceability(findings: dict, prd: dict, test_cases: dict) -> dict:
    """
    验证从用户评论 -> 分析发现 -> PRD 需求 -> 测试用例的溯源链完整性。

    使用 LLM 进行验证，如果不可用则使用基于规则的验证。
    """
    from prompts import get_validate_prompt

    # 精简数据用于验证
    findings_short = {"themes": findings.get("themes", [])}
    prd_short = {"versions": prd.get("versions", [])}
    tc_short = {"test_cases": test_cases.get("test_cases", [])}

    messages = get_validate_prompt(
        json.dumps(findings_short, ensure_ascii=False, indent=2),
        json.dumps(prd_short, ensure_ascii=False, indent=2),
        json.dumps(tc_short, ensure_ascii=False, indent=2),
    )
    response = call_llm(messages)

    if response:
        parsed = _parse_llm_json(response)
        if parsed:
            parsed["is_model_driven"] = True
            return parsed

    # 基于规则的验证
    return rule_based_validation(findings, prd, test_cases)


def rule_based_validation(findings: dict, prd: dict, test_cases: dict) -> dict:
    """基于确定性规则的溯源验证"""
    validation_results = []
    unsubstantiated = []

    # 收集所有发现的 review_ids
    finding_ids = set()
    for theme in findings.get("themes", []):
        finding_ids.update(theme.get("support_review_ids", []))

    # 验证每个需求
    for version in prd.get("versions", []):
        for req in version.get("requirements", []):
            req_id = req.get("id", "")
            source_ids = set(req.get("source_review_ids", []))
            has_support = len(source_ids) > 0 and (finding_ids & source_ids)

            issues = []
            if req.get("assumption"):
                issues.append(f"标记为假设: {req.get('assumption_reason', '无原因')}")
            if not source_ids:
                issues.append("未关联任何源评论ID")
            elif not has_support:
                issues.append("关联的评论ID在分析结果中不存在")

            validation_results.append({
                "item": req_id,
                "type": "requirement",
                "has_review_support": has_support,
                "review_ids_found": list(source_ids & finding_ids) if has_support else [],
                "issues": issues,
                "status": "fail" if (req.get("assumption") and not has_support) else ("warning" if issues else "pass"),
            })

            if not has_support:
                unsubstantiated.append({
                    "req_id": req_id,
                    "reason": issues[0] if issues else "无用户评论支持",
                    "action": "mark_assumption",
                })

    # 验证每个测试用例
    tc_map = {tc["requirement_id"]: tc for tc in test_cases.get("test_cases", [])}
    for version in prd.get("versions", []):
        for req in version.get("requirements", []):
            req_id = req.get("id", "")
            if req_id not in tc_map:
                validation_results.append({
                    "item": req_id,
                    "type": "test_coverage",
                    "has_review_support": False,
                    "review_ids_found": [],
                    "issues": [f"需求 {req_id} 缺少对应的测试用例"],
                    "status": "fail",
                })

    return {
        "validation_results": validation_results,
        "unsubstantiated_requirements": unsubstantiated,
        "overall_assessment": (
            "验证完成"
            if all(v["status"] == "pass" for v in validation_results)
            else f"发现 {sum(1 for v in validation_results if v['status'] == 'fail')} 个问题"
        ),
        "recommendations": [
            "为无依据的需求补充用户反馈数据或明确标记为假设",
            "确保每个需求都有对应的测试用例覆盖",
        ],
        "is_model_driven": False,
    }
