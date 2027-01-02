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
CSS = """:root{color-scheme:dark;--bg:#08090a;--panel:#0f1011;--hover:#16181b;--ink:#f7f8f8;--text:#d0d6e0;--mut:#8a8f98;
--line:#23252a;--acc:#98a2f7;--brand:#5e6ad2}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:5rem}
body{margin:0;background:var(--bg);color:var(--text);-webkit-font-smoothing:antialiased;
font:16px/1.65 Inter,"Inter Variable",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:68rem;margin:0 auto;padding:3rem 1.5rem 5rem}
a{color:var(--acc);text-decoration:none}
a:hover{text-decoration:underline}
a:focus-visible{outline:2px solid var(--acc);outline-offset:3px;border-radius:4px}
pre,dd,td{overflow-wrap:anywhere}
header.site{position:sticky;top:0;z-index:9;background:rgba(8,9,10,.85);backdrop-filter:blur(14px);
border-bottom:1px solid var(--line)}
header.site .wrap{padding:.8rem 1.5rem;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.4rem 2rem}
.brand{color:var(--ink);font-weight:600;letter-spacing:-.01em}
.brand:hover{text-decoration:none}
nav{display:flex;flex-wrap:wrap;gap:.15rem}
nav a{color:var(--mut);font-size:.875rem;font-weight:500;padding:.3rem .7rem;border-radius:6px}
nav a:hover,nav a[aria-current]{color:var(--ink);background:var(--hover);text-decoration:none}
h1,h2,h3{color:var(--ink);text-wrap:balance}
h1{font-size:clamp(1.75rem,3.6vw,2.5rem);font-weight:600;line-height:1.18;letter-spacing:-.022em;margin:.75rem 0 1rem}
h2{font-size:1.3rem;font-weight:600;letter-spacing:-.014em;margin:3.25rem 0 1rem}
h3{font-size:1rem;font-weight:600;margin:1.6rem 0 .4rem}
p,main>ul{max-width:48rem}
.meta{color:var(--mut);font-size:.875rem}
.lede{font-size:1.13rem;line-height:1.6;color:var(--mut);max-width:46rem}
.role{color:var(--mut);margin:.2rem 0 1rem}
.retr{color:#ff8b7b}
.hero{padding:4rem 0 1rem}
.hero h1{font-size:clamp(2.4rem,6.5vw,4rem);line-height:1.05;letter-spacing:-.035em;margin:1rem 0 1.25rem}
.eyebrow{display:inline-block;color:var(--text);font-size:.82rem;font-weight:500;border:1px solid var(--line);
background:var(--panel);border-radius:999px;padding:.25rem .85rem;margin:0}
.btns{display:flex;flex-wrap:wrap;gap:.7rem;margin:1.75rem 0 0}
.btn{font-size:.94rem;font-weight:500;padding:.55rem 1.1rem;border-radius:8px;border:1px solid var(--line);
background:var(--panel);color:var(--ink)}
.btn:hover{background:var(--hover);text-decoration:none}
.btn.main{background:var(--brand);border-color:var(--brand);color:#fff}
.btn.main:hover{background:#6b77de}
ul.stats{list-style:none;padding:0;max-width:none;display:grid;grid-template-columns:repeat(auto-fit,minmax(9rem,1fr));
margin:3.5rem 0 0;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
ul.stats li{color:var(--mut);font-size:.875rem;padding:1.3rem 1.5rem}
ul.stats b{display:block;font-size:2rem;font-weight:600;line-height:1.2;letter-spacing:-.03em;color:var(--ink);
font-variant-numeric:tabular-nums}
ul.plain{list-style:none;padding:0;max-width:none;border-top:1px solid var(--line)}
ul.plain li{padding:.95rem .75rem;border-bottom:1px solid var(--line);transition:background .15s}
ul.plain li:hover{background:var(--panel)}
ul.plain a{color:var(--ink);font-weight:500}
ul.cards{list-style:none;padding:0;max-width:none;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,19rem),1fr));gap:1rem}
ul.cards li{border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:1.4rem 1.5rem;transition:border-color .15s,background .15s}
ul.cards li:hover{border-color:#3a3d45;background:var(--hover)}
ul.cards a{display:inline-block;color:var(--ink);font-weight:600;line-height:1.45;margin-bottom:.4rem}
table{border-collapse:collapse;width:100%;margin:1.25rem 0;font-size:.94rem}
th,td{border-bottom:1px solid var(--line);padding:.75rem .8rem;text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:500}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.tag{display:inline-block;border:1px solid var(--line);border-radius:999px;background:var(--panel);
padding:.2rem .75rem;margin:.2rem .2rem .2rem 0;font-size:.84rem;color:var(--text)}
.tag:hover{border-color:#3a3d45;background:var(--hover);color:var(--ink);text-decoration:none}
.note,.warn{border:1px solid var(--line);border-left:3px solid var(--brand);border-radius:8px;background:var(--panel);
padding:.9rem 1.1rem;margin:1.25rem 0;font-size:.94rem}
.warn{border-left-color:#e5a13b}
.summary{border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:1.5rem 1.75rem;margin:2.5rem 0}
.summary h2{margin-top:0}
dl.bib{display:grid;grid-template-columns:9rem 1fr;margin:2rem 0;border-top:1px solid var(--line);font-size:.94rem}
dl.bib dt,dl.bib dd{margin:0;padding:.7rem 0;border-bottom:1px solid var(--line)}
dl.bib dt{color:var(--mut)}
code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
code{background:var(--panel);padding:.1rem .3rem;border-radius:4px;font-size:.9em}
pre{white-space:pre-wrap;background:var(--panel);border:1px solid var(--line);padding:1.1rem 1.25rem;border-radius:10px;font-size:.84rem}
footer.site{border-top:1px solid var(--line);color:var(--mut);font-size:.875rem}
footer.site .wrap{padding:2.25rem 1.5rem 3rem}
footer.site a{color:var(--text)}
@media(max-width:40rem){header.site{position:static}.wrap{padding-top:2rem}.hero{padding-top:1.5rem}dl.bib{grid-template-columns:1fr}
dl.bib dt{border:0;padding-bottom:0}dl.bib dd{padding-top:.1rem}.summary{padding:1.25rem}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}*{transition:none!important}}
@media print{:root{color-scheme:light;--bg:#fff;--panel:#fff;--ink:#000;--text:#111;--mut:#444;--line:#ccc;--acc:#000}
header.site{position:static}}
"""

