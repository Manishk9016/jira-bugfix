"""Talking to Jira and Git hosts with the user's tokens.

Tokens come from the settings file (or from environment variables such as GIT_TOKEN, which
win). They are never printed, never put on a command line, and are blanked out of
everything this plugin writes.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

import settings

load = settings.tokens


def redact(text):
    have = load()
    for name in ("JIRA_TOKEN", "GIT_TOKEN"):
        if len(have.get(name, "")) >= 6:
            text = text.replace(have[name], "[hidden token]")
    return text


# ---------------------------------------------------------------- git

def git_env(remote):
    """Environment that lets git and gh use GIT_TOKEN for this remote's host only."""
    env, token = dict(os.environ), load().get("GIT_TOKEN")
    u = urllib.parse.urlsplit(remote or "")
    safe = u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1"))
    if not token or not safe or not u.hostname:
        return env
    host = u.hostname
    user = load().get("GIT_USER") or ("oauth2" if "gitlab" in host else "x-token-auth" if "bitbucket" in host
                                      else "x-access-token")
    where = f"credential.{u.scheme}://{host}{':' + str(u.port) if u.port else ''}.helper"
    helper = '!f() { test "$1" = get && echo "username=$BF_GIT_USER" && echo "password=$BF_GIT_TOKEN"; }; f'
    n = int(env.get("GIT_CONFIG_COUNT") or 0)
    env.update({"GIT_CONFIG_COUNT": str(n + 2), f"GIT_CONFIG_KEY_{n}": where, f"GIT_CONFIG_VALUE_{n}": "",
                f"GIT_CONFIG_KEY_{n + 1}": where, f"GIT_CONFIG_VALUE_{n + 1}": helper,
                "BF_GIT_USER": user, "BF_GIT_TOKEN": token, "GIT_TERMINAL_PROMPT": "0"})
    if host == "github.com":
        env["GH_TOKEN"] = token
    elif "gitlab" not in host and "bitbucket" not in host:
        env.update(GH_ENTERPRISE_TOKEN=token, GH_HOST=host)
    return env


def github_pr(remote, api, base, head, title, body, draft):
    """Open a PR without the gh program. -> (url, why it failed)"""
    token, u = load().get("GIT_TOKEN"), urllib.parse.urlsplit(remote or "")
    if not token:
        return "", "GIT_TOKEN is not set"
    if not api:
        if u.hostname != "github.com":
            return "", f"{u.hostname or 'this remote'} is not github.com (for GitHub Enterprise set `github_api` in the settings)"
        api = "https://api.github.com"
    repo = re.sub(r"\.git$", "", u.path.strip("/"))
    try:
        data = _call(f"{api.rstrip('/')}/repos/{repo}/pulls", {"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json"},
                     {"title": title, "head": head, "base": base, "body": body, "draft": draft})
        return json.loads(data)["html_url"], ""
    except ConnectError as e:
        return "", str(e)


def pr_state(url, remote, api):
    """-> ("merged" | "open" | "closed without merging" | "unknown: why", merge commit)"""
    m = re.search(r"/pull/(\d+)", url)
    if not m:
        return "unknown: no GitHub PR link is recorded", ""
    u, why = urllib.parse.urlsplit(remote or ""), "GIT_TOKEN is not set"
    if load().get("GIT_TOKEN") and (api or u.hostname == "github.com"):
        repo = re.sub(r"\.git$", "", u.path.strip("/"))
        try:
            d = json.loads(_call(f"{(api or 'https://api.github.com').rstrip('/')}/repos/{repo}/pulls/{m[1]}",
                                 {"Authorization": f"Bearer {load()['GIT_TOKEN']}", "Accept": "application/vnd.github+json"}))
            return ("merged", d.get("merge_commit_sha") or "") if d.get("merged") else \
                ("open" if d.get("state") == "open" else "closed without merging", "")
        except ConnectError as e:
            why = str(e)
    if shutil.which("gh"):
        p = subprocess.run(["gh", "pr", "view", url, "--json", "state,mergeCommit"], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, env=git_env(remote))
        if not p.returncode:
            d = json.loads(p.stdout)
            return {"MERGED": "merged", "OPEN": "open"}.get(d["state"], "closed without merging"), \
                (d.get("mergeCommit") or {}).get("oid", "")
        why = p.stderr.strip()[:200]
    return f"unknown: {why}", ""


# ---------------------------------------------------------------- http

