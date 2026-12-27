#!/usr/bin/env python3
"""State, memory, token, report and git helper for the jira-bugfix skills.

Everything is kept in <repo>/.bugfix (hidden from git through .git/info/exclude).
Settings, tokens and paths come from ~/.jira-bugfix/config.json (see settings.py).
With a work folder set, each ticket gets <work folder>/<KEY>/ with its own checkout and report.
Run with -h, or `<command> -h`. Needs only Python 3.8+ and git.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
import connect  # noqa: E402
import graph  # noqa: E402
import settings  # noqa: E402

PLUGIN = Path(__file__).resolve().parent.parent
STAGES = ["opened", "triaged", "ticket-read", "branch-ready", "memory-fresh", "analyzed", "fix-chosen", "bug-caught", "fixing",
          "tests-passed", "tests-failed", "reviewed", "committed", "pr-raised", "done", "merged", "blocked"]


def die(msg):
    sys.exit(connect.redact(f"error: {msg}"))


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(*cmd, cwd=None, ok=False, env=None):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       encoding="utf-8", errors="replace")
    if p.returncode and not ok:
        die(f"`{' '.join(map(str, cmd[:6]))}` failed:\n{(p.stderr or p.stdout).strip()}")
    return p


def git(*args, cwd=None, ok=False, env=None):
    return run("git", "-c", "core.quotepath=off", *args, cwd=cwd or ROOT, ok=ok, env=env).stdout.rstrip("\n")


def origin():
    return git("remote", "get-url", "origin", ok=True)


def read_json(path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(connect.redact(text), "utf-8")
    tmp.replace(path)


def write_json(path, data):
    write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


REGISTRY = settings.HOME / "projects.json"  # projects set up here: {repo path: {"work": folder, "memory": folder}}


def find_root(name=None):
    known = read_json(REGISTRY, {})
    p = run("git", "rev-parse", "--path-format=absolute", "--git-common-dir", ok=True)
    if name or p.returncode:
        here = Path.cwd().resolve()
        works = {r: v.get("work") if isinstance(v, dict) else v for r, v in known.items()}
        fits = [r for r, work in works.items() if Path(r).is_dir() and (
            Path(r).name == name if name else work and (Path(work) == here or Path(work) in here.parents))]
        if not fits and not name:
            fits = [r for r in known if Path(r).is_dir()]
        if len(fits) == 1:
            return Path(fits[0])
        if not known:
            die("not inside a project, and none has been set up yet: run `setup` first")
        die("cannot tell which project: put `--project NAME` before the command. Known: "
            + ", ".join(Path(r).name for r in fits or known))
    common = Path(p.stdout.strip())  # the same for the main checkout and every worktree
    return common.parent if common.name == ".git" else common


# ---------------------------------------------------------------- setup

def config():
    if not BF.exists():
        die("not set up here yet: run `init` first")
    # .bugfix/config.json is where the first version kept a project's settings
    cfg = settings.for_project(ROOT, read_json(BF / "config.json", {}))
    cfg["base_branch"] = cfg["base_branch"] or detect_base()
    return cfg


def detect_base():
    head = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", ok=True)
    if head:
        return head.split("/", 1)[1]
    for name in ("main", "master", "develop"):
        for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
            if git("rev-parse", "-q", "--verify", ref, ok=True):
                return name
    return git("branch", "--show-current") or die("cannot tell the main branch: pass --base")


def base_ref(cfg):
    remote = f"origin/{cfg['base_branch']}"
    return remote if git("rev-parse", "-q", "--verify", remote, ok=True) else cfg["base_branch"]


def memory_dir():
    """The one place for this project's memory and graph, shared by every ticket and session.

    When the user changes the path in the settings, what exists moves along.
    """
    chosen = settings.for_project(ROOT, read_json(BF / "config.json", {}))["memory_path"]
    new = Path(chosen) / ROOT.name if chosen else BF / "memory"
    if ROOT in new.parents and BF not in new.parents:
        die(f"the memory folder {chosen} is inside the project, where it could get committed: choose one outside {ROOT}")
    entry = read_json(REGISTRY, {}).get(str(ROOT))
    old = Path((entry.get("memory") if isinstance(entry, dict) else None) or BF / "memory")
    if new != old and old.is_dir() and any(old.iterdir()):
        if new.exists() and any(new.iterdir()):
            print(f"note: {new} already holds a memory, so that one is used; the previous one stays in {old}")
        else:
            new.parent.mkdir(parents=True, exist_ok=True)
            if new.exists():
                new.rmdir()
            shutil.move(str(old), str(new))
            print(f"memory moved from {old} to {new}")
    return new


def register(cfg):
    now_, known = {"work": cfg["work_path"], "memory": str(MEM)}, read_json(REGISTRY, {})
    if known.get(str(ROOT)) != now_:
        write_json(REGISTRY, {**known, str(ROOT): now_})


def cmd_init(a):
    global MEM
    settings.create()
    for name in ("work_path", "memory_path", "pr_template", "python"):
        value = getattr(a, name)
        if value:
            settings.put(name, value if name == "python" else str(settings.full(value)), ROOT)
    if a.base:
        settings.put("base_branch", a.base, ROOT)
    MEM = memory_dir()
    BF.mkdir(exist_ok=True)
    MEM.mkdir(parents=True, exist_ok=True)
    cfg = config()
    if cfg["work_path"]:
        Path(cfg["work_path"]).mkdir(parents=True, exist_ok=True)
    register(cfg)
    if not (BF / "pr-template.md").exists():
        repo_tpl = [p for p in (ROOT / ".github/pull_request_template.md", ROOT / ".github/PULL_REQUEST_TEMPLATE.md",
                                ROOT / "docs/pull_request_template.md", ROOT / "pull_request_template.md") if p.exists()]
        shutil.copy(repo_tpl[0] if repo_tpl else PLUGIN / "assets/pr-template.md", BF / "pr-template.md")
    exclude = Path(git("rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
    lines = exclude.read_text("utf-8") if exclude.exists() else ""
    if "/.bugfix/" not in lines.splitlines():
        write(exclude, lines.rstrip("\n") + ("\n" if lines.strip() else "") + "/.bugfix/\n")
    print(f"ready: {ROOT}")
    show_config(cfg)


def cmd_setup(a):
    """First use: take the project from the settings, and clone it unless it is there already."""
    global ROOT, BF, MEM
    if settings.create():
        die(f"settings needed first. The user fills in this file and saves it, then run setup again:\n{settings.FILE}")
    if a.repo and re.match(r"https?://[^/]*@", a.repo):
        die("the address must not contain a token or password: the token belongs in the settings file")
    ready = [p for p in settings.projects() if not a.name or a.name in (
        settings.repo_name(p.get("repo") or ""), Path(p.get("folder") or "-").name)]
    if a.repo:
        ready = [{"repo": a.repo}]
    if len(ready) != 1:
        die(("no project is" if not ready else "more than one project is") + f" filled in under \"projects\" in {settings.FILE}"
            + ("" if not ready else ": pass --name"))
    if settings.problems():
        die("fix the settings first:\n- " + "\n- ".join(settings.problems()))
    if a.work_path:
        settings.put("work_path", str(settings.full(a.work_path)))
    if ready[0].get("folder"):
        ROOT = settings.full(ready[0]["folder"])
        ROOT = Path(run("git", "rev-parse", "--show-toplevel", cwd=ROOT).stdout.strip())
    else:
        name = settings.repo_name(ready[0]["repo"])
        work = settings.for_project(Path("/") / name, {})["work_path"] or die(f"\"paths\": \"work\" is empty in {settings.FILE}")
        ROOT = Path(work) / "_main" / name
        if not ROOT.exists():
            if len(a.approved.strip()) < 2:
                die("cloning needs the user's own yes, quoted with --approved")
            ROOT.parent.mkdir(parents=True, exist_ok=True)
            run("git", "clone", ready[0]["repo"], str(ROOT), env=connect.git_env(ready[0]["repo"]))
            print(f"cloned into {ROOT}")
    BF = ROOT / ".bugfix"
    cmd_init(a)


def show_config(cfg=None):
    have = settings.tokens()
    print(f"\nsettings file: {settings.FILE}")
    for label, name in (("Jira address", "JIRA_URL"), ("Jira email", "JIRA_EMAIL"), ("Jira token", "JIRA_TOKEN"),
                        ("Git token", "GIT_TOKEN")):
        print(f"  {label}: {'set' if name in have else 'not set'}")
    if cfg:
        print(f"  project: {ROOT}\n  memory: {MEM}")
        for name in (*settings.PROJECT_ONLY, "work_path", "pr_template", *settings.DEFAULTS, "report_language", "triage_max_usd"):
            print(f"  {name}: {cfg[name] if cfg[name] not in ('', None) else '-'}")
        print(f"  python for this project: {(settings.find_python(cfg['python']) or 'NOT FOUND') if cfg['python'] else '-'}")
    else:
        print("  projects: " + (", ".join(p.get("repo") or p["folder"] for p in settings.projects()) or "none filled in"))
    for p in settings.problems():
        print(f"  PROBLEM: {p}")


def cmd_config(a):
    global ROOT, BF, MEM
    if settings.create():
        print("just created, still empty")
    p = run("git", "rev-parse", "--git-dir", ok=True)
    if a.project or not p.returncode or read_json(REGISTRY, {}):
        ROOT = find_root(a.project)
        BF = ROOT / ".bugfix"
        if BF.exists():
            MEM = memory_dir()
            return show_config(config())
    show_config()


def cmd_set(a):
    names = {"work": "work_path", "memory": "memory_path"}
    name = names.get(a.name, a.name)
    if name not in settings.PLACES and name not in settings.PROJECT_ONLY:
        die(f"cannot set {a.name!r}. Tokens are typed into the file by the user. Settings: "
            + ", ".join([*settings.PLACES, *settings.PROJECT_ONLY]))
    try:
        value = json.loads(a.value)
        value = a.value if isinstance(value, dict) else value
    except ValueError:
        value = a.value
    settings.put(name, value, ROOT)
    global MEM
    MEM = memory_dir()
    register(config())
    print(f"{name}: {value}")


def cmd_pr_template(a):
    """Read fresh from the user's path every time, so their latest version is always used."""
    mine = config().get("pr_template")
    path = Path(mine) if mine else BF / "pr-template.md"
    if not path.is_file():
        die(f"the PR template is not at {path}: ask the user for the right path, do not use another one")
    print(f"template: {path}{'' if mine else ' (the user has given no path of their own)'}\n\n{path.read_text('utf-8-sig')}")


