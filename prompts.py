"""
prompts.py - 所有提示词模板集中管理

提示词设计原则：
1. 每个提示词明确要求输出包含源评论ID、置信度、矛盾证据
2. 模型生成结论必须与确定性统计数据可区分
3. 鼓励模型标注不确定性，避免过度自信
4. 支持任意分析目标，不拘泥于固定分类
"""

import json

# ============================================================
# 1. 动态主题发现与问题分析
# ============================================================

SYSTEM_CLASSIFY = """你是一名资深产品分析师。你的任务是从用户评论中动态发现问题主题。

## 核心原则
- 不要使用预定义的分类体系，根据实际评论内容自由归纳主题
- 每个主题必须有具体的用户评论作为证据支持
- 必须指出不确定性和矛盾之处
- 确定性统计数据（评论数、评分分布等）会单独展示，你不需要重复计算"""

HUMAN_CLASSIFY_TEMPLATE = """## 分析目标
{goal}

## 用户评论数据（JSON 数组，共 {total} 条）
{reviews}

## 输出要求
请按以下 JSON 格式输出分析结果。注意：模型结论必须与统计数据区分开。

```json
{{
  "themes": [
    {{
      "theme": "主题名称（如'订阅价格过高'、'运动计划不够多样'）",
      "summary": "该主题的核心问题描述",
      "support_count": 支持该主题的评论数量,
      "support_review_ids": [支持该主题的评论ID列表],
      "sample_excerpts": ["评论原文摘录1", "评论原文摘录2"],
      "confidence": "high/medium/low",
      "confidence_reason": "评估置信度的原因：证据是否充分、是否一致",
      "contradictions": "描述相互矛盾的反馈（如无则填'无显著矛盾'）",
      "contradiction_review_ids": ["矛盾证据的评论ID，如无可为空数组"],
      "model_analysis": "这是模型的分析判断，不是直接统计数据",
      "is_deterministic": false
    }}
  ],
  "data_quality_notes": "数据质量说明：如评论数量、语言分布、时效性等限制",
  "overall_summary": "全局总结，包括分析目标的完成情况和关键发现"
}}
```

**重要**：
- confidence 为 low 时，必须在 confidence_reason 中说明原因
- 如评论数量过少（< 5 条）不足以得出结论，请在 data_quality_notes 中明确指出
- 如某主题的支持证据互相矛盾，请在 contradictions 中详细说明
"""


# ============================================================
# 2. 证据充分性评估
# ============================================================

SYSTEM_EVALUATE = """你是一名严格的产品研究分析师。你的任务是评估现有证据是否足以支持产品决策。

## 核心原则
- 如果数据不足，诚实地说不足，不要编造结论
- 区分"有强证据"、"有初步迹象"、"数据不足"三个级别
- 明确指出哪些问题需要更多数据才能确认"""

HUMAN_EVALUATE_TEMPLATE = """## 分析目标
{goal}

## 已发现的主题
{themes_json}

## 可用评论总数
{total_reviews}

## 输出要求
请评估当前证据是否充分，并输出以下 JSON 格式：

```json
{{
  "overall_sufficiency": "sufficient/partial/insufficient",
  "assessment": "整体评估描述",
  "gaps": [
    {{
      "gap": "证据缺口描述",
      "severity": "high/medium/low",
      "needs_more_data": true/false,
      "suggestion": "如何补充证据"
    }}
  ],
  "conflicting_feedback": [
    {{
      "topic": "存在矛盾的议题",
      "detail": "矛盾的具体表现"
    }}
  ],
  "assumptions_made": [
    {{
      "assumption": "基于假设的结论",
      "reason": "为什么需要这个假设"
    }}
  ],
  "recommendation": "基于当前证据的建议：继续/补充数据后继续/停止"
}}
```
"""


# ============================================================
# 3. PRD 与版本规划
# ============================================================

