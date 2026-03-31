# autoresearch - Skill Optimizer

这是一个基于 autoresearch 思路的 skill 自主优化任务。目标是在固定测试集上持续提升 `skill_score`，优化对象不是单个 Markdown，而是完整的 skill 工作副本目录。

## 目录约定

- 原始 skill 在 `skills/<skill_name>/`
- 优化工作副本在 `skill-optimize/<skill_name>/`
- 缓存在 `.cache/skill-optimize/<skill_name>_<hash>/`

如果 `skill-optimize/<skill_name>/` 不存在，先通过评估脚本自动初始化一份工作副本。

## 使用的评估命令

```bash
uv run skill_evaluate.py <skill_name> --setup
uv run skill_evaluate.py <skill_name>
```

环境变量使用 OpenAI 兼容格式：

```bash
OPENAI_API_KEY=...
OPENAI_BASE_URL=...           # 可选
OPENAI_JUDGE_MODEL=...        # 可选
OPENAI_EVAL_MODEL=...         # 可选
```

## 启动前必须完成

1. 让用户确认要优化的 skill 名称，例如 `my-skill`
2. 确认 `skills/<skill_name>/` 存在，且包含完整 skill 内容
3. 阅读 `skill_evaluate.py`
4. 执行 `uv run skill_evaluate.py <skill_name> --setup`
5. 确认 `skill-optimize/<skill_name>/` 已存在，并把它作为后续唯一编辑目标
6. 建立 `results.tsv`（不纳入 git）

`results.tsv` 表头：

```text
commit	skill_score	num_tests	errors	status	description
```

## 你可以做什么

- 修改 `skill-optimize/<skill_name>/` 下的任何 skill 文本文件
- 优化 `SKILL.md`
- 优化 `resources/` 中的提示片段
- 优化 `templates/` 中的模板
- 精简冗余内容，增强触发条件、边界条件、输出格式、示例和反例

## 你不能做什么

- 不能修改 `skill_evaluate.py` 来影响分数
- 不能重新生成测试集，除非用户明确要求
- 不能把优化结果写回 `skills/<skill_name>/`
- 不能绕过固定评估流程

## 评估标准

固定测试集共 12 条，最终指标：

```text
skill_score = 12 个用例分数的平均值
```

评分方向：

- 更高更好
- 相同效果下更简洁更好
- 如果改动增加复杂度但收益不明显，应放弃

## 每轮实验流程

1. 阅读当前 `skill-optimize/<skill_name>/` 的文件
2. 提出一个明确假设，只做一类改动
3. 修改相关文件
4. 运行评估：

```bash
uv run skill_evaluate.py <skill_name> > run.log 2>&1
```

5. 从 `run.log` 中提取：

```bash
grep "^skill_score:\|^errors:" run.log
```

6. 记录到 `results.tsv`
7. 分数提升则保留，否则回滚这轮改动

## 实验建议

- 优先做小步、可解释的改动
- 优先修复低分用例暴露出来的模式问题
- 多利用正例/反例，而不是堆砌抽象原则
- 检查 `last_eval.json`，找出失败最集中的场景
- 当 `resources/` 与 `templates/` 的内容已经成为实际行为的一部分时，不要只改 `SKILL.md`

## 终止条件

除非用户明确要求暂停，否则进入循环后持续迭代，不要反复询问是否继续。