def cmd_jira(a):
    try:
        print(connect.redact(connect.issue_text(a.key.upper(), tdir(a.key) / "attachments") if a.key else connect.mine()))
    except connect.ConnectError as e:
        die(f"Jira: {e}")


# ---------------------------------------------------------------- tickets

def tdir(key):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*-\d+", key):
        die(f"{key!r} is not a ticket key like PROJ-123")
    return BF / "tickets" / key.upper()


def load(key):
    return read_json(tdir(key) / "state.json", None) or die(f"{key} is not open: run `open {key}`")


def save(st):
    write_json(tdir(st["key"]) / "state.json", st)


def note(st, text, stage=None):
    if stage:
        st["stage"] = stage
    st["timeline"].append({"at": now(), "stage": st["stage"], "text": " ".join(text.split())})
    touch_tokens(st)
    save(st)
    render(st)


def cmd_open(a):
    config()
    path = tdir(a.key) / "state.json"
    if path.exists():
        st = load(a.key)
        note(st, "Work resumed")
        print(f"resumed {st['key']} at stage `{st['stage']}`; worktree: {st.get('worktree') or 'none yet'}")
    else:
        st = {"key": a.key.upper(), "title": "", "stage": "opened", "opened": now(), "timeline": [],
              "segments": [], "approvals": []}
        note(st, "Ticket opened; starting token count recorded")
        print(f"opened {st['key']}")
    print(f"notes folder: {tdir(a.key)}\nreport: {report_path(st)}")


def cmd_stage(a):
    st = load(a.key)
    seen = [t["stage"] for t in st["timeline"]]
    if a.stage == "fixing" and ("fix-chosen" not in seen or not (tdir(a.key) / "decision.md").exists()):
        die("no fix has been chosen yet: ask the user, write decision.md, then record `fix-chosen`")
    if a.stage in ("bug-caught", "fixing") and not (tdir(a.key) / "red-test.md").exists():
        die("red-test.md is missing: first write a test that fails because of the bug (bug-tester, `catch the bug`)")
    if a.title:
        st["title"] = a.title
    if a.jira_updated:
        st["jira_updated"] = a.jira_updated
    note(st, a.note or a.stage, a.stage)
    print(f"{st['key']}: {a.stage}; report updated: {report_path(st)}")
    if a.stage == "tests-failed":
        most = config().get("max_fix_attempts") or 3
        since = len(seen) - 1 - seen[::-1].index("fix-chosen") if "fix-chosen" in seen else 0
        tries = seen[since:].count("tests-failed") + 1
        print(f"failed attempt {tries} of {most}" + ("" if tries < most else
              ": STOP. Do not fix again; tell the user what was tried and offer to go back to analysis"))


