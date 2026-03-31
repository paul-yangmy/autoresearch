# 架构文档

## 1. 项目定位

这个项目把 autoresearch 的核心闭环迁移到了 skill 提示词调优场景：

```text
复制原始 skill -> 修改工作副本 -> 固定测试集评估 -> 保留/回滚 -> 继续迭代
```

目标不是训练模型参数，而是持续优化一个完整 skill 目录中的提示词资产，包括：

- `SKILL.md`
- `resources/**`
- `templates/**`
- 其他会影响行为的文本配置文件

## 2. 关键目录

```text
autoresearch_skill/
├── skills/
│   └── <skill_name>/              # 原始 skill，只作为输入基线
├── skill-optimize/
│   └── <skill_name>/              # 优化工作副本，评估默认读取这里
├── .cache/
│   └── skill-optimize/
│       └── <skill_name>_<hash>/   # 固定测试集和最近一次评估结果
├── skill_evaluate.py              # 固定评估器
├── program_skill.md               # 给自动优化 agent 的操作提示词
└── README.md
```

这三个目录的职责是分离的：

- `skills/`：保存原始版本，便于对照和重新初始化
- `skill-optimize/`：保存可编辑的优化版本
- `.cache/skill-optimize/`：保存固定测试集和评估结果，不参与版本管理

## 3. 主流程

### 3.1 初始化

输入一个 skill 名称，例如 `my-skill`：

```bash
uv run skill_evaluate.py my-skill --setup
```

执行过程：

1. 解析 `skills/my-skill/`
2. 如果 `skill-optimize/my-skill/` 不存在，自动复制一份完整工作副本
3. 递归读取工作副本中的文本文件
4. 拼装 system prompt
5. 通过 OpenAI 兼容 API 生成固定测试集
6. 写入 `.cache/skill-optimize/my-skill_<hash>/test_cases.json`

### 3.2 评估

```bash
uv run skill_evaluate.py my-skill
```

执行过程：

1. 读取 `skill-optimize/my-skill/` 的完整 skill 内容
2. 读取固定测试集
3. 对每条测试用例调用执行模型生成回答
4. 对回答调用评审模型打分
5. 计算平均分 `skill_score`
6. 将逐条结果写入 `last_eval.json`

## 4. 模块拆分

### 4.1 `resolve_skill_target`

负责统一处理路径约定：

- 输入支持 `my-skill`、`skills/my-skill`、`skill-optimize/my-skill`
- 固定映射到：
  - 源目录：`skills/<skill_name>`
  - 工作目录：`skill-optimize/<skill_name>`
  - 缓存目录：`.cache/skill-optimize/<skill_name>_<hash>`

### 4.2 `load_skill_files`

负责递归加载完整 skill 树中的文本文件：

- 包含 `SKILL.md`
- 包含 `resources/**`
- 包含 `templates/**`
- 跳过 `.git`、`.cache`、`node_modules` 等非技能内容
- 跳过大文件和非文本文件

这样评估上下文不再局限于根目录下几个 Markdown，而是覆盖完整 skill 资产。

### 4.3 `generate_test_cases`

职责：

- 读取 skill 描述和完整 prompt 摘要
- 调用评审模型一次性生成固定测试集
- 将测试集固化到缓存目录

固定测试集是公平比较的基础。只要不重新 `--force`，整个优化过程都使用同一套测试用例。

### 4.4 `evaluate_skill`

职责：

- 使用执行模型对 12 个用例逐个作答
- 使用评审模型进行逐条打分
- 计算均值作为 `skill_score`
- 输出终端摘要并把结构化结果落盘

结构化缓存输出包括：

- `test_cases.json`
- `last_eval.json`
- `metadata.json`

## 5. OpenAI 兼容 API 设计

项目已从 Anthropic SDK 切换为 OpenAI 兼容接口。

使用方式：

- `OPENAI_API_KEY`：必填
- `OPENAI_BASE_URL`：可选，兼容任意 OpenAI 风格网关
- `OPENAI_JUDGE_MODEL`：评审模型，默认 `gpt-4.1`
- `OPENAI_EVAL_MODEL`：执行模型，默认 `gpt-4.1-mini`

调用方式采用 `chat.completions.create(...)`，原因是：

- 兼容性最好，适合大多数 OpenAI 格式网关
- 便于传入 system prompt + user prompt
- 在第三方代理或私有部署场景下更稳定

## 6. 缓存策略

缓存目录按 skill 名称和源路径 hash 隔离：

```text
.cache/skill-optimize/<skill_name>_<hash>/
```

设计目的：

- 不同 skill 之间互不污染
- 同名 skill 在不同路径下也能区分
- 固定测试集可以复用
- 最近一次评估结果可追溯

当前缓存内容：

- `metadata.json`：路径、模型名、生成时间
- `test_cases.json`：固定测试集
- `last_eval.json`：最近一次评估明细

## 7. 为什么保留 `skills/` 与 `skill-optimize/` 双目录

单目录直接改原始 skill 有两个问题：

1. 很难明确区分“原始输入”和“当前优化版本”
2. 当实验失败时，不方便快速恢复到可用基线

双目录的好处是：

- 原始 skill 永远保留
- 自动化程序有明确的可写工作区
- 文档、脚本、agent 提示词可以围绕统一约定工作

## 8. 当前边界

当前版本的评估器仍然有这些边界：

- 只评估文本响应，不执行外部工具调用
- 默认读取常见文本扩展名，不解析二进制资源
- `last_eval.json` 只保留最近一次运行结果，不做历史聚合
- `uv.lock` 需要在有网络环境下重新生成，才能与新的 `pyproject.toml` 完全同步

## 9. 建议后续演进

- 增加 `history/` 缓存目录，保留每次评估快照
- 增加对 `skill-optimize/<skill_name>` 的初始化/重置命令
- 增加批量评估模式，支持一次评估多个 skill
- 增加 diff 摘要，自动比较源目录与优化目录的改动点