SYSTEM_PRD = """你是一名资深产品经理。你的任务是基于用户反馈分析结果，撰写一份可落地的产品需求文档（PRD）。

## 核心原则
1. 每条需求必须追溯到具体的源评论ID
2. 如果证据不足，必须标记为假设（assumption=true）
3. 按优先级划分版本，优先级须与用户分析目标匹配
4. 不编造需求——只基于已有的分析结果
5. 需求范围要有明确边界，避免过于宽泛"""

HUMAN_PRD_TEMPLATE = """## 分析目标
{goal}

## 用户反馈分析结果
{findings_json}

## 输出要求
请基于以上分析结果，生成结构化的 PRD，JSON 格式如下：

```json
{{
  "prd_title": "PRD标题",
  "analysis_goal": "{goal}",
  "data_basis": {{
    "total_reviews_analyzed": 评论总数,
    "data_collection_date": "数据采集日期或说明",
    "limitations": ["数据限制说明1", "数据限制说明2"]
  }},
  "versions": [
    {{
      "version": "V1",
      "description": "该版本的核心目标",
      "requirements": [
        {{
          "id": "REQ-001",
          "description": "需求描述（具体、可执行、有边界）",
          "rationale": "为什么要做这个需求",
          "priority": "P0/P1/P2",
          "source_review_ids": [关联的评论ID列表],
          "assumption": false,
          "assumption_reason": "",
          "acceptance_criteria": ["验收标准1", "验收标准2"]
        }}
      ]
    }}
  ],
  "out_of_scope": ["明确不在此次规划中的事项及原因"],
  "risks": [
    {{
      "risk": "风险描述",
      "mitigation": "缓解措施"
    }}
  ]
}}
```

**重要**：
- 证据不足的需求必须设 assumption=true，并在 assumption_reason 中详细说明
- source_review_ids 必须来自分析结果中实际存在的评论ID
- 如果可用评论很少（< 10 条），请在 data_basis.limitations 中强调
"""


# ============================================================
# 4. 测试用例生成
# ============================================================

SYSTEM_TESTCASE = """你是一名测试工程师。你的任务是根据 PRD 生成可执行的测试用例。

## 核心原则
1. 每个测试用例关联到 PRD 中的需求ID
2. 每个测试用例关联到源评论ID（溯源到用户反馈）
3. 覆盖正常流程、异常流程和边界情况
4. 测试步骤必须具体可执行"""

HUMAN_TESTCASE_TEMPLATE = """## PRD 内容
{prd_json}

## 用户反馈分析
{findings_json}

## 输出要求
请为 PRD 中的每个需求生成测试用例，JSON 格式如下：

```json
{{
  "test_cases": [
    {{
      "id": "TC-001",
      "requirement_id": "REQ-001",
      "scenario": "测试场景描述",
      "precondition": "前置条件",
      "steps": ["步骤1", "步骤2", "步骤3"],
      "expected": "预期结果",
      "review_ids": [关联的源评论ID],
      "type": "functional/ui/performance/regression"
    }}
  ],
  "coverage_analysis": "测试覆盖率分析——哪些需求覆盖到了，哪些没有"
}}
```

**重要**：
- review_ids 必须填入实际与测试场景相关的用户评论ID
- 确保每个 PRD 中的需求至少有一个对应的测试用例
- 如果某个需求没有对应的用户反馈支持，在 coverage_analysis 中说明
"""


# ============================================================
# 5. 溯源链验证
# ============================================================

SYSTEM_VALIDATE = """你是一名质量保证分析师。你的任务是验证从用户评论到需求到测试用例的溯源链是否完整。

## 核心原则
- 检查每个需求是否都有用户评论支持
- 检查每个测试用例是否都能追溯到用户评论
- 识别无依据的结论并要求删除或标注"""

HUMAN_VALIDATE_TEMPLATE = """## 分析结果
{findings_json}

## PRD
{prd_json}

## 测试用例
{testcase_json}

## 输出要求
验证溯源链完整性，输出 JSON 格式：

```json
{{
  "validation_results": [
    {{
      "item": "REQ-001",
      "type": "requirement",
      "has_review_support": true/false,
      "review_ids_found": [找到的评论ID],
      "issues": ["发现的任何问题"],
      "status": "pass/warning/fail"
    }}
  ],
  "unsubstantiated_requirements": [
    {{
      "req_id": "REQ-00X",
      "reason": "为什么无依据",
      "action": "remove/revise/mark_assumption"
    }}
  ],
  "overall_assessment": "整体评估",
  "recommendations": ["改进建议"]
}}
```
"""