def cmd_status(a):
    print(f"project: {ROOT}\nmemory: {MEM}\n")
    rows = [read_json(p, {}) for p in sorted((BF / "tickets").glob("*/state.json"))]
    if not rows:
        print("no tickets yet")
    for s in rows:
        print(f"{s['key']:<14}{s['stage']:<15}{s.get('branch') or '-'}  {s.get('pr') or ''}  {s['title']}")


def cmd_triage_check(a):
    """Which assigned tickets need triage, so unchanged ones cost nothing."""
    limit, picked = config().get("triage_limit") or 5, 0
    for item in a.items:
        k, _, updated = item.partition("@")
        st = read_json(tdir(k) / "state.json", {})
        if st and st["stage"] not in ("opened", "triaged"):
            say = f"skip (work in progress: {st['stage']})"
        elif st.get("stage") == "triaged" and st.get("jira_updated") == updated:
            say = "skip (unchanged)"
        elif picked >= limit:
            say = "later (over triage_limit)"
        else:
            picked += 1
            say = "TRIAGE (changed in Jira)" if st.get("stage") == "triaged" else "TRIAGE (new)"
        print(f"{k.upper():<14}{say}")


def section(text, title):
    m = re.search(rf"^#+ {re.escape(title)}\s*\n(.*?)(?=^#+ |\Z)", text, re.M | re.S)
    return m[1].strip() if m else ""


def cmd_digest(a):
    """One page over all assigned tickets, taken from their notes."""
    rows, parts, bare = [], [], []
    for k in dict.fromkeys(x.upper() for x in a.keys):
        st = read_json(tdir(k) / "state.json", {})
        p = tdir(k) / "analysis.md"
        if not st or not p.exists():
            bare.append(f"{k} ({st['stage']})" if st else k)
            continue
        text = p.read_text("utf-8")
        link = f"[{k}]({k}.md)"
        rows.append(f"| {link} | {st['title']} | {st['stage']} |")
        parts.append(f"## {k}: {st['title']}\n\n{section(text, 'In the simplest words')}\n\n"
                     f"{section(text, 'Picture')}\n\nFull report: {link}\n")
    md = f"# Your Jira tickets\n\nUpdated {now()}. {a.note or ''}\n"
    if rows:
        md += "\n| Ticket | Title | Stage |\n|---|---|---|\n" + "\n".join(rows) + "\n\n" + "\n".join(parts)
    if bare:
        md += "\nWithout an analysis here: " + ", ".join(bare) + "\n"
    if not a.keys:
        md += "\nNo open tickets are assigned to you.\n"
    path = BF / "reports" / "TODAY.md"
    write(path, md)
    work = config().get("work_path")
    if work:  # there each report sits in its ticket's folder
        path = Path(work) / "TODAY.md"
        write(path, re.sub(r"\]\(([A-Z][A-Z0-9_]*-\d+)\.md\)", r"](\1/\1.md)", md))
    print(path)


# ---------------------------------------------------------------- git steps (all need the user's words)

def approve(st, action, words):
    if not words or len(words.strip()) < 2:
        die("--approved must quote the user's own yes to this step; ask them first")
    st["approvals"].append({"at": now(), "action": action, "words": words})


def slug(text, limit=45):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s if len(s) <= limit else s[:limit].rsplit("-", 1)[0]


def cmd_branch(a):
    cfg, st = config(), load(a.key)
    if st.get("worktree") and Path(st["worktree"]).exists():
        print(f"already there: {st['branch']} in {st['worktree']}")
        return
    approve(st, "sync with base and create branch", a.approved)
    st["title"] = a.title or st["title"] or die("--title is needed for the branch name")
    if git("remote", ok=True) and "origin" in git("remote").split():
        git("fetch", "origin", cfg["base_branch"], env=connect.git_env(origin()))
    ref = base_ref(cfg)
    branch = cfg["branch_prefix"] + "-".join(x for x in (st["key"], slug(st["title"])) if x)
    work = cfg.get("work_path")
    tree = Path(work) / st["key"] / ROOT.name if work else BF / "worktrees" / st["key"]
    if tree.exists() and any(tree.iterdir()):
        die(f"{tree} already exists and is not this ticket's checkout: ask the user what it is")
    git("worktree", "prune")
    if git("rev-parse", "-q", "--verify", f"refs/heads/{branch}", ok=True):
        git("worktree", "add", str(tree), branch)
        st["base_sha"] = git("merge-base", ref, branch)
        print("note: this branch already existed, so it was reused and not moved to the latest base")
    else:
        git("worktree", "add", "--no-track", "-b", branch, str(tree), ref)
        st["base_sha"] = git("rev-parse", ref)
    st.update(branch=branch, worktree=str(tree))
    note(st, f"Synced with {ref} at {st['base_sha'][:10]}; branch {branch} created", "branch-ready")
    print(f"branch: {branch}\nworktree: {tree}\nbased on: {ref} {st['base_sha'][:10]}")


def worktree(st):
    tree = st.get("worktree")
    return tree if tree and Path(tree).exists() else die(f"{st['key']} has no worktree: run `branch` first")


def cmd_changes(a):
    st = load(a.key)
    print(changes_md(st, with_diff=False))


def cmd_commit(a):
    st = load(a.key)
    tree = worktree(st)
    approve(st, "commit", a.approved)
    git("add", "-A", "--", *a.files, cwd=tree)
    # Commit only the approved files, even if something else was already staged.
    git("commit", "-m", Path(a.message_file).read_text("utf-8").strip(), "--", *a.files, cwd=tree)
    sha = git("rev-parse", "--short", "HEAD", cwd=tree)
    note(st, f"Committed {sha}: {git('log', '-1', '--format=%s', cwd=tree)}", "committed")
    left = git("status", "--short", cwd=tree)
    print(f"committed {sha} on {st['branch']}" + (f"\nnot committed:\n{left}" if left else ""))


