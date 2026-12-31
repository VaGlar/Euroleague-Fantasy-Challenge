"""Public edition: a sanitized copy of the shared outputs, with nothing personal in it.

python -m elf.publish <out_dir>   -> the public site in <out_dir>: the web app (renamed to
                                     the product name) + data/*.json
python -m elf.publish --repo      -> data/public rewritten in place for the public GitHub repo:
                                     the same sanitized files, private-only files deleted
                                     (their full versions live in the private data repo)

One engine run feeds both editions. The personal edition deploys data/public as is;
the public one gets only what is listed in PUBLIC_FILES, stripped of personal fields
(my team, lineup logs, operational health notes). Anything not listed is never copied,
so a new personal file cannot leak by accident.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from .config import PUBLIC, ROOT

PRODUCT = "Coach Dime"
HOME = "https://coachdime.com/"                 # the public site's address (Cloudflare custom domain)
# what a shared link shows (Viber, WhatsApp, Facebook, X) and the search engines' snippet: public edition only
DESCRIPTION = ("Free, unofficial assistant for the EuroLeague Fantasy Challenge: expected points (xFPT) for every "
               "player, trades and Captain for your team, injuries and expert picks, every Round.")
SHARE_TAGS = "\n".join([
    f'<meta name="description" content="{DESCRIPTION}">',
    '<meta property="og:type" content="website">',
    f'<meta property="og:site_name" content="{PRODUCT}">',
    f'<meta property="og:title" content="{PRODUCT} · EuroLeague Fantasy assistant">',
    f'<meta property="og:description" content="{DESCRIPTION}">',
    f'<meta property="og:url" content="{HOME}">',
    f'<meta property="og:image" content="{HOME}og.png">',
    '<meta property="og:image:width" content="1200">',
    '<meta property="og:image:height" content="630">',
    f'<meta property="og:image:alt" content="{PRODUCT}: expected points, trades and Captain for the EuroLeague Fantasy Challenge">',
    '<meta name="twitter:card" content="summary_large_image">',
])

def _strip_owner(x):
    """Drop every key that names the owner's own numbers (my_*) at any depth, and the rank_probe
    subtree (PR 84/88 diagnostic: the owner's total and position) — report 2026-12-23, §8."""
    if isinstance(x, dict):
        return {k: _strip_owner(v) for k, v in x.items()
                if not str(k).startswith("my_") and k != "rank_probe"}
    if isinstance(x, list):
        return [_strip_owner(v) for v in x]
    return x


# file -> function returning the sanitized content (None = copy unchanged)
PUBLIC_FILES = {
    "predictions.json": lambda d: {**d, "my_team": None, "health": [], "price_model": None,
                                   "edition": "public"},
    "players.json": None,
    # titles, sources and links only: the articles' text belongs to their publishers (it is
    # read for the summary during the run and kept in the private archive, never published)
    "news.json": lambda d: {**d, "articles": [{k: v for k, v in a.items() if k != "text"}
                                              for a in d.get("articles", [])]},
    "model_params.json": None,
    "clubs.json": None,
    "tracking.json": lambda d: {**d, "lineups": []},
    # the autopilot is public; the owner's own points are not — strip every my_* key at any depth
    # (rounds' my_pts/my_rank and the old rank_probe's my_total/my_pos)
    "autopilot.json": _strip_owner,
}
# the report in text is shown only in the personal edition («Round», PR 65): the public site gets none
RENAME: dict[str, str] = {}

# In the public repo these exist only in the private data repo: the owner's report and lineups,
# debugging shapes and alert state. Files kept but sanitized are the PUBLIC_FILES above; the
# rest of data/public (prices, prediction logs, expert log) has nothing personal in it.
PRIVATE_ONLY = ("report.json", "lineup_log.json", "roster_shape.json", "health_last.json",
                "watch.json", "watch_state.json",   # the owner's watchlist and its alert state (elf/watch.py)
                "rank_sample.json")                 # cached standings sample for the rank estimate (numbers only)


def sanitize_repo(src: Path | None = None) -> list[str]:
    """Rewrite data/public in place for the public repo (the full files were saved to the private
    data repo first). Returns what it changed."""
    src = src or PUBLIC
    done = []
    for name, clean in PUBLIC_FILES.items():
        f = src / name
        if clean and f.exists():
            f.write_text(json.dumps(clean(json.loads(f.read_text())), ensure_ascii=False,
                                    indent=1, allow_nan=False))
            done.append(name)
    for name in PRIVATE_ONLY:
        if (src / name).exists():
            (src / name).unlink()
            done.append(f"-{name}")
    return done


def bundle(out: Path, src: Path | None = None) -> list[str]:
    src = src or PUBLIC
    dst = Path(out) / "data"
    dst.mkdir(parents=True, exist_ok=True)
    written = []
    for name, clean in PUBLIC_FILES.items():
        f = src / name
        if not f.exists():
            continue
        data = json.loads(f.read_text())
        if clean:
            data = clean(data)
        target = RENAME.get(name, name)
        (dst / target).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
        written.append(target)
    return written


def site(out: Path, src: Path | None = None) -> list[str]:
    """Web app with the product's name (no EuroLeague branding) + the sanitized data."""
    out = Path(out)
    shutil.copytree(ROOT / "web", out, dirs_exist_ok=True)
    index = out / "index.html"
    html = index.read_text()
    for old, new in (('<meta name="apple-mobile-web-app-title" content="ELF">',
                      f'<meta name="apple-mobile-web-app-title" content="{PRODUCT}">'),
                     ("<title>ELF Dashboard</title>", f'<title>{PRODUCT}</title>\n<link rel="canonical" href="{HOME}">\n{SHARE_TAGS}'),
                     ('<h1><svg class="logo" aria-hidden="true"><use href="#i-court"/></svg> EuroLeague Fantasy — ',
                      f'<h1><svg class="logo" aria-hidden="true"><use href="#i-court"/></svg> {PRODUCT} <small class="muted">beta</small> — ')):
        if old not in html:
            raise RuntimeError(f"publish: δεν βρέθηκε στο index.html: {old}")
        html = html.replace(old, new)
    index.write_text(html)
    manifest = json.loads((out / "manifest.json").read_text())
    manifest.update(name=PRODUCT, short_name=PRODUCT)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    return bundle(out, src)


if __name__ == "__main__":
    if sys.argv[1:] == ["--repo"]:
        print(sanitize_repo())
    else:
        print(site(Path(sys.argv[1] if len(sys.argv) > 1 else "site_public")))