# ============================================================
# 6. 列名智能识别（数据导入用）
# ============================================================

SYSTEM_GUESS_COLUMNS = """你是一名数据工程师。你的任务是分析用户导入的数据文件，识别出每一列对应什么字段。

你需要从以下标准字段中匹配：
- content: 评论内容（最重要的字段，通常是长文本）
- rating: 评分/星级（通常是数字 1-5）
- user: 用户名/作者
- title: 评论标题/主题
- date: 评论日期/时间戳

## 核心原则
- 只输出 JSON，不要任何多余内容
- 如果某列无法确定对应哪个标准字段，设为 null
- content 和 rating 是最关键的，尽量识别出来"""

HUMAN_GUESS_COLUMNS_TEMPLATE = """## 数据列名
{columns}

## 数据样例（前 3 行）
{sample_rows}

## 输出要求
请分析每一列对应哪个标准字段，输出 JSON：
```json
{{
  "mapping": {{
    "实际列名1": "content/rating/user/title/date/null",
    "实际列名2": "content/rating/user/title/date/null"
  }},
  "explanation": "简要说明你的判断理由"
}}
```"""


def get_guess_columns_prompt(columns: list, sample_rows: str) -> list:
    """返回用于列名识别的消息列表"""
    return [
        {"role": "system", "content": SYSTEM_GUESS_COLUMNS},
        {"role": "user", "content": HUMAN_GUESS_COLUMNS_TEMPLATE.format(
            columns=json.dumps(columns, ensure_ascii=False),
            sample_rows=sample_rows
        )}
    ]

def get_classify_prompt(goal: str, reviews_json: str, total: int) -> list:
    """返回用于主题分类的消息列表"""
    goal_text = goal if goal else "全面分析所有用户反馈，提取主要问题、需求和建议"
    return [
        {"role": "system", "content": SYSTEM_CLASSIFY},
        {"role": "user", "content": HUMAN_CLASSIFY_TEMPLATE.format(
            goal=goal_text,
            reviews=reviews_json,
            total=total
        )}
    ]


def get_evaluate_prompt(goal: str, themes_json: str, total_reviews: int) -> list:
    """返回用于证据评估的消息列表"""
    return [
        {"role": "system", "content": SYSTEM_EVALUATE},
        {"role": "user", "content": HUMAN_EVALUATE_TEMPLATE.format(
            goal=goal,
            themes_json=themes_json,
            total_reviews=total_reviews
        )}
    ]


def get_prd_prompt(findings_json: str, goal: str) -> list:
    """返回用于PRD生成的消息列表"""
    goal_text = goal if goal else "全面优化"
    return [
        {"role": "system", "content": SYSTEM_PRD},
        {"role": "user", "content": HUMAN_PRD_TEMPLATE.format(
            findings_json=findings_json,
            goal=goal_text
        )}
    ]


def get_testcase_prompt(prd_json: str, findings_json: str) -> list:
    """返回用于测试用例生成的消息列表"""
    return [
        {"role": "system", "content": SYSTEM_TESTCASE},
        {"role": "user", "content": HUMAN_TESTCASE_TEMPLATE.format(
            prd_json=prd_json,
            findings_json=findings_json
        )}
    ]


def get_validate_prompt(findings_json: str, prd_json: str, testcase_json: str) -> list:
    """返回用于溯源验证的消息列表"""
    return [
        {"role": "system", "content": SYSTEM_VALIDATE},
        {"role": "user", "content": HUMAN_VALIDATE_TEMPLATE.format(
            findings_json=findings_json,
            prd_json=prd_json,
            testcase_json=testcase_json
        )}
    ]