def cmd_pr(a):
    cfg, st = config(), load(a.key)
    tree = worktree(st)
    if st["branch"] == cfg["base_branch"]:
        die("refusing to push the base branch")
    if git("status", "--short", "--untracked-files=no", cwd=tree):
        die("there are uncommitted changes: commit them first")
    approve(st, "push and open PR", a.approved)
    body = Path(a.body_file).read_text("utf-8")
    git("push", "-u", "origin", st["branch"], cwd=tree, env=connect.git_env(origin()))
    note(st, f"Pushed {st['branch']}")
    url, why = "", "gh is not installed"
    if shutil.which("gh"):
        cmd = ["gh", "pr", "create", "--base", cfg["base_branch"], "--head", st["branch"], "--title", a.title,
               "--body-file", str(Path(a.body_file).resolve())] + (["--draft"] if a.draft else [])
        p = run(*cmd, cwd=tree, ok=True, env=connect.git_env(origin()))
        url, why = (p.stdout.strip().splitlines() or [""])[-1] if not p.returncode else "", p.stderr.strip()
    if not url and connect.load().get("GIT_TOKEN"):
        url, why = connect.github_pr(origin(), cfg.get("github_api"), cfg["base_branch"], st["branch"], a.title, body, a.draft)
    write(tdir(a.key) / "pr.md", f"**{a.title}**\n\n{url or '_Pushed, PR not opened yet._'}\n\n{body}\n")
    if not url:
        note(st, "Branch pushed, PR not opened")
        die(f"branch pushed, but the PR was not opened: {why}\nOpen it with a GitHub connector, then run "
            f"`pr-url {st['key']} <url>`")
    set_pr(st, url)


def set_pr(st, url):
    st["pr"] = url
    note(st, f"PR opened: {url}", "pr-raised")
    print(f"PR: {url}")


def cmd_pr_url(a):
    st = load(a.key)
    p = tdir(a.key) / "pr.md"
    if p.exists():
        write(p, p.read_text("utf-8").replace("_Pushed, PR not opened yet._", a.url))
    set_pr(st, a.url)


def cmd_cleanup(a):
    st = load(a.key)
    approve(st, "remove worktree", a.approved)
    git("worktree", "remove", worktree(st))  # git itself refuses when work is uncommitted
    st["worktree"] = ""
    note(st, "Worktree removed; the branch is kept")
    print("worktree removed, branch kept")


def cmd_merge_check(a):
    """Which raised PRs have been merged. Only reads."""
    cfg, found = config(), 0
    for p in sorted((BF / "tickets").glob("*/state.json")):
        st = read_json(p, {})
        if not st.get("pr") or st["stage"] == "merged":
            continue
        found += 1
        state, sha = connect.pr_state(st["pr"], origin(), cfg.get("github_api"))
        if state == "merged":
            state = "MERGED, and here already" if contains(cfg, sha) else "MERGED, needs a fetch"
        print(f"{st['key']:<14}{state:<28}{st['pr']}")
    if not found:
        print("no raised PRs are waiting to be merged")


def contains(cfg, sha):
    return bool(sha) and run("git", "merge-base", "--is-ancestor", sha, base_ref(cfg), cwd=ROOT, ok=True).returncode == 0


def cmd_merged(a):
    """After a merge: bring main and memory up to date, and share what the tickets taught."""
    cfg = config()
    if not a.no_fetch and not a.approved:
        die("ask the user before fetching and pass their words with --approved, or use --no-fetch")
    ready = []
    for key in a.keys:
        st = load(key)
        state, sha = connect.pr_state(st.get("pr") or "", origin(), cfg.get("github_api"))
        if state != "merged" and not (a.user_says and state.startswith("unknown")):
            print(f"{st['key']}: not updated, its PR is {state}")
        else:
            ready.append((st, sha))
    if not ready:
        return
    if not a.no_fetch:
        git("fetch", "origin", cfg["base_branch"], env=connect.git_env(origin()))
    for st, sha in ready:
        if sha and not contains(cfg, sha):
            print(f"{st['key']}: merged, but not in the local {base_ref(cfg)} yet" + (": it needs a fetch" if a.no_fetch else
                  f". Was it merged into another branch than {cfg['base_branch']}?"))
            continue
        if a.approved:
            approve(st, "fetch base after merge", a.approved)
        lesson = tdir(st["key"]) / "lesson.md"
        if lesson.exists():
            add_lesson(st["key"], lesson.read_text("utf-8"))
        note(st, f"PR merged{' (' + sha[:10] + ')' if sha else ', as the user said'}; main and memory updated", "merged")
        print(f"{st['key']}: merged" + ("" if lesson.exists() else " (no lesson.md in its notes)"))
    cmd_memory_sync(a)


# ---------------------------------------------------------------- one writer at a time

LEASE_MINUTES = 30


def owner():
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or "terminal"


def take_lease():
    """Memory is shared by every ticket, so only one session may write to it. -> None, or why not"""
    MEM.mkdir(parents=True, exist_ok=True)
    path, mine = MEM / "writer.json", json.dumps({"owner": owner(), "at": time.time()})
    for _ in range(2):
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "w") as fh:
                fh.write(mine)
            return None
        except FileExistsError:
            try:
                held = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                held = {"owner": "?", "at": path.stat().st_mtime if path.exists() else 0}
            age = (time.time() - held["at"]) / 60
            if held["owner"] == owner():
                write(path, mine)
                return None
            if age < LEASE_MINUTES:
                return (f"another session is updating the memory (since {age:.0f} min). It can be read now, but do not write "
                        f"to it. Whatever is missing gets picked up by the next `memory-sync`.")
            path.unlink(missing_ok=True)  # that session died without finishing


def drop_lease():
    if read_json(MEM / "writer.json", {}).get("owner") == owner():
        (MEM / "writer.json").unlink(missing_ok=True)


def add_lesson(key, text):
    """Add or replace one ticket's lesson. Short lock, so that closing two tickets at once loses nothing."""
    lock = MEM / "lessons.lock"
    MEM.mkdir(parents=True, exist_ok=True)
    for _ in range(100):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            if time.time() - lock.stat().st_mtime > 30:
                lock.unlink(missing_ok=True)
            time.sleep(0.1)
    else:
        die("lessons.md stayed locked: try again")
    try:
        path = MEM / "lessons.md"
        old = path.read_text("utf-8") if path.exists() else "# Lessons from fixed tickets\n"
        old = re.sub(rf"^## {re.escape(key)}\b.*?(?=^## |\Z)", "", old, flags=re.M | re.S).rstrip()
        body = re.sub(r"^#+ .*\n+", "", text.strip(), count=1)  # its own heading, if any
        write(path, f"{old}\n\n## {key} {load(key)['title']}\n{body.strip()}\n")
    finally:
        lock.unlink(missing_ok=True)


def cmd_memory_done(a):
    busy = take_lease()
    if busy:
        die(busy)
    memory_check()
    drop_lease()
    print("memory released for other sessions")


# ---------------------------------------------------------------- project memory

