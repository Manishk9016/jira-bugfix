#!/usr/bin/env python3
"""PreToolUse hook: ask the user before any git command that changes something, and keep
the tokens file out of the conversation.

Only acts in projects that use this plugin (a .bugfix folder exists). Read-only
git (status, diff, log, show, blame) passes. The plugin's own bugfix.py git
steps also pass: they refuse to run without the user's recorded approval.
"""
import json
import os
import re
import sys
from pathlib import Path

OPTS = r"(?:\s+(?:-C|-c|--git-dir|--work-tree)[\s=]+(?:\"[^\"]*\"|'[^']*'|\S+)|\s+--?[\w-]+(?:=\S+)?)*"
GIT = r"(?:^|[\s;&|(`/])git" + OPTS + r"\s+"
WRITES = re.compile(
    GIT + r"(?:commit|push|pull|fetch|merge|rebase|reset|revert|cherry-pick|checkout|switch|restore"
    r"|tag\s+[^\s-]|clean|am|stash(?!\s+(?:list|show))|worktree\s+(?:add|remove|move|prune)"
    r"|branch\s+(?:-[dDmMcCfu]|--(?:delete|move|copy|force|set-upstream)|[^\s\-|;&]\S*))(?![\w-])"
    r"|(?:^|[\s;&|(`/])gh\s+pr\s+(?:create|merge|close|edit|ready|review|comment)\b"
    r"|(?:^|[\s;&|(`/])gh\s+repo\s+(?:create|delete|fork|sync)\b",
    re.M,
)


def answer(decision, reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": f"jira-bugfix: {reason}"}}))


def ours(cwd, command):
    if any((d / ".bugfix").is_dir() for d in (cwd, *cwd.parents)) or ".bugfix" in command:
        return True
    home = Path(os.environ.get("JIRA_BUGFIX_HOME") or Path.home() / ".jira-bugfix")
    try:
        known = json.loads((home / "projects.json").read_text("utf-8"))
    except (OSError, ValueError):
        return False
    places = [p for repo, v in known.items() for p in (repo, v.get("work") if isinstance(v, dict) else v)]
    return any(p and (Path(p) in (cwd, *cwd.parents) or p in command) for p in places)


def shared_memory():
    """Folders of the projects' shared memory, for every project set up on this computer."""
    home = Path(os.environ.get("JIRA_BUGFIX_HOME") or Path.home() / ".jira-bugfix")
    try:
        for repo, v in json.loads((home / "projects.json").read_text("utf-8")).items():
            yield Path((v.get("memory") if isinstance(v, dict) else None) or Path(repo) / ".bugfix/memory").resolve()
    except (OSError, ValueError):
        return


def may_write(folder, session):
    try:
        return json.loads((folder / "writer.json").read_text("utf-8"))["owner"] == session
    except (OSError, ValueError, KeyError):
        return False


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    command = (event.get("tool_input") or {}).get("command") or ""
    cwd = Path(event.get("cwd") or ".").resolve()
    target = " ".join(str(v) for k, v in (event.get("tool_input") or {}).items() if k in ("file_path", "path", "command"))
    if re.search(r"\.jira-bugfix(?:[/\\]+(?:credentials|config|\*|\s|$)|\s|$)", target):
        return answer("deny", "this folder holds the user's tokens. They edit the file themselves; "
                      "`bugfix.py config` shows the settings with the tokens hidden, and `bugfix.py set` changes one.")
    if event.get("tool_name") in ("Edit", "Write"):
        file = (cwd / ((event.get("tool_input") or {}).get("file_path") or "")).resolve()
        for folder in shared_memory():
            if folder in file.parents and not may_write(folder, event.get("session_id")):
                return answer("deny", "project memory is shared by all tickets and read-only for them. Only the session "
                              "that ran `bugfix.py memory-sync` may write to it, until `memory-done`.")
    if event.get("tool_name") in ("Read", "Edit", "Write", "Grep") or not ours(cwd, command):
        return
    if event.get("tool_name") == "Bash" and not WRITES.search(command):
        return
    answer("ask", "this changes git or GitHub, so it needs your OK.")


main()
