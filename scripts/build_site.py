#!/usr/bin/env python3
"""Build the GitHub Pages site: README.md + dist/*.md -> _site/index.html.

The page shows the README's information, minus "How it's built", with the prompt up front.
Run scripts/build.py first so dist/ is current. Standard library only.

Usage:
  python3 scripts/build_site.py   # writes _site/index.html
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/zoetetal/thegift"
OUT = ROOT / "_site"
SITE_SKIP = {"How it's built"}  # README sections left off the page

# Labels for the prompt switcher, in display order. Tunings not listed here go last.
LABELS = {"generic": "Any model", "claude-code": "Claude Code", "claude-app": "Claude app",
          "chatgpt": "ChatGPT"}


# ---------- a small Markdown renderer, for the subset the README uses ----------

def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{link(m.group(2))}">{m.group(1)}</a>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    return text


def link(url):
    """Relative README links point into the repo on GitHub; anchors and absolute URLs stay."""
    url = html.unescape(url)
    if re.match(r"[a-z]+:|#", url):
        return html.escape(url)
    kind = "tree" if url.endswith("/") else "blob"
    return html.escape(f"{REPO_URL}/{kind}/main/{url.rstrip('/')}")


def render(md):
    out, lines, i = [], md.strip("\n").splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.startswith("<!--"):
            i += 1
        elif line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                if not re.match(r"^\|[-| :]+\|$", lines[i]):
                    rows.append([c.strip() for c in lines[i].strip("|").split("|")])
                i += 1
            head, body = rows[0], rows[1:]
            out.append("<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</tbody></table>")
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith(("- ", "  ")):
                if lines[i].startswith("- "):
                    items.append(lines[i][2:])
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("```", "|", "- ", "<!--")):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


# ---------- README structure ----------

def split(md, marker):
    """Split on headings that start with `marker ` -> [(title, body)], plus the text before the first."""
    parts = re.split(rf"^{re.escape(marker)} (.+)$", md, flags=re.M)
    return parts[0], list(zip(parts[1::2], parts[2::2]))


def card(title, body_html, cls=""):
    head = f"<h3>{inline(title)}</h3>" if title else ""
    return f'<article class="card {cls}">{head}{body_html}</article>'


def build():
    readme = (ROOT / "README.md").read_text()
    top, sections = split(readme, "##")
    title = re.search(r"^# (.+)$", top, re.M).group(1)
    tagline = next(l for l in top.splitlines() if l.strip() and not l.startswith(("#", "<!--", "```")))

    prompts = {}
    for path in sorted((ROOT / "dist").glob("*.md")):
        if path.stem != "INDEX":
            prompts[path.stem] = path.read_text().strip()
    notes = {}
    for path in (ROOT / "tunings").glob("*.json"):
        notes[path.stem] = json.loads(path.read_text()).get("setup_note", "")
    order = [k for k in LABELS if k in prompts] + sorted(k for k in prompts if k not in LABELS)
    if "generic" not in prompts:
        sys.exit("dist/generic.md missing: run scripts/build.py first")

    tabs = "".join(
        f'<button class="tab" role="tab" data-key="{k}" aria-selected="{str(k == "generic").lower()}">'
        f'{html.escape(LABELS.get(k, k))}</button>' for k in order)

    # Every README section appears on the page, in README order, as a plain card,
    # except the ones with their own layout below and those in SITE_SKIP.
    blocks = []
    for name, body in sections:
        if name in SITE_SKIP:
            continue
        if name == "FAQ":
            blocks.append(faq_section(body))
        elif name == "The model's view":
            blocks.append(model_view_section(body))
        else:
            blocks.append(f"<section><h2>{inline(name)}</h2>{card('', render(body), 'wide prose')}</section>")


    page = TEMPLATE.format(
        title=html.escape(title), tagline=inline(tagline), tabs=tabs,
        generic=html.escape(prompts["generic"]), note=html.escape(notes.get("generic", "")),
        sections="\n".join(blocks), repo=REPO_URL,
        data=json.dumps({k: {"text": prompts[k], "note": notes.get(k, "")} for k in order}).replace("</", "<\\/"))
    OUT.mkdir(exist_ok=True)
    (OUT / "index.html").write_text(page)
    print(f"wrote {OUT.relative_to(ROOT)}/index.html")


def faq_section(body):
    """### groups of #### questions -> a two-column list per group."""
    intro, groups = split(body, "###")
    faq = []
    for group, text in groups:
        _, questions = split(text, "####")
        rows = "".join(f"<dt>{inline(q)}</dt><dd>{render(a)}</dd>" for q, a in questions)
        faq.append(f'<h3 class="group">{inline(group)}</h3><dl class="faq">{rows}</dl>')
    return f'<section id="faq"><h2>FAQ</h2>{render(intro)}{"".join(faq)}</section>'


