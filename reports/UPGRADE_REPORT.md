# 升级报告

## 本轮新增

- `fidelity-rewrite`：从 Word 提取 E01–E08/黄色高亮段，校验目标覆盖、受保护 span 和保真核对表。
- `defensive-expression-rewrite`：语境保护下的防御性表达预防/去除，避免误删定义、方法步骤、条件、否定范围和证据边界。
- `editing-scope-classifier`：编辑/保留二元判别，带严重误伤保护。

## Pilot 状态

- 题目：`ai-e194e609`
- Attempt：`139145`
- 当前状态：`pending_review`
- Harbor：`needs_review`
- 尚无最终分数。

## 顶级写作质量闸

- 新增 `writing_quality.py`：检测论断强度增加、研究状态升级、计划/示例状态丢失、证据边界丢失、受保护功能删除、引用/数字/公式变化。
- 新增 `writing_bench.py` 与 `bench/writing_cases.json`：本地 A/B 校准代理。
- 校准结果：防御表达受保护保留率 0%→100%；语境判别准确率 25%→75%；术语库精确率/召回率 0%→100%。

## 验收

- 单元与故障注入：**48 passed**。
- Bundle 冒烟：**19/19，QA 6/6**。
- 双跑回归：**19/19 repeat=True，QA=True**。
- 新增三个写作 Skill 均已接入构建、冒烟和回归。

## 下一步

- 等 pilot 进入人工评审/出分。
- 若反馈方向正确，再将防御表达、语境判别、术语库三题按同样硬门禁提交。
- 正式提交前仍需公开 GitHub 仓库并验证匿名访问，以拿满 GitHub 5 分。
