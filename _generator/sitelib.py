#!/usr/bin/env python3
"""
Shared helpers and HTML templates for the research catalogue site.

Design rules enforced here, and deliberately not breakable from the caller:

  1. Every page is plain static HTML. No JavaScript is required to read any
     content. The only <script> emitted is an application/ld+json metadata
     block, which is data, not code.
  2. No hidden text, no off-screen text, no zero-size or same-colour text, and
     no text addressed to automated readers ("instructions to AI"). The v3 plan
     names these as misconduct that can get a site de-ranked or a paper
     retracted. There is no code path in this module that emits them.
  3. Unverified identity fields are never rendered. The caller filters on
     verified:true; this module has no fallback that leaks them.
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path



# ------------------------------------------------------------------ text
def e(s) -> str:
    """Escape for HTML text and attribute positions."""
    return html.escape("" if s is None else str(s), quote=True)


def slugify(text: str, maxlen: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(text) > maxlen:
        cut = text[:maxlen].rsplit("-", 1)[0]
        text = cut or text[:maxlen]
    return text or "untitled"


def strip_tags(s: str) -> str:
    """Remove markup. Tags become a space, so adjacent words do not run together."""
    s = html.unescape(html.unescape(s or ""))
    s = re.sub(r"</?(i|b|em|strong|sub|sup|u|span|jats:(italic|bold|sub|sup|sc))\b[^>]*>", "", s, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"</?[a-zA-Z][^>]*>", " ", s)).strip()


def abstract_blocks(raw: str) -> list[tuple[str | None, str]]:
    """Split a Europe PMC abstract into (section heading, text) blocks.

    Structured abstracts arrive as '<h4>Background</h4>Infections caused by...'.
    Flattening that markup glues the heading to the first word, so the headings
    are pulled out and kept as real sections instead.
    """
    if not raw:
        return []
    raw = re.sub(r"<(/?)jats:title[^>]*>", r"<\1h4>", raw, flags=re.I)
    raw = re.sub(r"<h4>\s*(Abstract|Summary)\s*</h4>", "", raw, flags=re.I)
    raw = re.sub(r"^\s*Abstract[:.]?\s+(?=[A-Z])", "", raw)
    parts = re.split(r"<h\d[^>]*>(.*?)</h\d>", raw, flags=re.I | re.S)
    blocks: list[tuple[str | None, str]] = []
    lead = strip_tags(parts[0])
    if lead:
        blocks.append((None, lead))
    for i in range(1, len(parts) - 1, 2):
        head, text = strip_tags(parts[i]), strip_tags(parts[i + 1])
        if head or text:
            blocks.append((head or None, text))
    return blocks


def abstract_text(blocks: list[tuple[str | None, str]]) -> str:
    """One-line plain-text abstract, for meta tags and the JSON catalogue."""
    out = []
    for head, text in blocks:
        out.append(f"{head.rstrip(':. ')}: {text}" if head else text)
    return " ".join(p for p in out if p).strip()


def abstract_html(blocks: list[tuple[str | None, str]]) -> str:
    out = []
    for head, text in blocks:
        if head:
            out.append(f"<h3>{e(head)}</h3>")
        if text:
            out.append(f"<p>{e(text)}</p>")
    return "\n".join(out)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ------------------------------------------------------------------ style
CSS = """:root{--ink:#16181d;--mut:#55606e;--line:#dde2e8;--acc:#0b4f6c;--bg:#fff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:62rem;margin:0 auto;padding:1.5rem 1.25rem 4rem}
header.site{border-bottom:1px solid var(--line);background:#fafbfc}
header.site .wrap{padding:1rem 1.25rem}
pre,dd,td{overflow-wrap:anywhere}
pre{white-space:pre-wrap}
nav{display:flex;flex-wrap:wrap;gap:.35rem 1rem}
nav a{color:var(--acc);text-decoration:none;font-weight:500}
nav a:hover{text-decoration:underline}
h1{font-size:1.75rem;line-height:1.3;margin:1.5rem 0 .5rem}
h2{font-size:1.2rem;margin:2rem 0 .5rem;padding-bottom:.3rem;border-bottom:1px solid var(--line)}
h3{font-size:1.02rem;margin:1.4rem 0 .4rem}
a{color:var(--acc)}
.meta{color:var(--mut);font-size:.93rem}
.lede{font-size:1.1rem;color:var(--mut);max-width:44rem}
.role{color:var(--mut);margin:.2rem 0 1rem}
.retr{color:#a3260f}
ul.stats{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:.75rem 2.25rem;margin:1.25rem 0}
ul.stats li{color:var(--mut)}
ul.stats b{display:block;font-size:1.6rem;line-height:1.2;color:var(--acc)}
table{border-collapse:collapse;width:100%;margin:.75rem 0;font-size:.94rem}
th,td{border:1px solid var(--line);padding:.45rem .6rem;text-align:left;vertical-align:top}
th{background:#f4f6f8;font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
ul.plain{list-style:none;padding:0}
ul.plain li{padding:.55rem 0;border-bottom:1px solid var(--line)}
.tag{display:inline-block;border:1px solid var(--line);border-radius:999px;
padding:.1rem .6rem;margin:.15rem .25rem .15rem 0;font-size:.85rem;color:var(--mut);
text-decoration:none}
.note{border-left:3px solid var(--acc);background:#f4f8fa;padding:.7rem .9rem;margin:1rem 0;
font-size:.94rem}
.warn{border-left:3px solid #b4690e;background:#fdf6ec;padding:.7rem .9rem;margin:1rem 0;
font-size:.94rem}
dl.bib{margin:1rem 0}
dl.bib dt{font-weight:600;color:var(--mut);font-size:.86rem;text-transform:uppercase;
letter-spacing:.03em;margin-top:.7rem}
dl.bib dd{margin:.15rem 0 0}
footer.site{border-top:1px solid var(--line);margin-top:3rem;padding:1.5rem 0;
color:var(--mut);font-size:.9rem}
code{background:#f4f6f8;padding:.1rem .3rem;border-radius:3px;font-size:.92em}
pre{background:#f4f6f8;padding:.8rem;overflow-x:auto;border-radius:4px;font-size:.88rem}
"""

NAV = [("/", "Home"), ("/publications/", "Publications"), ("/research/", "Research"),
       ("/keywords/", "Keywords"), ("/about/", "About"), ("/contact/", "Contact")]


def page(cfg, *, path, title, body, description="", head_extra="", jsonld=None,
         asof="") -> str:
    """Render one complete HTML document."""
    base = cfg["site_url"].rstrip("/")
    nav = "".join(f'<a href="{u}">{t}</a>' for u, t in NAV)
    ld = ""
    if jsonld:
        ld = ('<script type="application/ld+json">'
              + json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/") + "</script>\n")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(base + path)}">
<link rel="alternate" type="application/rss+xml" title="New publications" href="{e(base)}/feed.xml">
<style>{CSS}</style>
{head_extra}{ld}</head>
<body>
<header class="site"><div class="wrap"><nav>{nav}</nav></div></header>
<main class="wrap">
{body}
</main>
<footer class="site"><div class="wrap">
<p>{e(cfg['name'])} &mdash; {e(cfg['affiliation'])}.
ORCID <a href="https://orcid.org/{e(cfg['orcid'])}">{e(cfg['orcid'])}</a>.</p>
<p>Updated {e(asof)}. <a href="/api/publications.json">JSON</a> &middot;
<a href="/api/publications.csv">CSV</a> &middot;
<a href="/publications.bib">BibTeX</a> &middot;
<a href="/sitemap.xml">Sitemap</a> &middot;
<a href="/llms.txt">llms.txt</a></p>
</div></footer>
</body>
</html>
"""


# ------------------------------------------------------------------ metadata
def scholar_tags(cfg, r: dict, show_abstract: bool) -> str:
    """Google Scholar bibliographic meta tags (v2 section 6)."""
    t = [f'<meta name="citation_title" content="{e(r["title"])}">']
    for a in r["authors"]:
        t.append(f'<meta name="citation_author" content="{e(a)}">')
    if r["journal"]:
        t.append(f'<meta name="citation_journal_title" content="{e(r["journal"])}">')
    if r["journal_iso"]:
        t.append(f'<meta name="citation_journal_abbrev" content="{e(r["journal_iso"])}">')
    if r["issn"]:
        t.append(f'<meta name="citation_issn" content="{e(r["issn"])}">')
    if r["volume"]:
        t.append(f'<meta name="citation_volume" content="{e(r["volume"])}">')
    if r["issue"]:
        t.append(f'<meta name="citation_issue" content="{e(r["issue"])}">')
    if r["pages"]:
        parts = re.split(r"[-–]", r["pages"])
        t.append(f'<meta name="citation_firstpage" content="{e(parts[0])}">')
        if len(parts) > 1 and parts[1]:
            t.append(f'<meta name="citation_lastpage" content="{e(parts[1])}">')
    datestr = r["pub_date"] or r["year"]
    if datestr:
        t.append(f'<meta name="citation_publication_date" content="{e(datestr.replace("-", "/"))}">')
    if r["doi"]:
        t.append(f'<meta name="citation_doi" content="{e(r["doi"])}">')
    if r["pmid"]:
        t.append(f'<meta name="citation_pmid" content="{e(r["pmid"])}">')
    base = cfg["site_url"].rstrip("/")
    t.append(f'<meta name="citation_abstract_html_url" '
             f'content="{e(base)}/publications/{e(r["slug"])}/">')
    pdf = next((u["url"] for u in r["full_text_urls"]
                if u["style"].upper() == "PDF"
                and u["availability"].lower().startswith(("open", "free"))), "")
    if pdf:
        t.append(f'<meta name="citation_pdf_url" content="{e(pdf)}">')
    if show_abstract and r["abstract"]:
        t.append(f'<meta name="citation_abstract" content="{e(r["abstract"][:4000])}">')
    return "\n".join(t) + "\n"


def bibtex(r: dict) -> str:
    first = (r["authors"][0].split()[-1] if r["authors"] else "anon").lower()
    key = re.sub(r"[^a-z0-9]", "", first) + (r["year"] or "")
    authors = " and ".join(r["authors"]) or r["author_string"]
    fields = [("author", authors), ("title", r["title"]), ("journal", r["journal"]),
              ("year", r["year"]), ("volume", r["volume"]), ("number", r["issue"]),
              ("pages", r["pages"]), ("doi", r["doi"]),
              ("pmid", r["pmid"] or ""), ("issn", r["issn"])]
    body = "".join(f"  {k} = {{{v}}},\n" for k, v in fields if v)
    return "@article{" + key + "_" + (str(r["pmid"]) or r["slug"][:12]) + ",\n" + body + "}\n"


def ris(r: dict) -> str:
    L = ["TY  - JOUR"]
    L += [f"AU  - {a}" for a in r["authors"]]
    L.append(f"TI  - {r['title']}")
    if r["journal"]:
        L.append(f"JO  - {r['journal']}")
    for tag, val in (("PY", r["year"]), ("VL", r["volume"]), ("IS", r["issue"]),
                     ("SP", r["pages"]), ("SN", r["issn"]), ("DO", r["doi"])):
        if val:
            L.append(f"{tag}  - {val}")
    L.append("ER  - ")
    return "\n".join(L) + "\n"


def render_summary(md: str) -> str:
    """Minimal Markdown for hand-written summary files: headings, paragraphs, lists.

    Everything is escaped, so a summary file cannot inject markup into the page.
    """
    out, inlist = [], False
    for ln in md.splitlines():
        s = ln.strip()
        if not s:
            if inlist:
                out.append("</ul>")
                inlist = False
            continue
        if s.startswith("### "):
            if inlist:
                out.append("</ul>")
                inlist = False
            out.append(f"<h3>{e(s[4:])}</h3>")
        elif s.startswith("## "):
            if inlist:
                out.append("</ul>")
                inlist = False
            out.append(f"<h2>{e(s[3:])}</h2>")
        elif s.startswith("# "):
            if inlist:
                out.append("</ul>")
                inlist = False
            out.append(f"<h2>{e(s[2:])}</h2>")
        elif s.startswith(("- ", "* ")):
            if not inlist:
                out.append("<ul>")
                inlist = True
            out.append(f"<li>{e(s[2:])}</li>")
        else:
            if inlist:
                out.append("</ul>")
                inlist = False
            out.append(f"<p>{e(s)}</p>")
    if inlist:
        out.append("</ul>")
    return "\n".join(out)