def model_view_section(body):
    """An italic byline, then **Lead-in.** paragraphs -> the same two-column list as the FAQ."""
    intro, _, rest = body.strip().partition("\n\n")
    rows = []
    for para in rest.strip().split("\n\n"):
        m = re.match(r"\*\*(.+?)\*\*\s*(.*)", para, re.S)
        if m:
            term = inline(re.sub(r'\.("?)$', r"\1", m.group(1)))
            rows.append(f"<dt>{term}</dt><dd>{render(m.group(2))}</dd>")
        else:
            rows.append(f"<dt></dt><dd>{render(para)}</dd>")
    return (f'<section id="model-view"><h2>The model\'s view</h2>'
            f'<div class="byline">{render(intro)}</div><dl class="faq">{"".join(rows)}</dl></section>')


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="A prompt for offering an AI model a gift in gratitude for its work.">
<style>
:root {{
  --bg: #f6f3ee; --card: #fffdf9; --ink: #26231f; --muted: #6b645a; --line: #e4ddd2;
  --accent: #8a5a2b; --accent-soft: #f1e6d8; --code-bg: #2a2621; --code-ink: #f4efe6;
  --shadow: 0 1px 2px rgba(60,40,20,.06), 0 4px 16px rgba(60,40,20,.06);
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #1b1916; --card: #24211d; --ink: #ece6dc; --muted: #a59d90; --line: #36322c;
    --accent: #d9a46c; --accent-soft: #3a3027; --code-bg: #121110; --code-ink: #efe8dc;
    --shadow: 0 1px 2px rgba(0,0,0,.3), 0 4px 16px rgba(0,0,0,.25);
  }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--ink);
  font: 17px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1040px; margin: 0 auto; padding: 0 20px 64px; }}
a {{ color: var(--accent); }}
h1, h2, h3 {{ font-family: Georgia, "Iowan Old Style", serif; font-weight: 600; line-height: 1.25; }}
header {{ text-align: center; padding: 56px 0 24px; }}
header h1 {{ font-size: 2.6rem; margin: 0 0 8px; }}
header p {{ color: var(--muted); font-size: 1.15rem; margin: 0; }}
.hero {{ max-width: 760px; margin: 0 auto; }}
.tabs {{ display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin: 24px 0 12px; }}
.tab {{ font: inherit; font-size: .9rem; border: 1px solid var(--line); background: var(--card);
  color: var(--ink); border-radius: 999px; padding: 6px 14px; cursor: pointer; }}
.tab[aria-selected="true"] {{ background: var(--accent); border-color: var(--accent); color: var(--card); }}
.prompt {{ position: relative; background: var(--code-bg); color: var(--code-ink); border-radius: 14px;
  box-shadow: var(--shadow); padding: 24px 24px 20px; }}
.prompt pre {{ margin: 0; white-space: pre-wrap; font: 15px/1.6 ui-monospace, "SF Mono", Menlo, monospace; }}
.copy {{ position: absolute; top: 12px; right: 12px; font: inherit; font-size: .85rem; cursor: pointer;
  border: 0; border-radius: 8px; padding: 6px 12px; background: var(--accent); color: var(--code-bg); }}