NAV = [("/", "Home"), ("/publications/", "Publications"), ("/guides/", "Guides"), ("/projects/", "Projects"), ("/questions/", "Questions"), ("/research/", "Research"),
       ("/topics/", "Topics"), ("/about/", "About"), ("/contact/", "Contact")]


def clip(s: str, n: int) -> str:
    """Shorten to at most n characters without cutting a word."""
    s = s.strip()
    return s if len(s) <= n else s[:n - 3].rsplit(" ", 1)[0].rstrip(" ,;:.") + "..."


def social_tags(cfg, url, title, description, kind) -> str:
    """Open Graph and Twitter Card tags, used for previews when a link is shared."""
    img = cfg["site_url"].rstrip("/") + "/social-card.png"
    og = [("og:type", kind), ("og:site_name", cfg["name"]), ("og:title", title), ("og:description", description),
          ("og:url", url), ("og:image", img), ("og:image:width", "1200"), ("og:image:height", "630"),
          ("og:image:alt", f"{cfg['name']}, {cfg['role_public']}")]
    tw = [("twitter:card", "summary_large_image"), ("twitter:title", title), ("twitter:description", description),
          ("twitter:image", img)]
    return "".join(f'<meta property="{k}" content="{e(v)}">\n' for k, v in og) + "".join(
        f'<meta name="{k}" content="{e(v)}">\n' for k, v in tw)


def page(cfg, *, path, title, body, description="", head_extra="", jsonld=None,
         asof="", social_title="", kind="website") -> str:
    """Render one complete HTML document."""
    base = cfg["site_url"].rstrip("/")
    here = "/" + path.strip("/").split("/")[0] + "/" if path != "/" else "/"
    nav = "".join(f'<a href="{u}"{" aria-current=true" if u == here else ""}>{t}</a>' for u, t in NAV)
    if path == "/":
        website = {"@context": "https://schema.org", "@type": "WebSite",
                   "@id": base + "/#website", "url": base + "/",
                   "name": cfg["name"] + " — AI Researcher and Periodontist",
                   "inLanguage": "en", "publisher": {"@id": base + "/#person"}}
        jsonld = (jsonld if isinstance(jsonld, list) else [jsonld] if jsonld else []) + [website]
    robots = ("noindex, follow" if path == "/404.html" else
              "index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1")
    ld = ""
    if jsonld:
        ld = ('<script type="application/ld+json">'
              + json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/") + "</script>\n")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#08090a">
<meta name="robots" content="{robots}">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(base + path)}">
<link rel="alternate" type="application/rss+xml" title="New publications" href="{e(base)}/feed.xml">
{social_tags(cfg, base + path, social_title or title, clip(description, 200), kind)}<style>{CSS}</style>
{head_extra}{ld}</head>
<body>
<header class="site"><div class="wrap"><a class="brand" href="/">{e(cfg['name'])}</a><nav>{nav}</nav></div></header>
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
    if r["journal"] and r["kind"] != "Dataset":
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
    fields = [("author", authors), ("title", r["title"]), ("publisher" if r["kind"] == "Dataset" else "journal", r["journal"]),
              ("year", r["year"]), ("volume", r["volume"]), ("number", r["issue"]),
              ("pages", r["pages"]), ("doi", r["doi"]),
              ("pmid", r["pmid"] or ""), ("issn", r["issn"])]
    body = "".join(f"  {k} = {{{v}}},\n" for k, v in fields if v)
    return ("@misc{" if r["kind"] == "Dataset" else "@article{") + key + "_" + (str(r["pmid"]) or r["slug"][:12]) + ",\n" + body + "}\n"


def ris(r: dict) -> str:
    L = ["TY  - DATA" if r["kind"] == "Dataset" else "TY  - JOUR"]
    L += [f"AU  - {a}" for a in r["authors"]]
    L.append(f"TI  - {r['title']}")
    if r["journal"]:
        L.append(("PB" if r["kind"] == "Dataset" else "JO") + "  - " + r["journal"])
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
