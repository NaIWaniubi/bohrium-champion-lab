# Bohrium Champion Lab

本地研发与验收工作区：针对玻尔 AI 产品挑战赛 12 月赛（11 赛道、57 题）构建可复用 Skill 引擎池。

**提交状态**：仅提交保真改写 pilot `ai-e194e609`（Attempt `139145`，当前 `pending_review`）；其余内容均只在本地研发与验收，未上传。`dist/` 中的 GitHub 链接在仓库推送后用于精确作品匹配。

## 已实现引擎

| Skill | 适配器 | 主要覆盖 |
|---|---|---|
| `research-file-search` | `search` | 文献检索、证据追踪、覆盖率分析、知识库问答 |
| `literature-screening` | `screening` | 文献筛选、智能排序、去重、解释性标签 |
| `research-file-organize` | `organize` | 资料管理、分类、命名、版本族、回滚 |
| `literature-review` | `litreview` | 深度研究、系统综述、趋势、选题 |
| `multi-document-compare` | `compare` | 多文档比较、证据整合 |
| `literature-knowledge-graph` | `graph` | 文献知识图谱 |
| `research-document-analysis` | `doc-analysis` | 文档解析、公式清单、图像清单 |
| `graphics-qa` | `graphics` | 图像/SVG/PDF 质量检查、系列一致性 |
| `ppt-template-adapter` | `ppt-template` | 模板主题/母版/版式保留、PPTX 适配 |
| `academic-review` | `review` | 引用核验、统计报告、方法审查 |
| `academic-writing-cleanup` | `writing` | 保真改写、防御性表达处理 |
| `fidelity-rewrite` | `fidelity` | Word 编号段提取、替换稿、保真核对表 |
| `defensive-expression-rewrite` | `defensive` | 防御性表达预防/去除、语境保护 |
| `editing-scope-classifier` | `scope` | 编辑/保留判别、严重误伤保护 |
| `research-data-analysis` | `analyze` | 描述统计、数据画像 |
| `research-data-visualization` | `chart` | SVG/PNG 科研图表 |
| `academic-ppt` | `ppt` | 可编辑 PPTX + PNG 预览 |
| `experiment-design` | `experiment` | 实验方案、可行性、参数与异常规划 |
| `bilingual-terminology-builder` | `terminology` | 中英术语库、待补证表 |
| `academic-translation-validator` | `translation` | 翻译保真、术语一致性 |
| `research-data-cleaning` | `clean` | 缺失值、重复、异常值标记、质量报告 |

## 共用内核

- `engine/evidence.py`：SHA-256、文件清单、原子写、JSONL 操作日志。
- `engine/budget.py`：64 请求 / 900 秒预算门。
- `engine/contracts.py`：统一 `result.json` 契约。
- `engine/extract.py`：PDF / DOCX / XLSX / PPTX / 图片 / 文本提取。
- `engine/index.py`：CJK/latin tokenization、BM25、RRF。
- `engine/report.py`：自包含 HTML 证据报告。
- `engine/validate_bundle.py`：50 文件 / 500KB / 2MB / UTF-8 / frontmatter / GitHub URL 校验。
- `engine/qa_gate.py`：契约、证据、可靠性、baseline、创新、生态六道确定性门禁。
- `engine/writing_quality.py`：论断强度、研究状态、证据边界、引用归属、严重误伤检查。
- `engine/writing_bench.py`：写作类 Skill 的本地 A/B 校准代理，不冒充官方 R/V/S/T。
- `engine/ab_harness.py`：官方同构 A/B Harness，支持 mock 与真实 ZCode runner、3 案例 × 2 重复、native trace 元数据。
- `engine/dual_review.py`：双独立评审配置、分数/问题一致性、分歧复核。
- `engine/contract_gate.py`：保真改写、防御表达、语境判别、术语库的逐题输出契约门。
- `engine/final_response.py`：完整主结果 + 核对表 + 核验句的最终回复组装与校验。
- `engine/word_deep.py`：Word run 级高亮、修订、批注、编号、表格、文本框目标提取。
- `engine/terminology_maintenance.py`：术语库新增/修改/保留/删除/合并与来源状态审计。
- `engine/observability.py`：请求、token、成本、耗时、输入输出哈希与 JSONL 事件流。

## 一键验收

```bash
python tools/build_bundles.py
python tools/smoke_bundles.py
python tools/regression.py
python tools/clean_room_check.py
PYTHONPATH=. python -m pytest -q tests
```

当前结果：

- 单元与故障注入测试：**86 passed**。
- 21 个 bundle 冒烟：**全部通过，QA 6/6**。
- 21 个 bundle 双跑回归：**repeat=True，QA=True**。
- 干净环境检查：**21/21 通过**。
- 两个插件已打包为 `dist/plugins/*.zip`。
- 回归报告：`reports/regression_report.json`。

## 集群修复

无头 Swarm 的 worker 会继承同一个 SQLite 存储并出现 `database is locked`，且复杂任务可能超时。已改为本地直接子进程集群：

```bash
python cluster/run_agents.py --jobs cluster/focused-jobs.json --max-parallel 2 --timeout 600 --retries 0
```

每个 worker 使用独立 `ZCODE_DATA_BASE_DIR`、独立 `storage.dir` / `sessionDbPath`，关闭 MCP、插件、子代理和记忆加载。单 worker 与双 worker 冒烟均已通过。

## 边界

- 本地回归使用合成/代表性语料，不等于平台隐藏固定案例的正式得分。
- 官方详细分档未公开，`qa_gate.py` 只给确定性门禁，不冒充主办方评分。
- 图形、PPT、实验、插件等复杂领域仍需按具体题包继续补领域适配器。
- 提交前必须：发布公开仓库、验证匿名访问、把 `GITHUB_URL.txt` 指向精确作品路径、重新构建并跑完整验收。
