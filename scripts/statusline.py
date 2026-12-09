#!/usr/bin/env python3
import sys, json, re
from datetime import datetime, timezone

for s in (sys.stdin, sys.stdout):
    try:
        s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def remaining_seconds(q):
    """优先用 reset_time 对绝对时间重算，避免 reset_in_seconds 停留在上次推送时的旧值。"""
    rt = q.get("reset_time")
    if rt:
        try:
            t = datetime.fromisoformat(rt.replace("Z", "+00:00"))
            return int((t - datetime.now(timezone.utc)).total_seconds())
        except Exception:
            pass
    return q.get("reset_in_seconds")


def fmt_dur(sec):
    if sec is None or sec <= 0:
        return ""
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    return f"({d}d{h}h)" if d else (f"({h}h{m}m)" if h else f"({m}m)")


def fmt_q(q, label):
    if not isinstance(q, dict) or q.get("remaining_fraction") is None:
        return f"{label}: --"
    return f"{label}: {round(q['remaining_fraction'] * 100)}%{fmt_dur(remaining_seconds(q))}"


def group_text(quota, group):
    return f"{fmt_q(quota.get(f'{group}-5h'), '5h')} / {fmt_q(quota.get(f'{group}-weekly'), 'wk')}"


def fmt_size(n):
    if not n:
        return ""
    for unit, base in (("M", 1_000_000), ("K", 1_000)):
        if n >= base:
            v = n / base
            if unit == "M" and abs(n - round(v) * base) / base > 0.1:
                return f"{v:.1f}M"
            return f"{round(v)}{unit}"
    return str(n)


def detect_quota_group(model):
    """根据模型 id 与 display_name 判断所属额度组及是否为 Argon 系列。"""
    ident = f"{model.get('id') or ''} {model.get('display_name') or ''}".lower()
    if any(k in ident for k in ("claude", "sonnet", "opus", "haiku", "gpt")):
        return "3p", False
    if any(k in ident for k in ("gemini", "neon", "argon", "hydrogen", "carbon", "flash", "orchestrator")):
        return "gemini", "argon" in ident
    return "gemini", False


def main():
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        data = {}

    m = data.get("model") or {}
    name = str(m.get("display_name") or m.get("id") or "agy")
    effort = m.get("effort")
    base = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
    part_model = f"{base}-{effort}" if effort else name

    state = {"idle": "空闲", "thinking": "思考中", "working": "运行中", "tool_use": "工具执行"}
    raw_state = str(data.get("agent_state") or "idle").lower()
    part_status = f"● {state.get(raw_state, raw_state)}"

    cw = data.get("context_window") or {}
    pct = cw.get("used_percentage")
    if pct is None:
        part_ctx = "--"
    else:
        part_ctx = f"{round(pct)}% {fmt_size(cw.get('context_window_size'))}".strip()
        col = "\033[31m" if pct >= 80 else ("\033[33m" if pct >= 50 else "\033[34m")
        part_ctx = f"{col}{part_ctx}"

    # 额度分组：Gemini/Orchestrator 模型 -> gemini 组；其余(Claude/GPT-OSS 等) -> 3p 组
    quota = data.get("quota") or {}
    cur, is_argon = detect_quota_group(m)
    other = "3p" if cur == "gemini" else "gemini"
    names = {"gemini": "Gemini", "3p": "3P"}
    if is_argon and quota.get("gemini-argon-wtu-weekly") is not None:
        # Argon 系列有独立周额度（gemini-argon-wtu-weekly），5h 仍用 gemini 组
        part_cur = f"{fmt_q(quota.get('gemini-5h'), '5h')} / {fmt_q(quota.get('gemini-argon-wtu-weekly'), 'argon-wk')}"
    else:
        part_cur = group_text(quota, cur)
    part_other = f"{names[other]} {group_text(quota, other)}"

    email = str(data.get("email") or "").strip()
    tier = str(data.get("plan_tier") or "").strip()
    if email and tier:
        part_acct = f"{email} ({tier})"
    elif email:
        part_acct = email
    elif tier:
        part_acct = f"({tier})"
    else:
        part_acct = ""

    C, G, Y, P, D, R = "\033[36m", "\033[32m", "\033[33m", "\033[35m", "\033[90m", "\033[0m"
    sep = f" {D}│{R} "
    parts = [f"{C}{part_model}{R}", f"{G}{part_status}{R}", f"{part_ctx}{R}", f"{Y}{part_cur}{R}", f"{P}{part_other}{R}"]
    if part_acct:
        parts.append(f"{D}{part_acct}{R}")
    print(sep.join(parts))


if __name__ == "__main__":
    main()