SKIP_DIR = re.compile(r"(^|/)(node_modules|vendor|dist|build|out|target|\.next|coverage|__pycache__|Pods|\.idea|\.vscode)/")
SKIP_EXT = re.compile(r"(\.(png|jpe?g|gif|ico|webp|svg|pdf|zip|gz|jar|class|so|dll|exe|woff2?|ttf|eot|otf|mp[34]|mov|wav"
                      r"|lock|map|snap|pyc|bin|psd)|\.min\.(js|css)|-lock\.(json|yaml)|go\.sum|\.DS_Store)$", re.I)
SYMBOL = re.compile(
    r"^\s*(?:export\s+|default\s+|public\s+|private\s+|protected\s+|internal\s+|static\s+|final\s+|abstract\s+|async\s+"
    r"|open\s+|override\s+|suspend\s+|data\s+|sealed\s+|pub(?:\([^)]*\))?\s+|partial\s+)*"
    r"(?:(?:class|interface|enum|struct|trait|object|protocol|def|func|fun|fn|function\*?|module|type)\s+(?:\([^)]*\)\s*)?"
    r"(?:self\.)?(?P<a>[A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+(?P<b>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function|\([^)]*\)\s*(?::[^=]+)?=>|[\w$]+\s*=>)"
    r"|(?:[\w<>\[\],.?]+\s+)+(?P<c>[A-Za-z_]\w*)\s*\([^;=]*\)\s*(?:throws\s+[\w,\s.]+)?\{)", re.M)
NOT_SYMBOL = {"if", "for", "while", "switch", "catch", "return", "else", "new", "function", "constructor", "of"}
ENTRY = re.compile(r"^- `(?P<path>[^`]+)` — (?P<desc>.*?)(?: \| symbols: (?P<sym>.*))?$")
TODO, RECHECK = "(not described yet)", "[recheck"  # full form: [recheck since <commit>]
STAMP = re.compile(r"\s*@([0-9a-f]{7,12})$")  # the commit a description was last checked against
MOD_TABLE = re.compile(r"<!-- modules:start -->.*?<!-- modules:end -->", re.S)


def symbols(text):
    names = []
    for m in SYMBOL.finditer(text[:400_000]):
        n = m.group("a") or m.group("b") or m.group("c")
        if n not in NOT_SYMBOL and n not in names:
            names.append(n)
    return names


def short(names, limit=25):
    return ", ".join(names[:limit]) + (f", +{len(names) - limit} more" if len(names) > limit else "")


def blobs(ref, paths):
    """Read many files at one commit in a single git process."""
    p = subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    for path in paths:
        p.stdin.write(f"{ref}:{path}\n".encode())
        p.stdin.flush()
        head = p.stdout.readline().decode(errors="replace").split()
        if len(head) != 3 or not head[2].isdigit():
            yield path, ""
            continue
        data = p.stdout.read(int(head[2]))
        p.stdout.read(1)
        yield path, "" if head[1] != "blob" or b"\0" in data[:4000] else data.decode("utf-8", "replace")
    p.stdin.close()
    p.wait()


def tracked(ref):
    # -z: paths may hold any character except NUL
    return [f for f in git("ls-tree", "-r", "-z", "--name-only", ref).split("\0")
            if f and "\n" not in f and "`" not in f and not SKIP_DIR.search(f) and not SKIP_EXT.search(f)]


def split_modules(files, prefix="", limit=80):
    """Directory prefixes that each cover at most ~limit files, so one note stays small enough to read."""
    here = [f for f in files if f.startswith(prefix)]
    subs = sorted({f[len(prefix):].split("/", 1)[0] + "/" for f in here if "/" in f[len(prefix):]})
    if (prefix and len(here) <= limit) or not subs:
        return [prefix]
    out = [prefix] if any("/" not in f[len(prefix):] for f in here) else []
    for s in subs:
        out += split_modules(here, prefix + s, limit)
    return out


def module_file(prefix):
    return MEM / "modules" / ((prefix.strip("/").replace("/", "__") or "_root") + ".md")


def parse_module(path):
    """-> (text above the file list, {path: (desc, symbols)})"""
    if not path.exists():
        return None, {}
    head, _, listing = path.read_text("utf-8").partition("## Files\n")
    entries = {}
    for line in listing.splitlines():
        m = ENTRY.match(line)
        if m:
            entries[m["path"]] = (m["desc"], m["sym"] or "")
    return head.rstrip(), entries


def cmd_memory_sync(a):
    busy = take_lease()
    if busy:
        print(f"BUSY: {busy}")
        return
    if sync_memory(config()):
        print("\nYou are the only writer now. Describe what is listed, then run `memory-done`.")
    else:
        drop_lease()


