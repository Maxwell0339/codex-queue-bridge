# Codex Queue Bridge

## 安装

在目标 Codex 会话所在的 Linux 机器上安装。该机器需要有 `agy`、Python 3.8 或更高版本，以及支持 `codex queue` 的 Codex CLI。

将技能目录复制到 Linux 机器后，进入 `codex-queue-bridge` 目录，执行以下命令，将技能安装到 AGY 的全局技能目录。 [Antigravity 技能文档](https://antigravity.google/docs/skills?tab=cli#cli-skill-locations)

```bash
skill_dir=~/.gemini/config/skills/codex-queue-bridge
mkdir -p "$skill_dir/scripts"
cp SKILL.md "$skill_dir/"
cp scripts/codex_bridge.py "$skill_dir/scripts/"
```

## 在 AGY 中使用

在同一台 Linux 机器上运行 `agy`。如果 AGY 已经打开，输入 `/skills reload` 加载刚安装的技能。

在 AGY 输入框中发送下面这条消息，将示例 UUID 替换成目标 Codex 会话的 Thread ID，并把任务换成你自己的内容。

```text
/codex-queue-bridge 请让 Codex 会话 12345678-1234-1234-1234-123456789abc 检查当前项目的 README，列出缺失的说明，并把结果返回给我。
```
