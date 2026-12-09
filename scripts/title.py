#!/usr/bin/env python3
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

for _s in (sys.stdin, sys.stdout):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\].*?(?:\x07|\x1b\\)")
USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
META_SPLIT_RE = re.compile(r"<(?:ADDITIONAL_METADATA|USER_SETTINGS_CHANGE|SYSTEM_MESSAGE)>", re.S)

STATE_MAP = {
    "idle": "🟢",
    "working": "🔄",
    "thinking": "🤔",
    "tool_use": "🔧",
    "reviewing": "👀",
    "initializing": "🚀",
    "authenticating": "🔑",
    "error": "❌",
}

SKIP_TOOLS = {
    "update_steps",
    "memory_review",
    "enter_plan_mode",
    "exit_plan_mode",
}

TRIVIAL_PROMPTS = {
    "do it",
    "ok",
    "okay",
    "yes",
    "y",
    "go",
    "continue",
    "继续",
    "好",
    "好的",
    "行",
    "可以",
    "确认",
    "执行",
    "开始",
}


def clean_text(s):
    if not s:
        return ""
    text = ANSI_RE.sub("", str(s))
    text = CTRL_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def truncate_display(s, max_cols=30):
    text = clean_text(s)
    if not text:
        return ""
    cols = 0
    out = []
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if cols + w > max_cols:
            while out and cols > max_cols - 1:
                removed = out.pop()
                cols -= 2 if unicodedata.east_asian_width(removed) in ("W", "F") else 1
            return "".join(out).rstrip() + "…"
        out.append(ch)
        cols += w
    return "".join(out)


def unquote_arg(v):
    if isinstance(v, str):
        stripped = v.strip()
        if stripped and stripped[0] in ('"', "[", "{"):
            try:
                return json.loads(stripped)
            except Exception:
                return v
    return v


def remaining_seconds(q):
    rt = q.get("reset_time")
    if rt:
        try:
            t = datetime.fromisoformat(str(rt).replace("Z", "+00:00"))
            return int((t - datetime.now(timezone.utc)).total_seconds())
        except Exception:
            pass
    sec = q.get("reset_in_seconds")
    try:
        return int(sec) if sec is not None else None
    except Exception:
        return None


def fmt_dur(sec):
    if sec is None or sec <= 0:
        return ""
    d = sec // 86400
    h = (sec % 86400) // 3600
    m = (sec % 3600) // 60
    if d:
        return f"{d}d{h}h"
    if h:
        return f"{h}h{m}m"
    if m > 0:
        return f"{m}m"
    return "<1m"


def detect_quota_group(model):
    if not isinstance(model, dict):
        return "gemini"
    ident = f"{model.get('id') or ''} {model.get('display_name') or ''}".lower()
    if any(k in ident for k in ("claude", "sonnet", "opus", "haiku", "gpt")):
        return "3p"
    return "gemini"


def format_quota_parts(data):
    quota = data.get("quota")
    if not isinstance(quota, dict):
        return "--", ""
    cur = detect_quota_group(data.get("model") or {})
    other = "3p" if cur == "gemini" else "gemini"

    for q in (quota.get(f"{cur}-5h"), quota.get(f"{other}-5h")):
        if isinstance(q, dict) and q.get("remaining_fraction") is not None:
            try:
                pct = round(float(q["remaining_fraction"]) * 100)
            except Exception:
                continue
            dur = fmt_dur(remaining_seconds(q))
            return f"{pct}%", dur
    return "--", ""


def summarize_tool_call(tc):
    if not isinstance(tc, dict):
        return None
    name = str(tc.get("name") or "").strip()
    if not name or name in SKIP_TOOLS:
        return None
    args = tc.get("args") if isinstance(tc.get("args"), dict) else {}

    if name == "run_command":
        summary = clean_text(unquote_arg(args.get("toolSummary")))
        if summary:
            return summary
        cmd = clean_text(unquote_arg(args.get("CommandLine")))
        if cmd:
            return cmd.split(";")[0].split("|")[0].strip()
        return "运行命令"

    if name == "invoke_subagent":
        role = clean_text(unquote_arg(args.get("Role")))
        return role or "子代理任务"

    if name in ("edit_file", "write_file", "read_file"):
        path = clean_text(unquote_arg(args.get("Path")))
        prefix = {"edit_file": "编辑", "write_file": "写入", "read_file": "读取"}[name]
        if path:
            base = os.path.basename(os.path.normpath(path))
            return f"{prefix} {base}" if base else prefix
        return prefix

    if name == "search_web":
        q = clean_text(unquote_arg(args.get("query")))
        return f"搜索 {q}" if q else "网络搜索"

    if name == "call_mcp_tool":
        tname = clean_text(unquote_arg(args.get("ToolName")))
        if tname in SKIP_TOOLS:
            return None
        return tname or name

    return name