class ConnectError(Exception):
    pass


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    """Jira sends attachment downloads to another host, which must not get the token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


def _call(url, headers, body=None, limit=None):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                 {"User-Agent": "jira-bugfix", "Content-Type": "application/json", **headers})
    try:
        with urllib.request.build_opener(_SameHostOnly).open(req, timeout=30) as r:
            return r.read(limit) if limit else r.read()
    except urllib.error.HTTPError as e:
        hint = {401: "the token or email is wrong or expired", 403: "the token has no permission for this",
                404: "not found, or the token cannot see it", 422: "refused, perhaps a PR already exists",
                429: "too many requests, wait a little"}.get(e.code, e.reason)
        detail = e.read(500).decode("utf-8", "replace")
        raise ConnectError(redact(f"HTTP {e.code}: {hint}. {detail}")) from None
    except (urllib.error.URLError, OSError) as e:
        raise ConnectError(f"could not reach {urllib.parse.urlsplit(url).netloc}: {getattr(e, 'reason', e)}") from None


# ---------------------------------------------------------------- jira (reads only)

def _jira(path, limit=None):
    c = load()
    if not c.get("JIRA_URL") or not c.get("JIRA_TOKEN"):
        raise ConnectError(f"the Jira url and token are not both set in {settings.FILE}")
    base = c["JIRA_URL"].rstrip("/")
    if not re.match(r"https://|http://(localhost|127\.0\.0\.1)([:/]|$)", base):
        raise ConnectError("JIRA_URL must start with https://, so that the token travels encrypted")
    auth = "Basic " + base64.b64encode(f"{c['JIRA_EMAIL']}:{c['JIRA_TOKEN']}".encode()).decode() \
        if c.get("JIRA_EMAIL") else "Bearer " + c["JIRA_TOKEN"]
    if path.startswith("http"):
        if not path.startswith(base + "/"):
            raise ConnectError("attachment is on another site")
        return _call(path, {"Authorization": auth}, limit=limit)
    return json.loads(_call(f"{base}/rest/api/2/{path}", {"Authorization": auth, "Accept": "application/json"}))


def _plain(v):
    if isinstance(v, dict):
        return str(v.get("displayName") or v.get("name") or v.get("value") or "")
    if isinstance(v, list):
        return ", ".join(filter(None, map(_plain, v)))
    return "" if v is None else str(v)


def issue_text(key, folder):
    """Everything about one ticket as text. Images and small text files are saved into folder."""
    d = _jira(f"issue/{key}?expand=names")
    f, names = d["fields"], d.get("names") or {}
    out = [f"{d['key']}: {f.get('summary')}", f"link: {load()['JIRA_URL'].rstrip('/')}/browse/{d['key']}"]
    for n in ("issuetype", "priority", "status", "reporter", "assignee", "components", "versions", "fixVersions",
              "labels", "environment", "created", "updated", "parent"):
        v = (f.get("parent") or {}).get("key") if n == "parent" else _plain(f.get(n))
        if v:
            out.append(f"{n}: {v}")
    out.append(f"\n== Description\n{f.get('description') or '(empty)'}")
    for n, v in f.items():
        if n.startswith("customfield_") and isinstance(v, (str, dict, list)) and len(_plain(v)) > 2:
            out.append(f"\n== {names.get(n, n)}\n{_plain(v)[:5000]}")
    for link in f.get("issuelinks") or []:
        way = "outward" if link.get("outwardIssue") else "inward"
        o = link.get(way + "Issue") or {}
        out.append(f"\nlinked: {link['type'].get(way)} {o.get('key')}: {(o.get('fields') or {}).get('summary')}")
    comments, total = [], 1
    while len(comments) < total:
        page = _jira(f"issue/{key}/comment?startAt={len(comments)}&maxResults=100")
        total = page.get("total") or 0
        if not page.get("comments"):
            break
        comments += page["comments"]
    out += [f"\n== Comment by {_plain(c.get('author'))} at {c.get('created')}\n{c.get('body')}" for c in comments]
    for n, a in enumerate(f.get("attachment") or [], 1):
        name = f"{n}-" + re.sub(r"[^\w.-]+", "_", a.get("filename") or "file")[-80:]
        kind, size = a.get("mimeType") or "", a.get("size") or 0
        note = "not downloaded"
        if size <= 10_000_000 and re.match(r"image/(png|jpe?g|gif|webp)|text/|application/(json|xml|pdf)", kind):
            try:
                data = _jira(a["content"], limit=10_000_001)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(data)
                note = str(folder / name)
            except ConnectError as e:
                note = f"download failed: {e}"
        out.append(f"\nattachment: {a.get('filename')} ({kind}, {size} bytes): {note}")
    return "\n".join(out)


def mine():
    jql = urllib.parse.quote("assignee = currentUser() AND statusCategory != Done ORDER BY priority DESC, updated DESC")
    cloud = bool(load().get("JIRA_EMAIL"))  # Jira Cloud moved search to a new address
    d = _jira(f"search{'/jql' if cloud else ''}?jql={jql}&maxResults=50&fields=summary,issuetype,priority,status,updated")
    return "\n".join(f"{i['key']}@{i['fields'].get('updated')}  {_plain(i['fields'].get('issuetype'))}, "
                     f"{_plain(i['fields'].get('priority'))}, {_plain(i['fields'].get('status'))}: "
                     f"{i['fields'].get('summary')}" for i in d.get("issues") or []) or "no open tickets assigned"
