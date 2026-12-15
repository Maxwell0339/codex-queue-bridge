# Codex Queue Bridge

## 安装

在项目所在的 macOS 或 Linux 机器上安装 `agy`、Python 3.8 或更高版本，并登录 Codex CLI。新建和继续对话需要 CLI 支持 `codex exec --json` 和 `codex exec resume`，向已有交互式会话发消息还需要 `codex queue`。

进入 `codex-queue-bridge` 目录，执行以下命令，将技能安装到 [AGY 的全局技能目录](https://antigravity.google/docs/skills?tab=cli#cli-skill-locations)。

```bash
skill_dir=~/.gemini/config/skills/codex-queue-bridge
mkdir -p "$skill_dir/scripts"
cp SKILL.md "$skill_dir/"
cp scripts/codex_bridge.py "$skill_dir/scripts/"
```

## 在 AGY 中使用

在项目目录中运行 `agy`。如果 AGY 已经打开，输入 `/skills reload` 加载更新。
如果 AGY 没有关联项目，在首条消息里写明项目的绝对路径，例如“在 `/home/me/my-project` 中新建 Codex 会话”。请使用 Git 仓库或 Codex 已信任的目录。

**新建对话**时直接发送任务，无需手动打开 Codex 或提供 Thread ID。

```text
/codex-queue-bridge 新开一个 Codex 会话，检查当前项目的 README，列出缺失的安装步骤，先不要修改文件。
```

AGY 会在后台创建本地 Codex 会话，返回答复和 Thread ID。在同一个 AGY 对话里**继续追问**时，AGY 会用这个 ID 找回上文。

```text
请让刚才的 Codex 把这些步骤按安装顺序整理好。
```

如果换了 AGY 对话，想接着之前的任务做，可以告诉 AGY “继续上次由你创建的 Codex 会话”，并附上原来的 Thread ID。

**向已打开的 Codex 会话发消息**时，将示例中的 UUID 换成目标会话的 Thread ID。

```text
/codex-queue-bridge 请让 Codex 会话 12345678-1234-1234-1234-123456789abc 检查当前项目的 README，列出缺失的说明，并把结果返回给我。
```
