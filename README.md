# autoresearch-skill

基于 autoresearch 思路构建的 skill 提示词调优程序。它把“修改提示词 -> 固定测试集评估 -> 保留或回滚”的循环迁移到 skill 场景，用于持续优化一个完整 skill 目录，而不是只改单个 Markdown 文件。

## 核心能力

- 使用 OpenAI 兼容格式 API 评估 skill，不再依赖 Anthropic Claude SDK
- 原始 skill 放在 `skills/<skill_name>/`
- 优化工作副本放在 `skill-optimize/<skill_name>/`
- 评估缓存放在 `.cache/skill-optimize/<skill_name>_<hash>/`
- 评估时递归读取完整 skill 内容，包括 `SKILL.md`、`resources/`、`templates/` 等文本文件

## 目录约定

```text
autoresearch_skill/
├── skills/
│   └── <skill_name>/
│       ├── SKILL.md
│       ├── resources/
│       └── templates/
├── skill-optimize/
│   └── <skill_name>/          # 自动从 skills/<skill_name>/ 初始化
├── .cache/
│   └── skill-optimize/
│       └── <skill_name>_<hash>/
│           ├── metadata.json
│           ├── test_cases.json
│           └── last_eval.json
├── skill_evaluate.py
├── program_skill.md
└── ARCHITECTURE.md
```

## 安装

```bash
uv sync
```

环境变量：

```bash
export OPENAI_API_KEY="your-api-key"
export OPENAI_BASE_URL="https://your-openai-compatible-endpoint/v1"   # 可选
export OPENAI_JUDGE_MODEL="gpt-4.1"                                   # 可选
export OPENAI_EVAL_MODEL="gpt-4.1-mini"                               # 可选
```

如果你接的是兼容 OpenAI 的网关，通常只需要设置 `OPENAI_API_KEY` 与 `OPENAI_BASE_URL`。

## 快速开始

1. 把待优化 skill 放到 `skills/<skill_name>/`
2. 生成固定测试集
3. 评估当前工作副本

```bash
uv run skill_evaluate.py my-skill --setup
uv run skill_evaluate.py my-skill
```

第一次执行时，如果 `skill-optimize/my-skill/` 不存在，程序会自动从 `skills/my-skill/` 复制一份完整工作副本。后续你应修改 `skill-optimize/my-skill/` 中的内容，并反复运行评估。

## 评估输出

终端会输出汇总指标：

```text
---
skill_score:      7.416667
num_test_cases:   12
eval_seconds:     47.3
errors:           0
skill_files:      SKILL.md, resources/prompt.md, templates/reply.j2
```

同时缓存目录会记录：

- `test_cases.json`：固定测试集
- `last_eval.json`：最近一次评估的逐条结果
- `metadata.json`：本次 skill 与模型配置元数据

## 评估逻辑

- `--setup` 阶段：根据 skill 描述和完整提示词上下文生成 12 条固定测试用例
- 评估阶段：用 `OPENAI_EVAL_MODEL` 执行 skill 响应
- 评分阶段：用 `OPENAI_JUDGE_MODEL` 对每个用例打分
- 最终指标：`skill_score = 12 个分数的平均值`

## 推荐工作流

```bash
uv run skill_evaluate.py my-skill --setup
uv run skill_evaluate.py my-skill > run.log 2>&1
```

然后围绕 `skill-optimize/my-skill/` 做小步修改：

- 调整触发条件
- 精简冗余说明
- 增加正反例
- 优化输出格式要求
- 拆分 `resources/` / `templates/` 中的提示词资产

## 相关文档

- [架构文档](ARCHITECTURE.md)
- [自动优化运行提示词](program_skill.md)