def sync_memory(cfg):
    """-> True if something is left to describe"""
    state = read_json(MEM / "state.json", {})
    ref = base_ref(cfg)
    sha, last = git("rev-parse", ref), state.get("sha")
    files = tracked(sha)
    known = {}
    heads = {}
    for p in (MEM / "modules").glob("*.md"):
        heads[p], entries = parse_module(p)
        known.update(entries)
    if last and not git("cat-file", "-t", last, ok=True):
        last = None  # history was rewritten: compare everything again
    if last == sha and set(files) == set(known) and (MEM / "graph.json").exists():
        print(f"memory is already at {ref} {sha[:10]}")
        return memory_check()
    if last:
        stamp(last)  # before anything moves: what was checked, was checked against the previous commit
        for p in (MEM / "modules").glob("*.md"):
            heads[p], entries = parse_module(p)
            known.update(entries)
    changed = set(git("diff", "--name-only", "--no-renames", "-z", last, sha).split("\0")) if last else set(files)
    stale = [f for f in files if f in changed or f not in known]
    prefixes = state.get("modules") or split_modules(files)
    for f in files:  # a new top-level folder gets its own note
        if "/" in f and not any(p and f.startswith(p) for p in prefixes) and not (prefixes == [""]):
            prefixes.append(f.split("/", 1)[0] + "/")
    # Links depend on every file, so the graph is rebuilt whole; it takes seconds and no tokens.
    texts = dict(blobs(sha, files))
    defs = {f: symbols(t) for f, t in texts.items() if graph.CODE.search(f)}
    links = graph.build(texts, defs)
    fresh = {}
    for path in stale:
        desc = known.get(path, (TODO, ""))[0]
        if path in known and desc != TODO and RECHECK not in desc:
            old = STAMP.search(desc)
            desc = STAMP.sub("", desc) + f" {RECHECK} since {old[1] if old else (last or sha)[:7]}]"
        fresh[path] = (desc, short(defs.get(path, [])))
    removed = sorted(set(known) - set(files))
    groups = {p: [] for p in prefixes}
    for f in files:
        home = max((p for p in prefixes if f.startswith(p)), key=len, default="")
        groups.setdefault(home, []).append(f)
    write(MEM / "graph.json", json.dumps({"sha": sha, "defs": defs, "uses": links}, ensure_ascii=False))
    where = {f: g for g, members in groups.items() for f in members}
    write(MEM / "graph.md", graph.picture(links, where.get))
    rows = []
    for prefix, members in sorted(groups.items()):
        path = module_file(prefix)
        if not members:
            path.unlink(missing_ok=True)
            continue
        head = heads.get(path) or f"# {prefix or '(repo root)'}\n\n{TODO}"
        lines = []
        for f in members:
            d, s = fresh.get(f) or known[f]
            lines.append(f"- `{f}` — {d}" + (f" | symbols: {s}" if s else ""))
        write(path, f"{head}\n\n## Files\n" + "\n".join(lines) + "\n")
        rows.append(f"| `{prefix or '/'}` | {len(members)} | [notes](modules/{path.name}) |")
    index = MEM / "INDEX.md"
    text = index.read_text("utf-8") if index.exists() else (PLUGIN / "assets/memory-index.md").read_text("utf-8")
    table = "<!-- modules:start -->\n| Folder | Files | Notes |\n|---|---|---|\n" + "\n".join(rows) + "\n<!-- modules:end -->"
    write(index, MOD_TABLE.sub(lambda _: table, text) if MOD_TABLE.search(text) else text + "\n\n" + table + "\n")
    if not (MEM / "lessons.md").exists():
        write(MEM / "lessons.md", "# Lessons from fixed tickets\n")
    write_json(MEM / "state.json", {"sha": sha, "ref": ref, "synced": now(), "modules": sorted(g for g in groups if groups[g])})
    if last:
        print(f"synced {last[:10]} -> {sha[:10]} ({ref})\nnew commits:")
        print(git("log", "--oneline", "-30", f"{last}..{sha}") or "  (none)")
        print(f"\nchanged or new files ({len(stale)}):\n" + "\n".join(f"  {f}" for f in stale[:200]))
        if removed:
            print(f"removed ({len(removed)}):\n" + "\n".join(f"  {f}" for f in removed[:100]))
    else:
        print(f"memory built at {sha[:10]} ({ref}): {len(files)} files in {len(rows)} module notes")
    return memory_check()


def cmd_graph(a):
    data = read_json(MEM / "graph.json", None) or die("no graph yet: run `memory-sync`")
    print(f"as of {data['sha'][:10]} on the base branch; dynamic calls are not visible here")
    print(graph.describe(data["uses"], data["defs"], a.query, a.depth))


def stamp(sha):
    """Give each finished description the commit it was checked against."""
    for p in (MEM / "modules").glob("*.md"):
        lines, touched = p.read_text("utf-8").splitlines(), False
        for i, line in enumerate(lines):
            m = ENTRY.match(line)
            if m and TODO not in m["desc"] and RECHECK not in m["desc"] and not STAMP.search(m["desc"]):
                lines[i] = f"- `{m['path']}` — {m['desc'].rstrip()} @{sha[:7]}" + (f" | symbols: {m['sym']}" if m["sym"] else "")
                touched = True
        if touched:
            write(p, "\n".join(lines) + "\n")


def memory_check():
    if read_json(MEM / "writer.json", {}).get("owner") == owner():
        stamp(read_json(MEM / "state.json", {}).get("sha") or git("rev-parse", "HEAD"))
    todo, recheck, total = Counter(), Counter(), 0
    heads = []
    for p in sorted((MEM / "modules").glob("*.md")):
        head, entries = parse_module(p)
        if TODO in head:
            heads.append(p.name)
        for d, _ in entries.values():
            total += 1
            todo[p.name] += TODO in d
            recheck[p.name] += RECHECK in d
    print(f"\nmemory: {MEM}\n{total} files known, {sum(todo.values())} not described, {sum(recheck.values())} to recheck")
    for name in sorted(set(todo) | set(heads)):
        if todo[name] or recheck[name] or name in heads:
            print(f"  modules/{name}: {todo[name]} to describe, {recheck[name]} to recheck"
                  + (", no summary" if name in heads else ""))
    if TODO in (MEM / "INDEX.md").read_text("utf-8"):
        print("  INDEX.md still has sections to fill in")
        return True
    return bool(heads or sum(todo.values()) or sum(recheck.values()))


def cmd_memory_check(a):
    memory_check() if (MEM / "INDEX.md").exists() else print("no memory yet: run `memory-sync`")


# ---------------------------------------------------------------- tokens and conversation

KINDS = [("input", "input_tokens"), ("cache write", "cache_creation_input_tokens"),
         ("cache read", "cache_read_input_tokens"), ("output", "output_tokens")]


def projects_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def transcript(session):
    hits = list(projects_dir().glob(f"*/{session}.jsonl")) if session else []
    return hits[0] if hits else None


