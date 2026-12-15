---
name: codex-queue-bridge
description: >-
  让 Antigravity（AGY）在本机创建 Codex 会话并发送任务，继续追问，或通过
  Thread ID 给已有的交互式 Codex 会话发消息并等待答复。用户要求交给 Codex
  处理、与 Codex 交流或查看执行结果时使用。新建会话无需用户提供 ID。
---

# Codex Queue Bridge

在目标项目所在的 macOS 或 Linux 上运行 [codex_bridge.py](./scripts/codex_bridge.py)。
需要 Python 3.8 及以上版本和已登录的 Codex CLI。新建和继续对话使用
`codex exec --json` 和 `codex exec resume`。给交互式会话发消息需要
`codex queue` 和可读的 `$CODEX_HOME/sessions/`（默认在 `~/.codex` 下）。

## 选择会话

- 用户要求**新建会话**，或首次把任务交给 Codex 且未指定已有会话时，直接用
  `--new` 发送实际任务。无需让用户先打开 Codex 或提供 Thread ID。
- 用户要**继续追问**时，从当前 AGY 对话中取出对应的 `thread_id`。
  用 `--continue UUID` 继续本技能通过 `--new` 创建的会话，即使首轮命令已退出也能继续。
  用户提供之前由本技能创建的会话 ID 时，同样使用 `--continue`。
- 用户指定**已有交互式会话**时，使用 `--thread UUID`。继续向该会话发消息也用
  `--thread`。仅等待正在执行的任务时，省略消息参数。
- 用户明确要求接着某个已有会话处理，但无法从对话中确定目标时，先请用户指明会话。
  不要用 `--last` 或按文件时间猜测目标，以免把消息发给其他项目。

## 调用示例

新建会话时，将 `$project_dir` 换成用户指定的项目绝对路径，未指定时使用当前
AGY 工作区的项目根目录。AGY 的命令可能在临时目录 `brain/.../scratch` 中启动，
直接传入这个目录会导致 Codex 拒绝运行。如果没有关联项目，也无法从对话确定目录，
请用户指定项目路径。保留 Codex 的目录信任检查。

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --new --cd "$project_dir" --timeout 600 \
  --message "请检查 README，列出缺失的安装步骤，只读文件。"
```

追问时，将 `$thread_id` 换成上一次返回的 UUID。默认沿用原项目目录。

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --continue "$thread_id" --timeout 600 \
  --message "请把刚才的建议按优先级排序。"
```

给已有交互式会话发消息时，脚本先监听会话记录，再调用 `codex queue`，
通过 macOS 的 `kqueue` 或 Linux 的 `inotify` 等待对应任务结束。

```bash
python3 ~/.gemini/config/skills/codex-queue-bridge/scripts/codex_bridge.py \
  --thread "$thread_id" --timeout 600 \
  --message "请汇报当前进度。"
```

## 执行和返回结果

- 长消息或含有 shell 特殊字符的消息可用 `--message-file /path/to/prompt.txt`
  或 `--message-file -` 从文件或标准输入传入。保留默认 JSON 输出，使用
  `--raw-message` 会丢失会话 ID。
- 通过 `run_command` 后台运行脚本，设置 `WaitMsBeforeAsync: 500`，
  `NotificationTimeoutSeconds` 应大于脚本超时时间，例如脚本为 600 秒时设为 660 秒。
  命令转入后台后结束本轮，等待 AGY 自动通知，避免轮询或调用 `sleep`。
  如果命令已返回结果，直接处理。
- 返回 `task_complete`（退出码 0）时，向用户转述 `message`。新建成功后附上
  `thread_id`，在本次 AGY 对话中记住它对应的项目和任务。追问时自行复用。
- 返回 `timeout`（124）、`turn_aborted`（2）或其他错误时，说明原因并保留已返回的
  `thread_id`。不要自动重发任务，尤其是已入队的消息。新建和追问失败时查看
  `error` 或 `stderr`，入队失败时查看 `stderr`，排队超时时查看 `queue_stderr`
  和 `matched_user_message`。

## 协作注意事项

- 不直接写入 Codex 的 SQLite 数据库。仅在已知交互式会话未运行且需要唤醒时，
  才给 `--thread` 加 `--resume`，避免与已打开的会话争用写锁。
- 遵守沙箱和授权设置。若无法访问 Codex 程序、会话目录或项目，按需请求授权。
- 如果 AGY 和 Codex 要同时修改同一项目，明确分配各自负责的文件，或让一方只读审查。
