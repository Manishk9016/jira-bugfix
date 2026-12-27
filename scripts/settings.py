"""The user's one settings file: ~/.jira-bugfix/config.json

It holds tokens, so it is readable by the user only, is never printed as it is, and is the
one file that must not go through the redacting writer.
"""
import json
import os
import re
import sys
from pathlib import Path

HOME = Path(os.environ.get("JIRA_BUGFIX_HOME") or Path.home() / ".jira-bugfix")
FILE = HOME / "config.json"
EXAMPLE = Path(__file__).resolve().parent.parent / "assets/config.example.json"
OLD_TOKENS = HOME / "credentials.env"  # used by the first version

# name used in the code -> where it is in the file
PLACES = {
    "work_path": ("paths", "work"), "memory_path": ("paths", "memory"), "pr_template": ("paths", "pr_template"),
    "python": ("paths", "python"), "github_api": ("git", "github_api"), "jira_servers": ("options", "jira_servers"),
    **{k: ("options", k) for k in ("report_language", "branch_prefix", "max_fix_attempts", "triage_limit",
                                   "triage_fetch", "triage_max_usd")},
}
PROJECT_ONLY = ("base_branch", "setup_command", "test_command")
DEFAULTS = {"branch_prefix": "fix/", "max_fix_attempts": 3, "triage_limit": 5, "triage_fetch": False}
TOKENS = {"JIRA_URL": ("jira", "url"), "JIRA_EMAIL": ("jira", "email"), "JIRA_TOKEN": ("jira", "token"),
          "GIT_TOKEN": ("git", "token"), "GIT_USER": ("git", "user")}


def read():
    if not FILE.exists():
        return {}
    text = FILE.read_text("utf-8-sig")
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
        why = "it must start with { and end with }"
    except ValueError as e:
        # Say where, but never show the line: it may hold a token.
        why = f"line {getattr(e, 'lineno', '?')}: {getattr(e, 'msg', e)}"
        if "escape" in why:
            why += ". In Windows paths write / instead of \\"
        elif "delimiter" in why or "property name" in why or "Expecting value" in why:
            why += ". Often a comma is missing on the line above, or there is one too many before } or ]"
    sys.exit(f"error: {FILE} is not valid JSON, {why}")


def _save(data):
    tmp = FILE.with_name("config.json.tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(FILE)


def create():
    """-> True if the file was new"""
    if FILE.exists():
        return False
    HOME.mkdir(parents=True, exist_ok=True)
    _save(json.loads(EXAMPLE.read_text("utf-8")))
    return True


def tokens():
    data, values = read(), {}
    if OLD_TOKENS.exists():
        for line in OLD_TOKENS.read_text("utf-8-sig").splitlines():
            m = re.match(r"\s*([A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m and m[1] in TOKENS:
                values[m[1]] = m[2].strip("\"'")
    for name, (part, key) in TOKENS.items():
        value = os.environ.get(name) or (data.get(part) or {}).get(key)
        if value:
            values[name] = str(value).strip()
    return {k: v for k, v in values.items() if v}


def repo_name(address):
    return re.sub(r"\.git$", "", address.rstrip("/").replace("\\", "/")).split("/")[-1].split(":")[-1]


def full(path):
    p = Path(str(path)).expanduser()
    return (p if p.is_absolute() else Path.home() / p).resolve()


def projects(data=None):
    """The filled-in project blocks."""
    data = read() if data is None else data
    return [p for p in data.get("projects") or [] if isinstance(p, dict) and (p.get("repo") or p.get("folder"))]


def _mine(p, root):
    return full(p["folder"]) == root if p.get("folder") else repo_name(p["repo"]) == root.name


def for_project(root, older):
    """Everything that applies to one project. Its own block wins over the general settings."""
    data = read()
    own = next((p for p in projects(data) if _mine(p, root)), {})
    cfg = {**dict.fromkeys([*PLACES, *PROJECT_ONLY], ""), **DEFAULTS}
    cfg.update({k: v for k, v in older.items() if k in cfg and v not in ("", None)})
    for name, (part, key) in PLACES.items():
        for source in (data.get(part) or {}, own):
            if source.get(key) not in ("", None):
                cfg[name] = source[key]
    cfg.update({k: own[k] for k in PROJECT_ONLY if own.get(k)})
    for k in ("work_path", "memory_path", "pr_template"):
        cfg[k] = str(full(cfg[k])) if cfg[k] else ""
    return cfg


def put(name, value, root=None):
    """Change one setting, leaving the rest of the user's file as it is."""
    create()
    data = read()
    own = next((p for p in projects(data) if root and _mine(p, root)), None)
    part, key = PLACES.get(name, (None, name))
    if name in PROJECT_ONLY or (own and own.get(key) not in ("", None)):
        if own is None:
            own = {"folder": str(root)}
            data["projects"] = projects(data) + [own]
        own[key] = value
    else:
        data.setdefault(part, {})[key] = value
    _save(data)


def find_python(value):
    """A virtual environment's folder, or a python program -> the program, or None"""
    p = Path(str(value)).expanduser()
    p = p if p.is_absolute() else Path.home() / p
    for c in (p, p / "bin/python", p / "Scripts/python.exe", p / "python.exe"):
        if c.is_file():
            return str(c)  # not resolved: following the link would leave the environment
    return None


def problems():
    """What looks wrong in the file, in words the user can act on."""
    data, out = read(), []
    known = {"jira": {"url", "email", "token"}, "git": {"token", "user", "github_api"},
             "paths": {"work", "memory", "pr_template", "python"},
             "options": {k for p, k in PLACES.values() if p == "options"}}
    for part, value in data.items():
        if part not in known and part not in ("projects", "_help"):
            out.append(f"\"{part}\" is not a known section")
        for key in value if part in known and isinstance(value, dict) else ():
            if key not in known[part] and key != "_help":
                out.append(f"\"{key}\" in \"{part}\" is not a known setting")
    allowed = known["paths"] | known["options"] | set(PROJECT_ONLY) | {"repo", "folder", "github_api", "_help"}
    for p in data.get("projects") or []:
        out += [f"\"{k}\" in a project is not a known setting" for k in p if k not in allowed]
        if "@" in str(p.get("repo") or "").split("//")[-1].split("/")[0] and str(p["repo"]).startswith("http"):
            out.append("a repo address contains a user name or token: remove it, the token belongs under \"git\"")
        if p.get("folder") and not full(p["folder"]).is_dir():
            out.append(f"no folder at {full(p['folder'])}")
    paths = [data.get("paths") or {}, *projects(data)]
    out += [f"no PR template at {full(p['pr_template'])}" for p in paths
            if p.get("pr_template") and not full(p["pr_template"]).is_file()]
    out += [f"no python found at {p['python']}" for p in paths if p.get("python") and not find_python(p["python"])]
    return out