def extract_user_prompt(content):
    if not content:
        return ""
    raw = str(content)
    m = USER_REQ_RE.search(raw)
    if m:
        body = m.group(1)
    else:
        body = META_SPLIT_RE.split(raw, maxsplit=1)[0]
    lines = [clean_text(line) for line in body.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ""
    return clean_text(" ".join(lines))


def _scan_transcript_bytes(path, max_bytes):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        seeked = size > max_bytes
        if seeked:
            f.seek(-max_bytes, os.SEEK_END)
        chunk = f.read()
    lines = chunk.splitlines()
    if seeked and lines:
        lines = lines[1:]

    active_step = None
    steps_resolved = False
    latest_tool = None
    seen_user_input = False
    last_user_req = None
    fallback_user_req = None

    for raw_line in reversed(lines):
        if not raw_line.strip():
            continue
        try:
            obj = json.loads(raw_line.decode("utf-8", errors="ignore"))
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue

        typ = obj.get("type")
        src = obj.get("source")

        if not seen_user_input and typ == "PLANNER_RESPONSE":
            tcs = obj.get("tool_calls")
            if isinstance(tcs, list):
                for tc in reversed(tcs):
                    if not isinstance(tc, dict):
                        continue
                    tname = tc.get("name")
                    if tname == "update_steps" and not steps_resolved:
                        args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                        steps = unquote_arg(args.get("steps"))
                        if isinstance(steps, list):
                            steps_resolved = True
                            for st in steps:
                                if isinstance(st, dict) and str(st.get("status", "")).lower() == "in_progress":
                                    title = clean_text(st.get("title"))
                                    if title:
                                        active_step = title
                                        break
                    elif latest_tool is None:
                        summary = summarize_tool_call(tc)
                        if summary:
                            latest_tool = summary

        elif typ == "USER_INPUT" and src == "USER_EXPLICIT":
            seen_user_input = True
            prompt = extract_user_prompt(obj.get("content"))
            if prompt:
                if fallback_user_req is None:
                    fallback_user_req = prompt
                if prompt.lower() not in TRIVIAL_PROMPTS:
                    last_user_req = prompt
                    break

    return active_step, latest_tool, last_user_req, fallback_user_req, size


def resolve_transcript_path(data):
    candidates = []
    tp = data.get("transcript_path")
    if isinstance(tp, str) and tp.strip():
        tp = tp.strip()
        candidates.append(tp)
        if "/.gemini/antigravity/brain/" in tp:
            candidates.append(tp.replace("/.gemini/antigravity/brain/", "/.gemini/antigravity-cli/brain/", 1))
    conv_id = str(data.get("conversation_id") or data.get("session_id") or "").strip()
    if conv_id:
        cli_root = os.path.expanduser("~/.gemini/antigravity-cli/brain")
        candidates.append(os.path.join(cli_root, conv_id, ".system_generated", "logs", "transcript.jsonl"))
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def inspect_transcript(data):
    transcript_path = resolve_transcript_path(data)
    if not transcript_path:
        return None, None, None
    try:
        active_step, latest_tool, last_user_req, fallback_user_req, size = _scan_transcript_bytes(
            transcript_path, 262144
        )
        if last_user_req is None and size > 262144:
            active_step2, latest_tool2, last_user_req2, fallback_user_req2, _ = _scan_transcript_bytes(
                transcript_path, 1048576
            )
            active_step = active_step or active_step2
            latest_tool = latest_tool or latest_tool2
            last_user_req = last_user_req2
            fallback_user_req = fallback_user_req or fallback_user_req2
        return active_step, latest_tool, (last_user_req or fallback_user_req)
    except Exception:
        return None, None, None


def build_title(data):
    if not isinstance(data, dict):
        return "agy"

    raw_state = str(data.get("agent_state") or "idle").lower()
    subagents = data.get("subagents") or []
    running_subs = [
        s for s in subagents
        if isinstance(s, dict) and str(s.get("status", "")).lower() == "running"
    ]
    try:
        task_count = int(data.get("task_count") or 0)
    except Exception:
        task_count = 0
    bg_count = max(0, task_count) + len(running_subs)
    try:
        pending_inputs = int(data.get("pending_input_count") or 0)
    except Exception:
        pending_inputs = 0
    confirm_pending = bool(data.get("tool_confirmation_pending"))

    is_idle = (raw_state == "idle" and bg_count == 0 and not confirm_pending)

    if confirm_pending:
        part_status = "⚠️"
    elif raw_state == "idle" and bg_count > 0:
        part_status = "⏳"
    else:
        part_status = STATE_MAP.get(raw_state, "🤖")

    quota_pct, quota_dur = format_quota_parts(data)

    active_step, latest_tool, last_user_req = inspect_transcript(data)
    conv_title = clean_text(data.get("conversation_title") or "")
    ws = data.get("workspace") if isinstance(data.get("workspace"), dict) else {}
    ws_dir = ws.get("current_dir") or data.get("cwd") or ""
    ws_name = os.path.basename(os.path.normpath(str(ws_dir))) if ws_dir else ""
    if ws_name in (".", "/", "\\"):
        ws_name = ""
    sub_label = ""
    if running_subs:
        sub_label = clean_text(running_subs[0].get("role") or running_subs[0].get("name") or "")

    if not is_idle:
        task_text = (
            active_step
            or sub_label
            or latest_tool
            or last_user_req
            or conv_title
            or ws_name
            or "agy"
        )
    else:
        task_text = (
            last_user_req
            or conv_title
            or ws_name
            or "agy"
        )

    head = clean_text(f"{part_status} {quota_pct}")
    task_short = truncate_display(task_text, 24)
    parts = [p for p in (head, task_short, quota_dur) if p]
    result = clean_text(" · ".join(parts))
    return result or "agy"


def main():
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw and raw.strip() else {}
        print(build_title(data))
    except Exception:
        print("agy")


if __name__ == "__main__":
    main()
