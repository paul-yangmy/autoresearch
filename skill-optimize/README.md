# skill-optimize

`skill-optimize/<skill_name>/` 是优化过程中的工作副本目录。

首次运行 `uv run skill_evaluate.py <skill_name>` 时，如果该目录不存在，程序会自动从 `skills/<skill_name>/` 复制一份完整 skill 到这里，后续评估默认读取这里的内容。