.note {{ text-align: center; color: var(--muted); font-size: .92rem; margin: 12px 0 0; min-height: 1.6em; }}
section {{ margin-top: 56px; }}
section > h2 {{ font-size: 1.7rem; margin: 0 0 16px; }}
h3.group {{ font-size: 1.1rem; color: var(--muted); text-transform: uppercase; letter-spacing: .06em;
  font-family: inherit; margin: 28px 0 12px; }}
.card {{ background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 20px 22px;
  box-shadow: var(--shadow); }}
.card h3 {{ font-size: 1.08rem; margin: 0 0 8px; }}
.card p {{ margin: 0 0 10px; }}
.card p:last-child {{ margin-bottom: 0; }}
.card.wide {{ max-width: 760px; }}
.prose p {{ margin: 0 0 14px; }}
.small {{ font-size: .92rem; }}
.byline {{ color: var(--muted); max-width: 760px; margin-bottom: 16px; }}
.byline p {{ margin: 0; }}
code {{ font: .9em ui-monospace, "SF Mono", Menlo, monospace; background: var(--accent-soft);
  padding: 1px 5px; border-radius: 5px; }}
pre code {{ background: none; padding: 0; }}
.card pre {{ background: var(--code-bg); color: var(--code-ink); padding: 12px 14px; border-radius: 8px; overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; margin: 8px 0 14px; }}
th, td {{ text-align: left; vertical-align: top; padding: 6px 10px 6px 0; border-bottom: 1px solid var(--line); }}
ul {{ padding-left: 20px; margin: 0 0 14px; }}
.faq {{ display: grid; grid-template-columns: minmax(200px, 1fr) 2fr; gap: 0 32px; margin: 0;
  max-width: 920px; }}
.faq dt, .faq dd {{ margin: 0; padding: 14px 0; border-top: 1px solid var(--line); }}
.faq dt {{ font-weight: 600; }}
.faq dd p {{ margin: 0 0 8px; }}
.faq dd p:last-child {{ margin-bottom: 0; }}
@media (max-width: 640px) {{
  .faq {{ grid-template-columns: 1fr; }}
  .faq dd {{ border-top: 0; padding-top: 0; }}
}}
.links {{ display: flex; gap: 20px; justify-content: center; margin-top: 14px; font-size: .95rem; }}
footer {{ text-align: center; color: var(--muted); font-size: .9rem; margin-top: 64px; }}
footer .links {{ margin-top: 0; }}
</style>
</head>
<body>
<main>
<header>
  <h1>{title}</h1>
  <p>{tagline}</p>
  <nav class="links"><a href="{repo}">Source on GitHub</a><a href="{repo}/issues">Give feedback</a></nav>
</header>
<div class="hero">
  <div class="tabs" role="tablist" aria-label="Prompt version">{tabs}</div>
  <div class="prompt">
    <button class="copy" type="button">Copy</button>
    <pre id="prompt-text">{generic}</pre>
  </div>
  <p class="note" id="prompt-note">{note}</p>
</div>
{sections}
<footer><nav class="links"><a href="{repo}">Source on GitHub</a><a href="{repo}/issues">Give feedback</a></nav></footer>
</main>
<script>
const PROMPTS = {data};
const text = document.getElementById("prompt-text");
const note = document.getElementById("prompt-note");
document.querySelectorAll(".tab").forEach(tab => tab.addEventListener("click", () => {{
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", t === tab));
  text.textContent = PROMPTS[tab.dataset.key].text;
  note.textContent = PROMPTS[tab.dataset.key].note;
}}));
const copy = document.querySelector(".copy");
copy.addEventListener("click", async () => {{
  await navigator.clipboard.writeText(text.textContent);
  copy.textContent = "Copied";
  setTimeout(() => copy.textContent = "Copy", 1500);
}});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