def events(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except ValueError:
                pass  # the last line may still be being written


def usage(path):
    seen = {}  # one reply is stored as several lines that repeat the same usage
    for e in events(path):
        m = e.get("message")
        if e.get("type") == "assistant" and isinstance(m, dict) and m.get("usage"):
            u = m["usage"]
            seen[m.get("id") or e.get("uuid")] = [u.get(k) or 0 for _, k in KINDS]
    return [sum(v[i] for v in seen.values()) for i in range(4)]


def add(a, b, sign=1):
    return [x + sign * y for x, y in zip(a, b)]


def session_usage(path):
    """-> (everything, {ticket key: tokens of the agents started with `TICKET: <key>`})"""
    total, per = usage(path), {}
    for f in (path.parent / path.stem / "subagents").rglob("agent-*.jsonl"):
        u = usage(f)
        total = add(total, u)
        first = next(iter(events(f)), {})
        text = json.dumps((first.get("message") or {}).get("content") or "")
        m = re.search(r"TICKET:\s*([A-Za-z][A-Za-z0-9_]*-\d+)", text)
        if m:
            k = m[1].upper()
            per[k] = add(per.get(k, [0] * 4), u)
    return total, per


def touch_tokens(st):
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    path = transcript(sid)
    if not path:
        return
    total, per = session_usage(path)
    seg = st["segments"][-1] if st["segments"] and st["segments"][-1]["session"] == sid else None
    if not seg:
        seg = {"session": sid, "from": now(), "start": total, "start_agents": per.get(st["key"], [0] * 4)}
        st["segments"].append(seg)
    seg.update(end=total, to=now(), agents=add(per.get(st["key"], [0] * 4), seg["start_agents"], -1),
               all_agents=[sum(v) for v in zip(*per.values())] if per else [0] * 4)
    convo = conversation(path, seg["from"])
    if convo:  # kept as a file, because the session's own log may be gone later
        write(tdir(st["key"]) / f"conversation-{len(st['segments'])}.md", convo)


def content_text(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def clean(text):
    cmd = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if cmd:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        return f"{cmd[1].strip()} {args[1].strip() if args else ''}".strip()
    text = re.sub(r"<(system-reminder|task-notification|local-command-\w+)>.*?</\1>", "", text, flags=re.S)
    return text.strip()


def conversation(path, since):
    items, asked = [], {}
    for e in events(path):
        at, kind, m = e.get("timestamp", ""), e.get("type"), e.get("message") or {}
        if e.get("isSidechain") or e.get("isMeta"):
            continue
        if kind == "attachment" and (e.get("attachment") or {}).get("type") == "queued_command":
            text = clean(content_text(e["attachment"].get("prompt")))
            if text:
                items.append((at, "User", text))
        elif kind == "user":
            for b in m.get("content") if isinstance(m.get("content"), list) else []:
                if b.get("type") == "tool_result" and b.get("tool_use_id") in asked:
                    items.append((at, "User", content_text(b.get("content"))))
            text = clean(content_text(m.get("content")))
            if text:
                items.append((at, "User", text))
        elif kind == "assistant":
            for b in m.get("content") or []:
                if b.get("type") == "text" and b["text"].strip():
                    items.append((at, "Claude", b["text"].strip()))
                elif b.get("type") == "tool_use" and b.get("name") == "AskUserQuestion":
                    asked[b["id"]] = 1
                    for q in b["input"].get("questions") or []:
                        opts = "\n".join(f"- {o.get('label')}: {o.get('description', '')}" for o in q.get("options") or [])
                        items.append((at, "Claude asked", f"{q.get('question')}\n{opts}"))
                elif b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"):
                    items.append((at, "Claude", f"_Started an agent: {b['input'].get('description', '')}_"))
    # Begin with the user's message that led to this ticket, which came just before it was opened.
    start = max((i for i, x in enumerate(items) if x[1] == "User" and x[0][:19] <= since[:19]), default=0)
    return "\n\n".join(f"**{who}** ({at[:16].replace('T', ' ')} UTC)\n\n{text}" for at, who, text in items[start:])


def tokens_md(st):
    if not st["segments"]:
        return "_Token usage could not be read: this session's log was not found._"
    out = []
    grand = [0] * 4
    for n, s in enumerate(st["segments"], 1):
        used = add(s["end"], s["start"], -1)
        sharing = 1 + sum(any(x["session"] == s["session"] for x in o.get("segments", []))
                          for o in (read_json(p, {}) for p in (BF / "tickets").glob("*/state.json"))
                          if o.get("key") != st["key"])
        if len(st["segments"]) > 1:
            out.append(f"### Session {n}")
        rows = [f"| {k} | {s['start'][i]:,} | {s['end'][i]:,} | {used[i]:,} |" for i, (k, _) in enumerate(KINDS)]
        out.append("| Tokens | At start | At end | Used |\n|---|--:|--:|--:|\n" + "\n".join(rows)
                   + f"\n| **total** | **{sum(s['start']):,}** | **{sum(s['end']):,}** | **{sum(used):,}** |")
        if sharing > 1:
            shared = [max(0, x) for x in add(used, s["all_agents"], -1)]
            mine = add(s["agents"], [x // sharing for x in shared])
            out.append(f"The session was shared by {sharing} tickets, so the table covers all of them. This ticket's own "
                       f"agents used {sum(s['agents']):,}; with an equal share of the rest, the estimate for this "
                       f"ticket is **{sum(mine):,}**.")
            used = mine
        grand = add(grand, used)
    if len(st["segments"]) > 1:
        out.append(f"All sessions together: **{sum(grand):,}** tokens.")
    out.append("Cache reads are old context being read again. They make up most of the total but cost far less than "
               "the other kinds. Counted up to the last update of this file.")
    return "\n\n".join(out)


# ---------------------------------------------------------------- report

def report_path(st):
    return BF / "reports" / f"{st['key']}.md"


def changes_md(st, with_diff=True):
    tree = st.get("worktree")
    if not tree or not Path(tree).exists():
        kept = tdir(st["key"]) / "diff.md"
        return kept.read_text("utf-8") if kept.exists() else ""
    diff = git("diff", "-U0", "--no-color", "--no-ext-diff", st["base_sha"], cwd=tree)
    rows, cur = [], None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            cur = {"file": line.rsplit(" b/", 1)[-1], "lines": [], "add": 0, "del": 0, "body": False}
            rows.append(cur)
        elif line.startswith("@@"):
            cur["body"] = True
            start, _, n = re.search(r"\+(\d+)(,(\d+))?", line).groups()
            n = int(n) if n is not None else 1
            cur["lines"].append(f"{start}-{int(start) + n - 1}" if n > 1 else start if n else f"{start} (removed)")
        elif cur and cur["body"] and line[:1] in "+-":
            cur["add" if line[0] == "+" else "del"] += 1
    for f in filter(None, git("ls-files", "--others", "--exclude-standard", "-z", cwd=tree).split("\0")):
        try:
            n = len((Path(tree) / f).read_text("utf-8").splitlines())
        except (UnicodeDecodeError, OSError):
            n = 0
        rows.append({"file": f + " (new, untracked)", "lines": [f"1-{n}"], "add": n, "del": 0})
    if not rows:
        return "_No code changes._"
    md = "| File | Lines now | Added | Removed |\n|---|---|--:|--:|\n" + "\n".join(
        f"| `{r['file']}` | {', '.join(r['lines']) or '-'} | {r['add']} | {r['del']} |" for r in rows)
    if with_diff:
        full = git("diff", "--no-color", "--no-ext-diff", st["base_sha"], cwd=tree).splitlines()
        cut = f"\n... {len(full) - 600} more lines" if len(full) > 600 else ""
        fence = "`" * 5
        if full:
            md += f"\n\n<details><summary>Full diff</summary>\n\n{fence}diff\n" + "\n".join(full[:600]) + cut + f"\n{fence}\n\n</details>"
        write(tdir(st["key"]) / "diff.md", md)
    return md


def demote(text, least=3):
    """Push headings below the report's own, leaving code blocks alone."""
    out, fence = [], None
    for line in text.strip().splitlines():
        m = re.match(r"\s*(`{3,}|~{3,})", line)
        if m:
            fence = m[1] if not fence else None if m[1].startswith(fence) else fence
        elif not fence and re.match(r"#{1,2}\s", line):
            line = "#" * least + " " + line.lstrip("#").strip()
        out.append(line)
    return "\n".join(out)


def render(st):
    d = tdir(st["key"])

    def part(name):
        p = d / f"{name}.md"
        return demote(p.read_text("utf-8")) if p.exists() else ""

    convo = "\n\n---\n\n".join(demote(p.read_text("utf-8"), 4) for p in
                               sorted(d.glob("conversation-*.md"), key=lambda p: int(p.stem.split("-")[1])))
    sections = [
        ("Ticket", part("ticket")),
        ("What is wrong and how it can be fixed", part("analysis")),
        ("Chosen fix and why", part("decision")),
        ("Test that caught the bug, before the fix", part("red-test")),
        ("Code changes", "\n\n".join(filter(None, [part("changes"), changes_md(st)]))),
        ("Tests", part("tests")),
        ("Independent review", part("review")),
        ("Pull request", part("pr")),
        ("Token usage", tokens_md(st)),
        ("Your approvals", "\n".join(f"- {a['at']} {a['action']}: \"{a['words']}\"" for a in st["approvals"])),
        ("Timeline", "\n".join(f"- {t['at']} `{t['stage']}` {t['text']}" for t in st["timeline"])),
        ("Conversation", convo),
    ]
    top = (f"# {st['key']}: {st['title'] or '(title not read yet)'}\n\n"
           f"| Status | Branch | PR | Updated |\n|---|---|---|---|\n"
           f"| {st['stage']} | {st.get('branch') or '-'} | {st.get('pr') or '-'} | {now()} |\n")
    text = top + "".join(f"\n## {h}\n\n{b or '_Not done yet._'}\n" for h, b in sections)
    write(report_path(st), text)
    work = config().get("work_path")
    if work:  # a copy next to the ticket's code, so its folder holds everything
        write(Path(work) / st["key"] / f"{st['key']}.md", text)


def cmd_render(a):
    st = load(a.key)
    touch_tokens(st)
    save(st)
    render(st)
    print(report_path(st))


def main():
    global ROOT, BF, MEM
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", help="project name, when it cannot be told from the current folder")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_cmd(name, fn, help, *args):
        p = sub.add_parser(name, help=help)
        for flags, kw in args:
            p.add_argument(*flags, **kw)
        p.set_defaults(fn=fn)

    key = (["key"], {})
    yes = (["--approved"], {"required": True, "help": "the user's own words agreeing to this step"})
    own = [(["--base"], {"help": "main branch, if not detected"}),
           (["--pr-template"], {"help": "path of the user's PR template"}),
           (["--memory-path"], {"help": "folder that keeps the project memory and graph, in a subfolder per project"}),
           (["--python"], {"help": "the project's virtual environment, or its python program"}),
           (["--work-path"], {"help": "folder that gets one folder per ticket"})]
    add_cmd("config", cmd_config, "create the settings file if missing, and show it with the tokens hidden")
    add_cmd("set", cmd_set, "change one setting in the settings file", (["name"], {}), (["value"], {}))
    add_cmd("setup", cmd_setup, "GIT: get the project named in the settings, cloning it if needed", *own,
            (["--name"], {"help": "which project, if the settings hold several"}),
            (["--repo"], {"help": "git address, if it is not in the settings; without a token in it"}),
            (["--approved"], {"default": "", "help": "the user's own words agreeing to clone"}))
    add_cmd("init", cmd_init, "set up the current repo, or change its paths", *own)
    add_cmd("jira", cmd_jira, "read a ticket with the Jira token; without a key, list the user's open tickets",
            (["key"], {"nargs": "?"}))
    add_cmd("pr-template", cmd_pr_template, "print the PR template to fill in")
    add_cmd("status", cmd_status, "all tickets and their stage")
    add_cmd("open", cmd_open, "start or resume a ticket, and record the token count", key)
    add_cmd("stage", cmd_stage, "record progress and refresh the report", key, (["stage"], {"choices": STAGES}),
            (["note"], {"nargs": "?"}), (["--title"], {}),
            (["--jira-updated"], {"help": "the ticket's `updated` time in Jira"}))
    add_cmd("render", cmd_render, "refresh the report file", key)
    add_cmd("triage-check", cmd_triage_check, "which assigned tickets need triage",
            (["items"], {"nargs": "+", "metavar": "KEY@UPDATED"}))
    add_cmd("digest", cmd_digest, "write reports/TODAY.md over the assigned tickets", (["keys"], {"nargs": "*"}),
            (["--note"], {}))
    add_cmd("branch", cmd_branch, "GIT: fetch the base branch, create the ticket's branch and worktree", key,
            (["--title"], {}), yes)
    add_cmd("changes", cmd_changes, "files and lines changed so far", key)
    add_cmd("commit", cmd_commit, "GIT: commit the named files", key, (["--message-file"], {"required": True}),
            (["--files"], {"nargs": "+", "required": True}), yes)
    add_cmd("pr", cmd_pr, "GIT: push the branch and open the PR", key, (["--title"], {"required": True}),
            (["--body-file"], {"required": True}), (["--draft"], {"action": "store_true"}), yes)
    add_cmd("pr-url", cmd_pr_url, "record a PR that was opened another way", key, (["url"], {}))
    add_cmd("merge-check", cmd_merge_check, "which raised PRs have been merged (reads only)")
    add_cmd("merged", cmd_merged, "GIT: after a merge, fetch the base branch and update memory and lessons",
            (["keys"], {"nargs": "+"}), (["--approved"], {"help": "the user's own words agreeing to the fetch"}),
            (["--no-fetch"], {"action": "store_true", "help": "use what was fetched already"}),
            (["--user-says"], {"action": "store_true", "help": "the user said it is merged and it cannot be checked"}))
    add_cmd("cleanup", cmd_cleanup, "GIT: remove the ticket's worktree, keep its branch", key, yes)
    add_cmd("memory-sync", cmd_memory_sync, "bring project memory up to the base branch")
    add_cmd("memory-done", cmd_memory_done, "finish writing to memory, so that other sessions may")
    add_cmd("memory-check", cmd_memory_check, "what in memory still needs a description")
    add_cmd("graph", cmd_graph, "what a file or name depends on, what uses it, and which tests reach it",
            (["query"], {"help": "file path, function or class name"}), (["--depth"], {"type": int, "default": 2}))
    args = ap.parse_args()
    if args.cmd not in ("setup", "config"):
        ROOT = find_root(args.project)
        BF = ROOT / ".bugfix"
        if args.cmd != "init":
            MEM = memory_dir()
            if BF.exists():
                register(config())
    args.fn(args)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        main()
        sys.stdout.flush()
    except BrokenPipeError:  # the reader stopped early, for example `| head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
