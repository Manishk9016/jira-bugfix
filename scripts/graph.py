"""Light dependency graph: which file uses which, and through what names.

Built from text alone, so it works for any language without a parser. Two kinds of link:
imports that resolve to a file in the project, and mentions of a name that exactly one
file defines. It can miss dynamic calls (reflection, string lookups, DI, HTTP, queues).
"""
import posixpath
import re
from collections import Counter, defaultdict

WORD = re.compile(r"[A-Za-z_$][\w$]{3,}")
QUOTED = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire(?:_relative)?\s*\(?\s*|#include\s*)["'<]([^"'>\n]+)["'>]""")
PY_FROM = re.compile(r"^\s*from\s+(\.*)([\w.]*)\s+import\s+(\([^)]*\)|[^\n#]+)", re.M)
DOTTED = re.compile(r"^\s*(?:import|use|using)\s+(?:static\s+)?([A-Za-z_][\w.\\:]*)", re.M)
CODE = re.compile(r"\.(py|[cm]?[jt]sx?|vue|svelte|java|kts?|scala|groovy|go|rb|php|cs|swift|rs|c|cc|cpp|h|hpp|m|mm|dart|"
                  r"ex|exs|clj|lua|sh|pl|r|sql|graphql|html|erb|jinja2?|css|scss)$", re.I)
TEST = re.compile(r"(^|/)(tests?|specs?|__tests__|e2e)/|(^|/)test_|[._-](test|spec)\.|(Test|Tests|Spec|IT)\.\w+$")


def is_test(path):
    return bool(TEST.search(path))


def _stem(path):
    s = re.sub(r"(\.d)?\.\w+$", "", path)
    return re.sub(r"/(index|__init__|mod)$", "", s)


def build(texts, defs):
    """texts: {path: source}, defs: {path: [names]} -> {path: {other path: [names]}}"""
    code = {p for p in texts if CODE.search(p)}
    exact, suffix = defaultdict(set), defaultdict(set)
    for p in code:
        exact[p].add(p)
        exact[_stem(p)].add(p)
        for form in {p, _stem(p)}:
            bits = form.split("/")
            for i in range(len(bits)):
                suffix["/".join(bits[i:])].add(p)
    owners = defaultdict(set)
    for p in code:
        for n in defs.get(p, []):
            if len(n) >= 4:
                owners[n].add(p)
    sole = {n: next(iter(o)) for n, o in owners.items() if len(o) == 1}

    def resolve(path, target):
        if target.startswith("."):
            want = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            hits = exact.get(want) or exact.get(_stem(want))
        else:
            want = re.sub(r"^[@~]/", "", target).strip("/")
            hits = suffix.get(want) or suffix.get(re.sub(r"\.[cm]?[jt]sx?$", "", want))
        return next(iter(hits)) if hits and len(hits) == 1 else None

    graph = {}
    for p in sorted(code):
        src, links = texts[p], defaultdict(set)
        targets = [m[1] for m in QUOTED.finditer(src)]
        for dots, mod, names in PY_FROM.findall(src):
            base = ("./" + "../" * (len(dots) - 1) if dots else "") + mod.replace(".", "/")
            targets.append(base)
            targets += [f"{base.rstrip('/')}/{n.split()[0]}" for n in names.strip("()").split(",") if n.split()]
        targets += [re.sub(r"[.\\]|::", "/", t) for t in DOTTED.findall(src)]
        for t in targets:
            hit = resolve(p, t)
            if hit and hit != p:
                links[hit].add("import")
        own = set(defs.get(p, []))
        for w in set(WORD.findall(src)) - own:
            if sole.get(w, p) != p:
                links[sole[w]].add(w)
        if links:
            graph[p] = {q: sorted(n) for q, n in sorted(links.items())}
    return graph


def users(graph):
    back = defaultdict(dict)
    for p, links in graph.items():
        for q, names in links.items():
            back[q][p] = names
    return back


def _why(names, limit=6):
    names = [n for n in names if n != "import"] or ["import"]
    return ", ".join(names[:limit]) + (f", +{len(names) - limit}" if len(names) > limit else "")


def describe(graph, defs, query, depth=2):
    """Everything around one file or one name, as text."""
    files = {f for f in set(defs) | set(graph) if f == query or f.endswith("/" + query)}
    name = None
    if not files:
        name = query.split(".")[-1].rstrip("()")
        files = {f for f, names in defs.items() if name in names}
    if not files:
        return f"`{query}` is neither a file nor a defined name in the graph: search the code instead"
    back, out = users(graph), []
    if name and len(files) > 1:
        out.append(f"`{name}` is defined in {len(files)} files, so the graph cannot tell its callers apart; grep for them.")
    for f in sorted(files)[:5]:
        out.append(f"\n{f}" + (f"  (defines {name})" if name else ""))
        out.append("  depends on:")
        out += [f"    {q}  [{_why(n)}]" for q, n in graph.get(f, {}).items()][:40] or ["    -"]
        level = {p: n for p, n in back.get(f, {}).items() if not name or len(files) > 1 or name in n}
        if name and not level and back.get(f):
            out.append(f"  no other file mentions {name}, so look for its use inside this file; users of the whole file:")
            level = back[f]
        seen, tests = {f}, set()
        for d in range(1, depth + 1):
            out.append("  used by:" if d == 1 else f"  used by those (step {d}):")
            tests |= {p for p in level if is_test(p)}
            shown = sorted(p for p in level if not is_test(p))
            out += [f"    {p}  [{_why(level[p])}]" for p in shown[:40]] or ["    -"]
            if len(shown) > 40:
                out.append(f"    +{len(shown) - 40} more")
            seen |= set(level)
            level = {q: n for p in level for q, n in back.get(p, {}).items() if q not in seen}
            if not level:
                break
        tests |= {p for p in level if is_test(p)}
        out.append("  tests that reach it:")
        out += [f"    {t}" for t in sorted(tests)[:30]] or ["    none found"]
    return "\n".join(out)


def picture(graph, home, limit=40):
    """Module-level Mermaid map. home(path) -> module name."""
    edges = Counter()
    for p, links in graph.items():
        for q in links:
            if not is_test(p) and home(p) != home(q):
                edges[home(p), home(q)] += 1
    top = edges.most_common(limit)
    ids = {m: f"m{i}" for i, m in enumerate(sorted({m for e, _ in top for m in e}))}
    body = [f'  {i}["{m or "/"}"]' for m, i in ids.items()] + [f"  {ids[a]} -->|{n}| {ids[b]}" for (a, b), n in top]
    hidden = f"\n\nShowing the {limit} strongest of {len(edges)} links." if len(edges) > limit else ""
    return ("# How the modules depend on each other\n\nAn arrow means \"uses\"; the number is how many file links there "
            "are.\n\n```mermaid\ngraph LR\n" + "\n".join(body) + f"\n```{hidden}\n") if top else \
        "# How the modules depend on each other\n\nNo links between modules were found.\n"
