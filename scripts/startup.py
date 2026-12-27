#!/usr/bin/env python3
"""Run the ticket triage by itself when the user logs in to their computer.

  startup.py show       what would be installed, changes nothing
  startup.py install    add the login entry for this project
  startup.py uninstall  remove it
  startup.py run        do one triage now (this is what the login entry calls)

Run it from inside the project or its work folder. No admin rights needed on Windows, macOS or Linux.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True
import bugfix  # noqa: E402
import connect  # noqa: E402

HERE = Path(__file__).resolve().parent
BUGFIX = HERE / "bugfix.py"
READ_ONLY_BF = ["config", "jira", "init", "status", "open", "stage", "render", "graph", "memory-sync", "memory-check", "memory-done",
                "merge-check", "merged --no-fetch",
                "triage-check", "digest"]
JIRA_READ = ["searchJiraIssuesUsingJql", "getJiraIssue", "getAccessibleAtlassianResources", "atlassianUserInfo",
             "getJiraIssueRemoteIssueLinks"]


def entry(repo):
    """-> (file, its text) for this system's per-user login folder"""
    name = "jira-bugfix-" + re.sub(r"[^A-Za-z0-9]+", "-", str(repo)).strip("-")[-60:]
    py, me, path = sys.executable, str(HERE / "startup.py"), os.environ.get("PATH", "")
    if sys.platform == "win32":
        folder = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
        return folder / f"{name}.cmd", (f'@echo off\r\nchcp 65001 >nul\r\ncd /d "{repo}"\r\n'
                                        f'start "Ticket triage" /min "{py}" "{me}" run\r\n')
    if sys.platform == "darwin":
        args = "".join(f"<string>{escape(x)}</string>" for x in (py, me, "run"))
        return Path.home() / f"Library/LaunchAgents/{name}.plist", (
            '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>\n'
            f"<key>Label</key><string>{escape(name)}</string>\n<key>ProgramArguments</key><array>{args}</array>\n"
            f"<key>WorkingDirectory</key><string>{escape(str(repo))}</string>\n"
            f"<key>EnvironmentVariables</key><dict><key>PATH</key><string>{escape(path)}</string></dict>\n"
            "<key>RunAtLoad</key><true/>\n</dict></plist>\n")
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"
    return folder / f"{name}.desktop", ("[Desktop Entry]\nType=Application\nName=Ticket triage\n"
                                        f'Path={repo}\nExec="{py}" "{me}" run\n')


def allowed(cfg):
    """Only reading, notes under .bugfix, and the helper's harmless commands. No commit, push, branch or code edits."""
    servers = cfg.get("jira_servers") or ["claude_ai_Atlassian", "atlassian", "Atlassian", "jira"]
    bf = f'python3 "{BUGFIX}"'
    return (["Read", "Grep", "Glob", "Agent", "ToolSearch", "Skill", "Edit(.bugfix/**)"]
            + ([f"Edit(//{Path(cfg['memory_path']).as_posix().replace(':', '').lstrip('/')}/**)"] if cfg.get("memory_path") else [])
            + [f"Bash({bf} {c}:*)" for c in READ_ONLY_BF]
            + [f"Bash(git {c}:*)" for c in ("log", "show", "diff", "blame", "grep", "status", "ls-tree", "rev-parse")]
            + [f"mcp__{s}__{t}" for s in servers for t in JIRA_READ])


def run(repo, extra):
    claude = shutil.which("claude")
    if not claude:
        sys.exit("error: the `claude` command was not found. Install Claude Code's command line tool and sign in once.")
    work = repo / ".bugfix"
    subprocess.run([sys.executable, str(BUGFIX), "init"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
    bugfix.ROOT, bugfix.BF = repo, work
    cfg = bugfix.config()
    log, lock = work / "triage.log", work / "triage.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < 7200:
        sys.exit("a triage is already running")
    lock.write_text(str(os.getpid()))
    began = time.time()
    try:
        if cfg.get("triage_fetch"):  # off unless the user turned it on: nobody is there to ask
            url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=repo, stdout=subprocess.PIPE, text=True).stdout
            for wait in (0, 15, 45):  # the network may not be up right after login
                time.sleep(wait)
                if not subprocess.run(["git", "fetch", "origin", cfg["base_branch"]], cwd=repo,
                                      env=connect.git_env(url.strip()), stderr=subprocess.DEVNULL).returncode:
                    break
        prompt = (f'Read "{HERE.parent}/skills/ticket-triage/SKILL.md" and follow its unattended run. '
                  f'ROOT is "{HERE.parent}". BF is exactly: python3 "{BUGFIX}"\nNobody is here to answer questions.')
        cmd = [claude, "-p", prompt, "--plugin-dir", str(HERE.parent),
               "--permission-mode", "default", "--allowedTools", ",".join(allowed(cfg))]
        if cfg.get("triage_max_usd"):
            cmd += ["--max-budget-usd", str(cfg["triage_max_usd"])]
        with open(log, "w", encoding="utf-8") as out:
            code = subprocess.run(cmd + extra, cwd=repo, stdin=subprocess.DEVNULL, stdout=out,
                                  stderr=subprocess.STDOUT).returncode
    finally:
        lock.unlink(missing_ok=True)
    digest = Path(cfg["work_path"] or work / "reports") / "TODAY.md"
    if code or not digest.exists() or digest.stat().st_mtime < began - 2:
        sys.exit(f"triage did not finish; see {log}")
    print(digest)
    editor = shutil.which("code")
    if editor and not extra:
        subprocess.run([editor, str(digest)])


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action not in ("show", "install", "uninstall", "run"):
        sys.exit(__doc__)
    repo = bugfix.find_root()
    if action == "run":
        return run(repo, sys.argv[2:])
    path, text = entry(repo)
    if action == "show":
        print(f"file: {path}\ninstalled: {path.exists()}\nclaude: {shutil.which('claude') or 'NOT FOUND'}\n\n{text}")
    elif action == "install":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        print(f"installed: {path}\nIt runs at your next login. Try it now with: startup.py run")
    else:
        path.unlink(missing_ok=True)
        print(f"removed: {path}")


if __name__ == "__main__":
    main()
