# agyCustomInfo

Custom dynamic **terminal window/tab title** (`title.py`) and **bottom status line** (`statusline.py`) for **Antigravity CLI (`agy`)**, with zero third-party dependencies (pure Python 3 standard library).

为 **Antigravity CLI (`agy`)** 打造的原生动态**终端标题栏**与**底部状态栏**增强方案，纯 Python 3 标准库实现，零外部依赖、零额外网络请求、一键自动配置。

---

## Preview / 效果预览

### 1. Dynamic Terminal Title (`title.py`)

Format: **`<State Icon> <5h Quota%> · <Active Step / Last Prompt> · <Reset Countdown>`**

* `🟢 95% · 重构登录模块 · 4h15m` — Idle (shows last meaningful user prompt)
* `🔄 95% · 编写单元测试 · 4h15m` — Working (shows current `in_progress` step or latest tool summary)
* `🔧 85% · Run pytest suite · 45m` — Running a tool
* `⚠️ 60% · 发布脚本检查 · 10m` — Waiting for tool approval confirmation
* `⏳ 90% · 代码库调研 · 1h30m` — Main thread idle while background task / subagent is running

Key features:
* Single-emoji state indicator (`🟢` idle / `🔄` working / `🤔` thinking / `🔧` tool / `👀` reviewing / `⚠️` approval pending / `⏳` background / `❌` error)
* Automatically picks `gemini-5h` or `3p-5h` quota based on the active model
* While running: extracts the active `in_progress` step from `update_steps` (or running subagent / latest tool summary)
* When idle: switches to the last meaningful user prompt (skipping trivial confirmations like `ok` / `do it`)
* Automatically works around the `agy` CLI `transcript_path` missing `-cli` directory issue

### 2. Bottom Status Line (`statusline.py`)

```text
Gemini 4 Neon-low │ ● 空闲 │ 22% 1M │ 5h: 90%(3h53m) / wk: 2%(3d11h) │ 3P 5h: 6%(1h0m) / wk: 53%(5d18h) │ user@example.com (Pro)
```

Shows:
* Active model & reasoning effort
* Agent state
* Context window usage % & size (color-coded: blue < 50%, yellow 50–79%, red ≥ 80%)
* Current model group 5h + weekly quota & reset countdown (supports Gemini, Argon weekly, and 3P Claude/GPT groups)
* Secondary model group 5h + weekly quota
* Signed-in account email & subscription tier (`email (plan_tier)`)

---

## Quick Install / 一键安装

### For Humans / 手动安装

```bash
git clone https://github.com/Cormor/agyCustomInfo.git
cd agyCustomInfo
python3 install.py
```

*(On native Windows PowerShell, use `python install.py`.)*

Optional flags:
* `--wt-hide-icon`: Also configure Windows Terminal (`v1.25+`) with a `system-no-icon` theme (`"iconStyle": "hidden"`) to hide default tab icons (such as the PowerShell icon) so the title's leading state emoji sits directly in the icon slot.
* `--no-title` / `--no-statusline`: Install only one of the two components.
* `--dry-run`: Preview changes without modifying any files.
* `--uninstall`: Remove `title` and `statusLine` entries from `~/.gemini/antigravity-cli/settings.json`.

### For AI Agents / 给 AI 的自动安装指引

If a user gives you this repository URL and asks you to set up `agy` title & statusline:

```bash
git clone https://github.com/Cormor/agyCustomInfo.git /tmp/agyCustomInfo && python3 /tmp/agyCustomInfo/install.py
```

`install.py` will:
1. Copy `scripts/title.py` and `scripts/statusline.py` to `~/.gemini/antigravity-cli/` with executable permissions.
2. Atomically merge `"title"` and `"statusLine"` into `~/.gemini/antigravity-cli/settings.json` (preserving all existing user settings and `0600` permissions).
3. Run built-in smoke tests against both scripts and print live previews.

If the user is on Windows Terminal (including WSL inside Windows Terminal) and wants to hide the default PowerShell/shell tab icon, pass `--wt-hide-icon`.

---

## Manual Configuration / 手动配置参考

Copy `scripts/title.py` and `scripts/statusline.py` to `~/.gemini/antigravity-cli/`, then add to `~/.gemini/antigravity-cli/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 ~/.gemini/antigravity-cli/statusline.py",
    "enabled": true
  },
  "title": {
    "type": "command",
    "command": "python3 ~/.gemini/antigravity-cli/title.py",
    "enabled": true
  }
}
```

New `agy` sessions pick up the config automatically. For already-running sessions, run `/title on` and `/statusline on` (or restart `agy`).

---

## Requirements

* Antigravity CLI (`agy`) with `statusLine` and `title` support
* Python 3.8+ (standard library only)

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) (`LicenseRef-MITNC-1.0`, source-available — excludes Anthropic, PBC, its affiliates, crawlers, and Claude models; reserves TDM rights under EU Directive 2019/790 Art. 4(3)). Prior commits and releases under MIT retain their original MIT rights.
