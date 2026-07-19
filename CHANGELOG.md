# Changelog

## v1.0.0 (2026-07-19)

### 初始版本特性
- 完整的 App Store 评论分析工作流：采集 → 清洗 → AI分析 → 证据评估 → PRD生成 → 测试用例 → 溯源验证
- 基于 Apple RSS API 的评论数据采集（支持美国/中国区商店）
- 确定性规则驱动的数据清洗（去重、去空、评分过滤、列名自动映射）
- LLM 驱动的动态主题发现（非固定关键词匹配，支持任意分析目标）
- 证据充分性评估与矛盾反馈识别
- 结构化的 PRD 生成，每条需求可溯源到源评论
- 测试用例生成，关联需求 ID 和评论 ID
- 全链路溯源验证（评论→发现→需求→测试）
- 7 阶段可视化 Streamlit UI
- 支持 CSV/JSON 本地数据导入
- 离线演示数据（500 条缓存评论）
- LLM 不可用时自动降级为规则方案

### 技术栈
- 前端/后端：Streamlit + Python + Pandas
- AI 模型：DashScope (通义千问 qwen-turbo, temperature=0.3)
- 数据采集：Apple RSS API（官方免费接口）

## 迭代记录

### Iteration 1: 初始框架搭建
- 基于 LangChain + Tongyi LLM 的评论分析原型
- 单页面 Streamlit UI，基本的采集→分析→PRD 流程
- 依赖 app-store-scraper 和 RSS API 双通道采集

### Iteration 2: 架构重构
- 移除 app-store-scraper 依赖，纯 RSS API 采集
- 新增本地数据缓存机制（data_cache/）
- 新增证据评估与溯源验证环节
- 提示词重构（System/User 分离，结构化输出要求）

### Iteration 3: UI 与健壮性提升
- 7 Tab 全流程可视化
- 实时进度展示（st.status）
- CSV/JSON 导入支持列名自动映射
- 文件导入改为弹窗选择（st.dialog）
- 智能主题合并（去重+置信度取严格）
- LLM 降级策略（API不可用时自动规则回退）
- CHANGELOG 与版本管理

### Iteration 4: 面试场景适配
- 多 App 数据采集验证（Workout for Women, 自定义食谱 App）
- 不同分析目标动态适配验证（订阅、Bug、功能请求）
- 边缘场景测试（空数据、缺字段、不同列名）
- 增加示例导入格式文件
- README 优化为纯专业文档
- 面试问答与 Git 教程文档
