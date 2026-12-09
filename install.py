#!/usr/bin/env python3
"""
One-click installer for agyCustomInfo (Antigravity CLI dynamic title & statusline).
Pure Python 3 standard library. Safe, idempotent, preserves existing settings.
"""
import argparse
import glob
import json
import os
import platform
import shutil
import subprocess
import sys

REPO_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(REPO_DIR, "scripts")
AGY_DIR = os.path.expanduser("~/.gemini/antigravity-cli")
SETTINGS_PATH = os.path.join(AGY_DIR, "settings.json")


def atomic_write_json(path, data, mode=None):
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    tmp_path = os.path.join(parent, f".{os.path.basename(path)}.tmp.{os.getpid()}")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    if mode is not None and os.name != "nt":
        os.chmod(tmp_path, mode)
    os.replace(tmp_path, path)


def load_json(path):
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def detect_python_cmd():
    return "python" if os.name == "nt" else "python3"


def find_wt_settings():
    candidates = []
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidates.extend(
                glob.glob(os.path.join(local_app, "Packages", "Microsoft.WindowsTerminal*", "LocalState", "settings.json"))
            )
    else:
        # WSL environment
        candidates.extend(
            glob.glob("/mnt/c/Users/*/AppData/Local/Packages/Microsoft.WindowsTerminal*/LocalState/settings.json")
        )
    return [p for p in candidates if os.path.isfile(p)]


def configure_wt_hide_icon(dry_run=False):
    paths = find_wt_settings()
    if not paths:
        print("[WT] Windows Terminal settings.json not found, skipping.")
        return
    wt_path = paths[0]
    cfg = load_json(wt_path)
    theme_name = "system-no-icon"
    new_theme = {
        "name": theme_name,
        "window": {"applicationTheme": "system"},
        "tab": {
            "background": "terminalBackground",
            "unfocusedBackground": "#00000000",
            "iconStyle": "hidden",
        },
    }
    themes = cfg.get("themes")
    if not isinstance(themes, list):
        themes = []
    themes = [t for t in themes if not (isinstance(t, dict) and t.get("name") == theme_name)]
    themes.append(new_theme)
    cfg["themes"] = themes
    cfg["theme"] = theme_name
    if dry_run:
        print(f"[DRY-RUN] Would update Windows Terminal theme to '{theme_name}' in {wt_path}")
        return
    atomic_write_json(wt_path, cfg)
    print(f"[WT] Updated theme to '{theme_name}' (iconStyle=hidden) in {wt_path}")


def smoke_test(py_cmd, script_path, label):
    sample = json.dumps({
        "agent_state": "idle",
        "model": {"id": "Gemini 4 Neon (Low)", "display_name": "Gemini 4 Neon (Low)", "effort": "low"},
        "context_window": {"used_percentage": 18, "context_window_size": 1048576},
        "quota": {
            "gemini-5h": {"remaining_fraction": 0.95, "reset_in_seconds": 14400},
            "gemini-weekly": {"remaining_fraction": 0.80, "reset_in_seconds": 360000},
            "3p-5h": {"remaining_fraction": 0.90, "reset_in_seconds": 10800},
            "3p-weekly": {"remaining_fraction": 0.75, "reset_in_seconds": 400000},
        },
        "conversation_title": "Demo Task",
        "email": "user@example.com",
        "plan_tier": "Pro",
    })
    p = subprocess.run([py_cmd, script_path], input=sample, text=True, capture_output=True, timeout=5)
    if p.returncode != 0:
        raise RuntimeError(f"{label} smoke test failed (exit {p.returncode}): {p.stderr}")
    print(f"[OK] {label} preview: {p.stdout.strip()}")


def main():
    parser = argparse.ArgumentParser(description="Install agyCustomInfo (dynamic title & statusline for Antigravity CLI).")
    parser.add_argument("--no-title", action="store_true", help="Skip installing title.py")
    parser.add_argument("--no-statusline", action="store_true", help="Skip installing statusline.py")
    parser.add_argument("--wt-hide-icon", action="store_true", help="Hide default tab icons in Windows Terminal (v1.25+)")
    parser.add_argument("--uninstall", action="store_true", help="Disable title/statusLine in settings.json")
    parser.add_argument("--dry-run", action="store_true", help="Show planned changes without writing files")
    args = parser.parse_args()

    py_cmd = detect_python_cmd()
    cfg = load_json(SETTINGS_PATH)

    if args.uninstall:
        changed = False
        for key in ("title", "statusLine"):
            if key in cfg:
                cfg.pop(key, None)
                changed = True
        if args.dry_run:
            print(f"[DRY-RUN] Would remove title/statusLine from {SETTINGS_PATH}")
        elif changed:
            atomic_write_json(SETTINGS_PATH, cfg, mode=0o600)
            print(f"[OK] Removed title/statusLine from {SETTINGS_PATH}")
        else:
            print("[OK] Nothing to remove in settings.json")
        return

    os.makedirs(AGY_DIR, exist_ok=True)
    installed = []

    if not args.no_title:
        src = os.path.join(SCRIPTS_DIR, "title.py")
        dst = os.path.join(AGY_DIR, "title.py")
        if args.dry_run:
            print(f"[DRY-RUN] Copy {src} -> {dst}")
        else:
            shutil.copy2(src, dst)
            if os.name != "nt":
                os.chmod(dst, 0o755)
            cfg["title"] = {
                "type": "command",
                "command": f"{py_cmd} ~/.gemini/antigravity-cli/title.py",
                "enabled": True,
            }
            installed.append(("title.py", dst))

    if not args.no_statusline:
        src = os.path.join(SCRIPTS_DIR, "statusline.py")
        dst = os.path.join(AGY_DIR, "statusline.py")
        if args.dry_run:
            print(f"[DRY-RUN] Copy {src} -> {dst}")
        else:
            shutil.copy2(src, dst)
            if os.name != "nt":
                os.chmod(dst, 0o755)
            cfg["statusLine"] = {
                "type": "command",
                "command": f"{py_cmd} ~/.gemini/antigravity-cli/statusline.py",
                "enabled": True,
            }
            installed.append(("statusline.py", dst))

    if args.dry_run:
        print(f"[DRY-RUN] Would update {SETTINGS_PATH}")
    elif installed:
        atomic_write_json(SETTINGS_PATH, cfg, mode=0o600)
        print(f"[OK] Updated {SETTINGS_PATH}")
        for label, dst in installed:
            smoke_test(py_cmd, dst, label)

    if args.wt_hide_icon:
        configure_wt_hide_icon(dry_run=args.dry_run)

    if not args.dry_run:
        print("\nDone! New `agy` sessions will apply automatically.")
        print("For already-open sessions, run `/title on` and `/statusline on` (or restart `agy`).")


if __name__ == "__main__":
    main()
