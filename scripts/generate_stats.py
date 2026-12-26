#!/usr/bin/env python3
import base64
import functools
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

API = "https://api.github.com/graphql"
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date weekday } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name
        description
        url
        stargazerCount
        isFork
        pushedAt
        primaryLanguage { name }
        languages(first: 12, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""

LIGHT = dict(data="#6e7681", emph="#424a53", dim="#8c959f",
             rule="#d8dee4", surface="#ffffff")
DARK  = dict(data="#c9d1d9", emph="#f0f6fc", dim="#8b949e",
             rule="#30363d", surface="#0d1117")
MONO = ("JBMono,ui-monospace,SFMono-Regular,Menlo,Consolas,"
        "&apos;Liberation Mono&apos;,monospace")
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


@functools.lru_cache(maxsize=None)
def face(filename, weight):
    with open(os.path.join(FONT_DIR, filename), "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return (f"@font-face{{font-family:JBMono;font-style:normal;"
            f"font-weight:{weight};font-display:block;"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")


def font_text():
    return face("jbmono-400.woff2", 400) + face("jbmono-600.woff2", 600)


def font_head():
    return face("jbmono-head.woff2", 600)


WIDTH  = 620
LEFT   = 34
REVEAL = 1.30


def window():
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=364)
    return (f"{start.isoformat()}T00:00:00Z", f"{today.isoformat()}T23:59:59Z")


def fetch(login, token):
    since, until = window()
    body = json.dumps({"query": QUERY,
                       "variables": {"login": login,
                                     "from": since, "to": until}}).encode()
    req = urllib.request.Request(
        API, data=body,
        headers={"Authorization": f"bearer {token}",
                 "Content-Type": "application/json",
                 "User-Agent": f"{login}-profile-stats"})
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(f"GraphQL errors: {payload['errors']}")
    user = (payload.get("data") or {}).get("user")
    if not user:
        raise SystemExit(f"no such user: {login}")
    return user


def languages(repos):
    by_size, by_repo = {}, {}
    for node in repos:
        edges = (node.get("languages") or {}).get("edges") or []
        for e in edges:
            name = e["node"]["name"]
            by_size[name] = by_size.get(name, 0) + e["size"]
        if edges:
            top = edges[0]["node"]["name"]
            by_repo[top] = by_repo.get(top, 0) + 1

    def rank(d):
        return sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:5]

    return rank(by_size), rank(by_repo)


def escape_text(text):
    if not text:
        return ""
    return (text.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;"))


def fit_text(text, max_chars=88):
    if len(text) <= max_chars:
        return text
    return text[:max_chars - 1].rstrip() + "…"


def top_projects(repos, limit=6):
    # Prioritize own repos and stars, then most recently pushed so new repos always show.
    ordered = sorted(
        repos,
        key=lambda n: (not n.get("isFork", False), n.get("stargazerCount", 0), n.get("pushedAt") or ""),
        reverse=True,
    )
    projects = []
    for node in ordered[:limit]:
        desc = (node.get("description") or "").replace("\n", " ").strip()
        language = (node.get("primaryLanguage") or {}).get("name") or ""
        projects.append({
            "name": node["name"],
            "url": node.get("url") or "",
            "stars": node.get("stargazerCount", 0),
            "is_fork": node.get("isFork", False),
            "language": language,
            "description": desc,
        })
    return projects


def summarise(user):
    cal   = user["contributionsCollection"]["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    days  = [d for w in weeks for d in w]
    weekly = [sum(d["contributionCount"] for d in w) for w in weeks]
    repos = user["repositories"]["nodes"]
    own_repos = [r for r in repos if not r.get("isFork", False)]
    by_size, by_repo = languages(own_repos)
    stars = sum(node.get("stargazerCount", 0) for node in own_repos)
    return dict(
        total=cal["totalContributions"],
        active=sum(1 for d in days if d["contributionCount"] > 0),
        best_week=max(weekly) if weekly else 0,
        weekly=weekly, weeks=weeks,
        stars=stars,
        by_size=by_size, by_repo=by_repo,
        top_projects=top_projects(repos))


# ---------------------------------------------------------------- drawing

def style(extra="", font=None):
    def block(t):
        return (f".d-f{{fill:{t['data']}}}.d-s{{stroke:{t['data']}}}"
                f".e-f{{fill:{t['emph']}}}.m-f{{fill:{t['dim']}}}"
                f".u-s{{stroke:{t['rule']}}}.r{{stroke:{t['surface']}}}")
    return (f"<style>{font or font_text()}"
            f"{block(LIGHT)}.w{{fill:{LIGHT['data']};opacity:.13}}{extra}"
            f"@media(prefers-color-scheme:dark){{{block(DARK)}"
            f".w{{fill:{DARK['data']};opacity:.16}}}}</style>")


def head(w, h, font=None):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" fill="none" font-family="{MONO}">'
            + style(font=font))


def fade(delay, dur=0.45):
    return (f'<animate attributeName="opacity" from="0" to="1" '
            f'begin="{delay:.2f}s" dur="{dur}s" fill="freeze"/>')


def wipe(cid, x, y, w, h, delay, dur=REVEAL):
    clip = (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" height="{h}" width="0">'
            f'<animate attributeName="width" from="0" to="{w}" '
            f'begin="{delay:.2f}s" dur="{dur}s" fill="freeze"/></rect></clipPath>')
    cursor = (f'<rect y="{y}" width="2" height="{h}" class="d-f" opacity="0">'
              f'<animate attributeName="x" from="{x}" to="{x + w}" '
              f'begin="{delay:.2f}s" dur="{dur}s" fill="freeze"/>'
              f'<set attributeName="opacity" to="0.55" begin="{delay:.2f}s"/>'
              f'<set attributeName="opacity" to="0" '
              f'begin="{delay + dur:.2f}s"/></rect>')
    return clip, cursor


def label(x, y, text, size=11, cls="m-f", anchor="start", extra=""):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    return (f'<text x="{x}" y="{y}" class="{cls}" font-size="{size}"{a}'
            f'{extra}>{text}</text>')


def hbar(x, y, w, h, cls="d-f", r=3.0):
    if w <= 0.6:
        return ""
    r = min(r, h / 2.0, w)
    return (f'<path d="M{x:.1f} {y:.1f}H{x + w - r:.1f}'
            f'Q{x + w:.1f} {y:.1f} {x + w:.1f} {y + r:.1f}'
            f'V{y + h - r:.1f}Q{x + w:.1f} {y + h:.1f} {x + w - r:.1f} {y + h:.1f}'
            f'H{x:.1f}Z" class="{cls}"/>')


def draw_stats(s):
    H      = 188
    weekly = s["weekly"] or [0]
    peak   = max(weekly) or 1
    p = [head(WIDTH, H)]
    p.append(f'<g opacity="0">{fade(0.10)}'
             + label(0, 40, s["total"], 32, "e-f", extra=' font-weight="600"')
             + label(0, 58, "contributions in the last year", 12) + '</g>')
    for i, (val, lab) in enumerate([
            (s["active"], "active days"),
            (s["best_week"], "best week"),
            (s["stars"], "stargazed")]):
        # Render number above its label. Rows tightened (24 + i*34) so the
        # last row ("stargazed", i=2 -> y=92, label at y+16=108) finishes
        # above the graph's top edge (H-58=130, wipe clip starts 6px above
        # that at 124) instead of overlapping it.
        y = 24 + i * 34
        p.append(f'<g opacity="0">{fade(0.30 + i * 0.12)}'
                 + label(WIDTH, y, f"{val}", 20, "e-f", "end",
                         ' font-weight="600"')
                 + label(WIDTH, y + 16, f"{lab}", 12, "m-f", "end")
                 + '</g>')

    base, top = H - 10, H - 58
    span = base - top
    step = WIDTH / max(len(weekly) - 1, 1)
    pts  = [(i * step, base - (v / peak) * span) for i, v in enumerate(weekly)]
    clip, cursor = wipe("rs", 0, top - 6, WIDTH, span + 8, 0.50)
    p.append(clip)
    p.append('<g clip-path="url(#rs)">')
    p.append(f'<path d="M{pts[0][0]:.1f} {base:.1f}'
             + "".join(f'L{x:.1f} {y:.1f}' for x, y in pts)
             + f'L{pts[-1][0]:.1f} {base:.1f}Z" class="w"/>')
    p.append(f'<path d="M{pts[0][0]:.1f} {pts[0][1]:.1f}'
             + "".join(f'L{x:.1f} {y:.1f}' for x, y in pts[1:])
             + f'" class="d-s" stroke-width="2" stroke-linejoin="round" '
             f'stroke-linecap="round"/>')
    p.append("</g>")
    p.append(cursor)
    ex, ey = pts[-1]
    p.append(f'<circle cx="{ex - 2:.1f}" cy="{ey:.1f}" r="4.5" class="e-f r" '
             f'stroke-width="2" opacity="0">{fade(0.50 + REVEAL, 0.35)}</circle>')
    p.append("</svg>")
    return "".join(p)


def draw_langs(s):
    rows  = max(len(s["by_size"]), len(s["by_repo"]), 1)
    H     = 26 + rows * 22 + 6
    colw  = (WIDTH - LEFT - 30) / 2
    name_w, bar_max = 82, colw - 82 - 44

    p      = [head(WIDTH, H)]
    groups = [(LEFT, "by bytes", s["by_size"], True),
              (LEFT + colw + 30, "by repos", s["by_repo"], False)]
    for gi, (gx, title, data, as_pct) in enumerate(groups):
        p.append(f'<g opacity="0">{fade(0.10 + gi * 0.10)}'
                 + label(gx, 12, title.upper(), 9, "m-f",
                         extra=' letter-spacing="1.3"') + '</g>')
        if not data:
            continue
        top   = max(v for _, v in data) or 1
        total = sum(v for _, v in data) or 1
        cid   = f"rl{gi}"
        clip, cursor = wipe(cid, gx + name_w, 20, bar_max, rows * 22,
                            0.34 + gi * 0.12, 0.95)
        p.append(clip)
        for ri, (name, val) in enumerate(data):
            y     = 26 + ri * 22
            shown = (f"{val / total * 100:.0f}%" if as_pct else f"{val}")
            p.append(f'<g opacity="0">{fade(0.24 + gi * 0.10 + ri * 0.05)}'
                     + label(gx, y + 8, name.lower()[:11], 11, "e-f")
                     + label(gx + colw - 6, y + 8, shown, 11, "m-f", "end")
                     + '</g>')
            p.append(f'<g clip-path="url(#{cid})">'
                     + hbar(gx + name_w, y, bar_max * val / top, 7)
                     + '</g>')
        p.append(cursor)
    p.append("</svg>")
    return "".join(p)


def draw_projects(projects):
    return draw_heading("projects")



def project_line_md(project):
    name = escape_text(project["name"])
    url = project.get("url") or f"https://github.com/{os.environ.get('GH_LOGIN', 'parixiit')}/{project['name']}"
    language = project.get("language") or ""
    stars = project.get("stars", 0)
    desc = escape_text(project.get("description", ""))
    star_badge = f" &nbsp;**·**&nbsp; **★ {stars}**" if stars else ""
    lang_badge = f" &nbsp;**·**&nbsp; `{language}`" if language else ""
    fork_badge = " &nbsp;**·**&nbsp; `fork`" if project.get("is_fork") else ""
    badge = star_badge + lang_badge + fork_badge
    text = f"- [**{name}**]({url}){badge}  \n"
    if desc:
        text += f"  {desc}"
    return text



def update_readme_projects(projects, path):
    marker_start = "<!-- PROJECTS LIST START -->"
    marker_end = "<!-- PROJECTS LIST END -->"
    if projects:
        content = [project_line_md(p) for p in projects]
    else:
        content = ["- No starred projects to show."]
    new_block = [marker_start] + content + [marker_end]

    with open(path, encoding="utf-8") as f:
        text = f.read()

    if marker_start in text and marker_end in text:
        prefix, rest = text.split(marker_start, 1)
        _, suffix = rest.split(marker_end, 1)
        new_text = prefix.rstrip() + "\n\n" + "\n".join(new_block) + "\n\n" + suffix.lstrip()
    else:
        needle = '<img src="./images/hd-projects.svg" width="620">'
        insert_after = text.find(needle)
        if insert_after != -1:
            insert_after = text.find("</h3>", insert_after)
            if insert_after != -1:
                insert_after += len("</h3>")
                new_text = (text[:insert_after] + "\n\n" + "\n".join(new_block)
                            + text[insert_after:])
            else:
                new_text = text.replace(
                    needle,
                    needle + "\n\n" + "\n".join(new_block)
                )
        else:
            new_text = text

    if new_text != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_text)
        return True
    return False


def draw_heading(word):
    FS       = 16
    H        = 26
    text_end = len(word) * FS * 0.6 + 18
    p = [head(WIDTH, H, font=font_head())]
    p.append(label(0, 18, word, FS, "e-f", extra=' font-weight="600"'))
    p.append(f'<line x1="{text_end:.0f}" y1="12.5" x2="{WIDTH}" y2="12.5" '
             f'class="u-s" stroke-width="1"/>')
    p.append("</svg>")
    return "".join(p)




def write(path, svg):
    old = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if old == svg:
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    return True


def main():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    login   = os.environ.get("GH_LOGIN", "parixiit")
    out_dir = os.environ.get("OUT_DIR", ".")

    s = summarise(fetch(login, token))
    images_dir = os.path.join(out_dir, "images")
    os.makedirs(images_dir, exist_ok=True)
    files = {
        os.path.join(images_dir, "stats.svg"): draw_stats(s),
        os.path.join(images_dir, "langs.svg"):  draw_langs(s),
        os.path.join(images_dir, "hd-about.svg"): draw_heading("about"),
        os.path.join(images_dir, "hd-stack.svg"): draw_heading("stack"),
        os.path.join(images_dir, "hd-projects.svg"): draw_projects(s["top_projects"]),
        os.path.join(images_dir, "hd-stats.svg"): draw_heading("stats"),
    }

    changed = [n for n, svg in files.items() if write(n, svg)]
    readme_changed = update_readme_projects(s["top_projects"], os.path.join(out_dir, "README.md"))
    if readme_changed:
        changed.append(os.path.join(out_dir, "README.md"))

    print(f"{s['total']} contributions, {s['active']} active days, "
          f"best week {s['best_week']}, {s['stars']} stargazed")
    print("languages by bytes: "
          + ", ".join(f"{n} {v}" for n, v in s["by_size"]))
    print("updated: " + (", ".join(sorted(changed)) if changed else "nothing"))


if __name__ == "__main__":
    main()