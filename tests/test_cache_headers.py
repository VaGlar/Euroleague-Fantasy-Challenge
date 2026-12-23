"""PR 77: the page and its scripts revalidate on every load (Cache-Control: no-cache in web/_headers), so
a deploy is never served stale (the scripts have no hashed name). A new script added to index.html without
its rule would be cached again: every local <script src> must have one. Tester, report 2026-12-23."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def _rules():
    """{path: [header lines]} from Cloudflare's _headers format (a path line, then indented headers)."""
    rules, cur = {}, None
    for line in (WEB / "_headers").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[0].isspace():
            cur = line.strip()
            rules.setdefault(cur, [])
        elif cur:
            rules[cur].append(line.strip())
    return rules


def _no_cache(rules, path):
    return any(h.lower().replace(" ", "") == "cache-control:no-cache" for h in rules.get(path, []))


def test_the_page_revalidates():
    rules = _rules()
    assert _no_cache(rules, "/") and _no_cache(rules, "/index.html")


def test_every_local_script_revalidates():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    scripts = [s for s in re.findall(r'<script[^>]*\bsrc="([^"]+)"', html) if not re.match(r"https?:|//", s)]
    assert scripts, "no local script found: the regex no longer matches index.html"
    rules = _rules()
    missing = [s for s in scripts if not _no_cache(rules, "/" + s.lstrip("./"))]
    assert not missing, f"scripts without Cache-Control: no-cache in web/_headers: {missing}"


def test_the_security_headers_still_cover_every_path():
    # the no-cache rules are added next to /*; Cloudflare merges matching rules, so /* must keep the CSP
    rules = _rules()
    assert any(h.startswith("Content-Security-Policy:") for h in rules.get("/*", []))
