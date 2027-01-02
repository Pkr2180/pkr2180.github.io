#!/usr/bin/env python3
"""
Build the static publication catalogue from data/works.json.

    python collect_works.py          refresh data/works.json from the open sources
    python build_site.py --check     build site/ and run the launch checks

Output depends only on the data and config, so an unchanged record produces an
unchanged site, and each page's "updated" date is the day its content changed.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from sitelib import (abstract_blocks, abstract_html, abstract_text, bibtex, clip, e, page,
                     render_summary, ris, scholar_tags, slugify, write)

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config" / "profile.json"
SUMMARIES = ROOT / "content" / "summaries"
PROJECTS = ROOT / "content" / "projects.json"
GUIDES = ROOT / "content" / "guides.json"
AI = re.compile(r"learning|artificial intelligence|\bAI\b|neural|network|transformer|language model|boost|bert|regression|"
                r"digital twin|random forest|DQN|SqueezeNet|ResNet|predict|autoencoder", re.I)
WORKS = ROOT / "data" / "works.json"
OUT = ROOT / "site"
SELF = re.compile(r"\bP(radeep)?\b.*\bYadalam\b|\bYadalam,?\s+(Pradeep|P\.?\s?K?)\b", re.I)


# terms too general to help anyone find a paper
GENERIC = set("""humans|female|male|adult|aged|middle aged|young adult|animals|genes|algorithms|computational biology|
drugs|dental|pain|regeneration|oncology|clinical data|inflammation|gene expression|biomarkers|therapeutic target|
early diagnosis|prognostic factors|mouth diseases|neural network prediction|machine learning prediction|
ethical considerations|adolescent|child|mice|rats|
chronic inflammation|automated diagnosis|cytokines|gingiva|protein sequences|periodontal infection""".replace("\n", "").split("|"))
SAME = {"micrornas": "microrna", "autoencoder": "autoencoders", "hub gene": "hub genes",
        "periodontal diseases": "periodontal disease", "dental radiography": "dental radiographs",
        "neural networks, computer": "artificial neural networks", "drug resistance, bacterial": "antibiotic resistance",
        "molecular docking simulation": "molecular docking", "protein-ligand docking": "molecular docking",
        "clinical attachment loss": "clinical attachment level", "covid-19 pandemic": "covid-19",
        "transformer": "transformer models", "transformers": "transformer models", "mouth neoplasms": "oral cancer",
        "dental scaling": "scaling and root planing", "protein interaction maps": "protein-protein interaction network",
        "graph neural network": "graph neural networks", "large language model": "large language models",
        "wnt/\u03b2-catenin signaling": "wnt signaling", "cone beam computed tomography": "cone-beam computed tomography"}
UPPER = {"bert": "BERT", "covid-19": "COVID-19", "sars-cov-2": "SARS-CoV-2", "ace2": "ACE2", "protbert": "ProtBERT",
         "lightgbm": "LightGBM", "adaboost": "AdaBoost", "squeezenet": "SqueezeNet", "microrna": "MicroRNA",
         "nf-\u03bab signaling": "NF-\u03baB signaling", "tnf-\u03b1": "TNF-\u03b1", "il-1\u03b2": "IL-1\u03b2",
         "b-cell epitopes": "B-cell epitopes", "t cell epitopes": "T cell epitopes"}


def label(t):
    return UPPER.get(t) or t[:1].upper() + t[1:]


def topics_of(works):
    """Topic -> papers, for specific topics shared by three or more papers."""
    idx = {}
    for i, r in enumerate(works):
        r["terms"] = {SAME.get(k, k) for k in (x.strip().lower() for x in r["keywords"] + r["mesh"] + r["topics"])}
        for t in r["terms"] - GENERIC:
            idx.setdefault(t, set()).add(i)
    for t in [t for t in idx if t + "s" in idx]:             # singular and plural are one topic
        idx[t + "s"] |= idx.pop(t)
    idx = {t: s for t, s in idx.items() if len(s) >= 3}
    for t, s in idx.items():                 # a paper naming the topic in its title belongs too
        if len(t) > 4:
            rx = re.compile(r"\b" + re.escape(t.rstrip("s")) + r"s?\b", re.I)
            s |= {i for i, r in enumerate(works) if rx.search(r["title"])}
    out = {}
    for t, s in sorted(idx.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(s) >= 3 and not any(len(s & o) / len(s | o) >= 0.8 for o in out.values()):
            out[t] = s
    return out


def load():
    d = json.loads(WORKS.read_text(encoding="utf-8"))
    skip = json.loads(CONFIG.read_text(encoding="utf-8")).get("exclude_dois", [])
    d["works"] = [r for r in d["works"] if r["doi"] not in skip]
    for r in d["works"]:
        # DataCite identifies this concept DOI as a dataset, even if an index calls it an article.
        if r["doi"] == "10.5281/zenodo.25825346":
            r["kind"] = "Dataset"
            r["updated"] = max(r["updated"], "2027-01-02")
        # Some Crossref abstracts split the heading across small-cap tags.
        raw = re.sub(r"^\s*<jats:title>\s*A\s*<jats:sc>BSTRACT</jats:sc>\s*</jats:title>", "", r["abstract_raw"] or "")
        r["abstract_blocks"] = abstract_blocks(raw) if r["abstract_ok"] else []
        r["abstract"] = abstract_text(r["abstract_blocks"])
        r["author_string"] = ", ".join(r["authors"])
        r["summary"] = ""
        sf = SUMMARIES / f"{r['slug']}.md"
        if sf.exists():                      # first line is "Updated: YYYY-MM-DD"
            first, _, r["summary"] = sf.read_text(encoding="utf-8").partition("\n")
            r["updated"] = max(r["updated"], re.fullmatch(r"Updated: (\d{4}-\d\d-\d\d)", first.strip())[1])
    return d["collected"], d["works"]


def summary_text(r) -> str:
    """The summary as one line of plain text, without its title."""
    L = [re.sub(r"^(#+|-)\s+", "", x.strip()) for x in r["summary"].splitlines()
         if x.strip() and not x.startswith("## ")]
    return " ".join(L)


def cites(r) -> int:
    return max(r["cited_openalex"] or 0, r["cited_epmc"] or 0)


def cite_line(r) -> str:
    c = [f"{n} ({s})" for n, s in ((r["cited_openalex"], "OpenAlex"), (r["cited_epmc"], "Europe PMC"))
         if n]
    return ", ".join(c)


def citation_text(r) -> str:
    a = ", ".join(r["authors"][:6]) + (" et al" if len(r["authors"]) > 6 else "")
    if r["kind"] == "Dataset":
        return f"{a}. {r['title']} [dataset]. {r['journal']}, {r['year']}. https://doi.org/{r['doi']}"
    v = r["volume"] + (f"({r['issue']})" if r["issue"] else "") + (f":{r['pages']}" if r["pages"] else "")
    return (f"{a}. {r['title']}. {r['journal']}. {r['year']}" + (f";{v}" if v else "") + "."
            + (f" https://doi.org/{r['doi']}" if r["doi"] else ""))


def item(r, year=False, question=False) -> str:
    bits = [e(r["journal"])] + ([e(r["year"])] if year else [])
    if r["kind"] != "Journal article":
        bits.append(e(r["kind"]))
    if r["is_open_access"]:
        bits.append("Open access")
    if cites(r) and not r["retracted"]:
        bits.append(f"Cited by {cites(r)}")
    flag = '<strong class="retr">Retracted</strong> ' if r["retracted"] else ""
    q = f'{e(r["question"])}<br>' if question else ""
    return (f'<li>{flag}{q}<a href="/publications/{e(r["slug"])}/">{e(r["title"])}</a><br>'
            f'<span class="meta">{" &middot; ".join(b for b in bits if b)}</span></li>')


def guide_sections(g, good):
    """Papers whose title fits the guide, each placed in the first section it matches."""
    rx = lambda p: re.compile(p, re.I)
    must, no = rx(r"\b(?:" + g["must"] + ")"), rx(g["not"]) if g.get("not") else None
    L = [r for r in good if r["kind"] not in ("Letter or commentary", "Software", "Dataset") and must.search(r["title"])
         and not (no and no.search(r["title"])) and (not g.get("ai") or AI.search(r["title"]))]
    out, used = [], set()
    for name, pat in g["sections"]:
        S = [r for r in L if r["slug"] not in used and rx(pat).search(r["title"])]
        used |= {r["slug"] for r in S}
        if S:
            out.append((name, sorted(S, key=lambda r: (r["year"], r["pub_date"]), reverse=True)))
    return out


def project_item(p) -> str:
    return (f'<li>{e(p["question"])}<br><a href="/projects/{e(p["repo"])}/">{e(p["title"])}</a><br>'
            f'<span class="meta">Open code and results{" &middot; " + e(p["license"]) if p["license"] else ""}</span></li>')


def build(cfg):
    asof, works = load()
    base = cfg["site_url"].rstrip("/")
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    good = [r for r in works if not r["retracted"]]
    asked = {x["doi"]: x["question"] for x in cfg.get("focus_papers", [])}
    for r in works:
        r["question"] = asked.get(r["doi"], "")
        if r["question"]:
            r["updated"] = max(r["updated"], cfg["focus_updated"])
    focus = [r for d in asked for r in good if r["doi"] == d]
    for r in works:
        hay = " ".join(r["keywords"] + r["mesh"] + r["topics"] + [r["title"]]).lower()
        r["themes"] = [t["slug"] for t in cfg["themes"] if re.search(
            r"\b(" + "|".join(map(re.escape, t["match"])) + r")(s|es)?\b", hay)]
    theme = {t["slug"]: t for t in cfg["themes"]}
    topics = topics_of(good)
    for i, r in enumerate(good):
        r["topic_pages"] = [t for t, s in topics.items() if i in s]
    for r in good:
        # focus papers rank higher, but only among papers that share a topic
        sc = [(sum(1 / len(topics[t]) for t in set(r["topic_pages"]) & set(o["topic_pages"])) * (2 if o["question"] else 1), o)
              for o in good if o is not r]
        r["related"] = [o for v, o in sorted(sc, key=lambda x: -x[0])[:5] if v > 0]
    pj = json.loads(PROJECTS.read_text(encoding="utf-8"))
    gd = json.loads(GUIDES.read_text(encoding="utf-8"))
    projects, guides = pj["projects"], gd["guides"]
    for p in projects:
        p.setdefault("updated", pj["updated"])
        p.setdefault("year", p["updated"][:4])
        p["url"] = f"https://github.com/Pkr2180/{p['repo']}"
        p["paper"] = next((r for r in good if p.get("doi") and r["doi"] == p["doi"]), None)
    pages = []

    credentials = "MDS, PhD"
    profile_name = f"Dr. {cfg['name']}, {credentials}"
    person = {
        "@context": "https://schema.org", "@type": "Person", "@id": base + "/#person",
        "name": cfg["name"], "alternateName": cfg["name_variants"],
        "honorificPrefix": "Dr.", "honorificSuffix": credentials, "identifier": f"https://orcid.org/{cfg['orcid']}",
        "email": cfg["contact_email"], "url": base + "/", "description": cfg["bio_full"], "jobTitle": cfg["role_public"],
        "knowsAbout": ["Artificial intelligence", "Machine learning", "Computer vision", "Graph neural networks", "Language models", "Clinical prediction", "Bioinformatics", "Periodontics"] + [t["title"] for t in cfg["themes"]],
        "affiliation": {"@type": "Organization", "name": cfg["affiliation"],
                        "sameAs": cfg["affiliation_ror"]},
        "sameAs": [s["url"] for s in cfg["same_as"] if s.get("verified") and s.get("url")],
    }

    def out(path, title, body, desc, ld=None, head="", lastmod=asof, **social):
        write(OUT / path.strip("/") / "index.html",
              page(cfg, path=path, title=title, body="\n".join(body), description=desc,
                   jsonld=ld, head_extra=head, asof=max(asof, lastmod), **social))
        pages.append((path, lastmod))

    # ------------------------------------------------------- one page per paper
    for r in works:
        path = f"/publications/{r['slug']}/"
        b = ['<p class="meta"><a href="/">Home</a> &rsaquo; <a href="/publications/">Publications</a></p>',
             f"<h1>{e(r['title'])}</h1>"]
        if r["question"]:
            b.append(f'<p class="lede">{e(r["question"])}</p>')
        if r["retracted"]:
            n = next((x for x in r["notices"] if x["type"] == "retraction"), None)
            b.append('<div class="warn"><strong>This article has been retracted by the publisher.</strong> '
                     'It is listed for completeness and should not be cited as evidence.'
                     + (f' <a href="https://doi.org/{e(n["doi"])}">Read the retraction notice</a>.' if n else "")
                     + "</div>")
        for x in r["notices"]:
            if x["type"] != "retraction":
                b.append(f'<div class="note">The publisher has issued a notice for this article '
                         f'({e((x["type"] or "update").replace("_", " "))}): '
                         f'<a href="https://doi.org/{e(x["doi"])}">read it here</a>.</div>')
        det = r["volume"] + (f"({r['issue']})" if r["issue"] else "") + (f":{r['pages']}" if r["pages"] else "")
        b.append('<dl class="bib">')
        b.append(f"<dt>Authors</dt><dd>{e(r['author_string'])}</dd>")
        b.append(f"<dt>Published in</dt><dd>{e(' '.join(x for x in (r['journal'], r['year'], det) if x))}</dd>")
        if r["doi"]:
            b.append(f'<dt>DOI</dt><dd><a href="https://doi.org/{e(r["doi"])}">https://doi.org/{e(r["doi"])}</a></dd>')
        ids = []
        if r["pmid"]:
            ids.append(f'<a href="https://pubmed.ncbi.nlm.nih.gov/{e(r["pmid"])}/">PubMed {e(r["pmid"])}</a>')
        if r["pmcid"]:
            ids.append(f'<a href="https://pmc.ncbi.nlm.nih.gov/articles/{e(r["pmcid"])}/">{e(r["pmcid"])}</a>')
        if ids:
            b.append(f"<dt>Identifiers</dt><dd>{' &middot; '.join(ids)}</dd>")
        acc = "Open access" if r["is_open_access"] else ""
        b.append(f"<dt>Type</dt><dd>{e(r['kind'])}{' &middot; ' + acc if acc else ''}"
                 f"{' &middot; ' + e(r['license']) if r['license'] else ''}</dd>")
        if cite_line(r) and not r["retracted"]:
            b.append(f"<dt>Cited by</dt><dd>{e(cite_line(r))}</dd>")
        b.append("</dl>")

        if r["doi"] == "10.5281/zenodo.25825346":
            b.append('<h2>Which DOI should I cite?</h2><p>The DOI above covers all versions. '
                     'If you used version 1.0, cite <a href="https://doi.org/10.5281/zenodo.25825347">the version 1.0 dataset</a>. '
                     'The <a href="/projects/PerioMV-Bench/">benchmark page</a> includes version-specific citation files, code and results. '
                     'All images in the benchmark are simulated. Performance on patient radiographs remains untested.</p>')
        if r["summary"]:
            b.append('<section class="summary">' + render_summary(r["summary"]) + "</section>")
        if r["abstract"]:
            b += ["<h2>Abstract</h2>", abstract_html(r["abstract_blocks"])]
        elif r["doi"]:
            b += ["<h2>Abstract</h2>",
                  f'<p>Read the abstract at the <a href="https://doi.org/{e(r["doi"])}">publisher</a>.</p>']
        if r["keywords"]:
            b.append("<h2>Keywords</h2><p>" + " ".join(
                f'<a class="tag" href="/keywords/#kw-{e(slugify(k))}">{e(k)}</a>' for k in r["keywords"]) + "</p>")
        if r["mesh"]:
            b.append(f'<p class="meta">MeSH terms: {e(", ".join(r["mesh"]))}</p>')
        if r["topics"]:
            b.append(f'<p class="meta">Topics (OpenAlex): {e(", ".join(r["topics"]))}</p>')
        if r.get("topic_pages"):
            b.append("<h2>Topics</h2><p>" + " ".join(
                f'<a class="tag" href="/topics/{slugify(t)}/">{e(label(t))}</a>' for t in r["topic_pages"]) + "</p>")
        if r["themes"]:
            b.append("<h2>Research themes</h2><p>" + " ".join(
                f'<a class="tag" href="/research/{s}/">{e(theme[s]["title"])}</a>' for s in r["themes"]) + "</p>")
        links = [f'<li><a href="{e(u["url"])}">{e(u["site"] or "Full text")}</a>'
                 f'{" (PDF)" if u["style"].lower() == "pdf" else ""}</li>' for u in r["full_text_urls"]]
        if links:
            b.append("<h2>Full text</h2><ul>" + "".join(links) + "</ul>")
        b += ["<h2>Cite this work</h2>", f"<p>{e(citation_text(r))}</p>", f"<pre>{e(bibtex(r))}</pre>",
              f'<p><a href="{path}citation.bib">BibTeX</a> &middot; <a href="{path}citation.ris">RIS</a></p>']

        for p in projects:
            if p["paper"] is r:
                b.append(f'<h2>Code and data</h2><p><a href="/projects/{p["repo"]}/">{e(p["title"])}</a></p>')
        if r.get("related"):
            b += ["<h2>Related publications</h2>", '<ul class="plain">', *(item(x, True) for x in r["related"]), "</ul>"]

        ld = {k: v for k, v in {
            "@context": "https://schema.org",
            "@type": {"Dataset": "Dataset", "Book chapter": "Chapter", "Software": "SoftwareSourceCode"}.get(r["kind"], "ScholarlyArticle"),
            "headline": r["title"], "name": r["title"],
            "author": [{"@type": "Person", "name": a,
                        **({"@id": base + "/#person", "identifier": f"https://orcid.org/{cfg['orcid']}"}
                           if SELF.search(a) else {})} for a in r["authors"]],
            "datePublished": r["pub_date"] or r["year"],
            "isPartOf": {"@type": "Periodical", "name": r["journal"],
                         **({"issn": r["issn"]} if r["issn"] else {})} if r["journal"] and r["kind"] != "Dataset" else None,
            "url": base + path, "sameAs": f"https://doi.org/{r['doi']}" if r["doi"] else None,
            "identifier": [{"@type": "PropertyValue", "propertyID": p, "value": v} for p, v in
                           (("DOI", r["doi"]), ("PMID", r["pmid"]), ("PMCID", r["pmcid"])) if v] or None,
            "keywords": ", ".join(r["keywords"] or r["topics"]) or None,
            "isAccessibleForFree": r["is_open_access"], "license": r["license"] or None,
            "abstract": r["abstract"] or None,
            "creativeWorkStatus": "Retracted" if r["retracted"] else None,
        }.items() if v is not None}
        if r["kind"] == "Dataset":
            ld["creator"] = ld.pop("author")
            ld["name"] = r["title"]
            ld["description"] = r["abstract"] or r["title"]
            ld["publisher"] = {"@type": "Organization", "name": r["journal"]}
        crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": n, "item": base + u} for i, (n, u) in enumerate(
                (("Home", "/"), ("Publications", "/publications/"), (r["title"], path)), 1)]}
        descriptions = {
            "10.4317/jced.64735": "PerioFM-Calib detected 72 of 75 severe bone-loss images but flagged 71 of 75 below the threshold. See the test design and limits of this dental AI model.",
            "10.4317/jced.64651": "Five studies with 832 observations contributed to pooled estimates for AI detection of periodontal bone loss. See why clinical readiness remains uncertain.",
        }
        desc = (descriptions.get(r["doi"]) if not r["retracted"] else None) or clip(r["abstract"], 280) or f"{r['title']}. {r['journal']} {r['year']}."
        out(path, ("Retracted: " if r["retracted"] else "") + f"{r['title']} | {cfg['name']}", b, desc, [ld, crumbs],
            scholar_tags(cfg, r, bool(r["abstract"])), r["updated"], kind="article",
            social_title=("Retracted: " if r["retracted"] else "") + r["title"])
        write(OUT / path.strip("/") / "citation.bib", bibtex(r))
        write(OUT / path.strip("/") / "citation.ris", ris(r))

    # ------------------------------------------------------- publications index
    years = sorted({r["year"] for r in works}, reverse=True)
    n_oa = sum(r["is_open_access"] for r in good)
    b = ["<h1>Publications</h1>",
         f'<p class="lede">{len(works)} catalogue records, newest first. {n_oa} are open access.</p>',
         "<p>" + " ".join(f'<a class="tag" href="#y{y}">{y}</a>' for y in years) + "</p>",
         '<p><a href="/topics/">Browse by topic</a> &middot; <a href="/keywords/">Browse by keyword</a> &middot; <a href="/research/">Browse by theme</a> &middot; '
         '<a href="/resources/">Download the full list</a></p>']
    for y in years:
        L = [r for r in works if r["year"] == y]
        b += [f'<h2 id="y{y}">{y} <span class="meta">({len(L)})</span></h2>', '<ul class="plain">',
              *map(item, L), "</ul>"]
    out("/publications/", f"Publications | {cfg['name']}", b,
        f"{len(works)} catalogue records by {cfg['name']}, with DOIs, keywords and open-access links.",
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Publications",
         "url": base + "/publications/", "about": {"@id": base + "/#person"},
         "mainEntity": {"@type": "ItemList", "numberOfItems": len(works), "itemListElement": [
             {"@type": "ListItem", "position": i, "url": f"{base}/publications/{r['slug']}/", "name": r["title"]}
             for i, r in enumerate(works, 1)]}})

    # ---------------------------------------------------------------- keywords
    kw = {}
    for r in good:
        for k in {x.lower(): 1 for x in r["keywords"]}:
            kw.setdefault(k, []).append(r)
    b = ["<h1>Keywords</h1>", f'<p class="lede">{len(kw)} author keywords and the papers that use them.</p>']
    for k in sorted(kw):
        b.append(f'<h3 id="kw-{e(slugify(k))}">{e(k)}</h3><ul>' + "".join(
            f'<li><a href="/publications/{e(r["slug"])}/">{e(r["title"])}</a> ({r["year"]})</li>'
            for r in kw[k]) + "</ul>")
    out("/keywords/", f"Keywords | {cfg['name']}", b, f"Keyword index to the publications of {cfg['name']}.")

    # ------------------------------------------------------------------ topics
    for t, s in topics.items():
        L = sorted((good[i] for i in s), key=lambda r: (r["year"], r["pub_date"]), reverse=True)
        near = sorted((o for o in topics if o != t and topics[o] & s), key=lambda o: -len(topics[o] & s))[:8]
        path = f"/topics/{slugify(t)}/"
        out(path, f"{label(t)}: publications by {cfg['name']}",
            [f"<h1>{e(label(t))}</h1>", f'<p class="lede">{len(L)} publications by Dr. {e(cfg["name"])} on this topic.</p>',
             '<ul class="plain">', *(item(r, True) for r in L), "</ul>", "<h2>Related topics</h2><p>" + " ".join(
                 f'<a class="tag" href="/topics/{slugify(o)}/">{e(label(o))}</a>' for o in near) + "</p>"],
            f"{len(L)} publications by {cfg['name']} on {label(t)}, including: " + "; ".join(r["title"] for r in L[:3]),
            {"@context": "https://schema.org", "@type": "CollectionPage", "name": label(t), "url": base + path,
             "about": label(t), "author": {"@id": base + "/#person"}, "hasPart": [
                 {"@type": "Dataset" if r["kind"] == "Dataset" else "ScholarlyArticle", "name": r["title"], "url": f"{base}/publications/{r['slug']}/",
                  **({"sameAs": f"https://doi.org/{r['doi']}"} if r["doi"] else {})} for r in L]},
            lastmod=max(r["updated"] for r in L))
    out("/topics/", f"Topics | {cfg['name']}", ["<h1>Topics</h1>",
        f'<p class="lede">{len(topics)} topics covered by three or more publications.</p>', "<p>" + " ".join(
            f'<a class="tag" href="/topics/{slugify(t)}/">{e(label(t))} ({len(topics[t])})</a>'
            for t in sorted(topics)) + "</p>", '<p><a href="/keywords/">Full author keyword index</a></p>'],
        "Topics: " + ", ".join(label(t) for t in list(topics)[:25]) + ".")

    # ------------------------------------------------------------------ themes
    b = ["<h1>Research themes</h1>", '<ul class="plain">']
    for t in cfg["themes"]:
        L = [r for r in good if t["slug"] in r["themes"]]
        b.append(f'<li><a href="/research/{t["slug"]}/">{e(t["title"])}</a> <span class="meta">({len(L)} papers)'
                 f'</span><br><span class="meta">{e(t["question"])}</span></li>')
        out(f"/research/{t['slug']}/", f"{t['title']} | {cfg['name']}",
            [f"<h1>{e(t['title'])}</h1>", f'<p class="lede">{e(t["question"])}</p>', '<ul class="plain">',
             *(item(r, True) for r in L), "</ul>"], t["question"])
    out("/research/", f"Research themes | {cfg['name']}", b + ["</ul>"],
        "; ".join(t["title"] for t in cfg["themes"]) + ".")

    # ---------------------------------------------------------------- projects
    gtitle = {g["slug"]: g["title"] for g in guides}
    linked = lambda t: re.sub(r"(https://[^\s;]+)", r'<a href="\1">\1</a>', e(t))
    for p in projects:
        path = f"/projects/{p['repo']}/"
        who = " and co-authors" if p.get("coauthors") else ""
        cite = (f"{cfg['name_initials_form']}{who}. {p['title']} [code]. GitHub; {p['year']}. "
                + (f"https://doi.org/{p['doi']}" if p.get("doi") else p["url"]))
        ds = p.get("dataset")
        dataset_ld = []
        if ds:
            link = "https://doi.org/" + ds["doi"]
            cite = f"{cfg['name_initials_form']}. {ds['title']} [dataset]. Zenodo, {p['year']}. {link}"
            dataset_ld.append({"@context": "https://schema.org", "@type": "Dataset", "name": ds["title"],
                "description": p["about"] + " " + p["result"], "identifier": link, "url": link,
                "creator": {"@type": "Person", "@id": base + "/#person", "name": cfg["name"]},
                "license": ds["license_url"], "version": ds["version"], "isAccessibleForFree": True})
            write(OUT / path.strip("/") / "citation.ris", "\n".join(["TY  - DATA", "AU  - Yadalam, Pradeep Kumar",
                "TI  - " + ds["title"], "PY  - " + p["year"], "PB  - Zenodo", "DO  - " + ds["doi"], "UR  - " + link, "ER  - ", ""]))
            write(OUT / path.strip("/") / "citation.bib", "@misc{YadalamPerioMV2026,\n" +
                "  author = {Yadalam, Pradeep Kumar},\n  title = {{" + ds["title"] + "}},\n  publisher = {Zenodo},\n" +
                "  year = {" + p["year"] + "},\n  doi = {" + ds["doi"] + "},\n  url = {" + link + "}\n}\n")
        p["cite"] = cite
        b = ['<p class="meta"><a href="/">Home</a> &rsaquo; <a href="/projects/">Projects</a></p>',
             f"<h1>{e(p['title'])}</h1>", f'<p class="lede">{e(p["question"])}</p>',
             f'<p class="btns"><a class="btn main" href="{e(p["url"])}">Open on GitHub</a></p>',
             f"<h2>What it is</h2><p>{e(p['about'])}</p>", f"<h2>What it found</h2><p>{e(p['result'])}</p>",
             '<dl class="bib">', f"<dt>Author</dt><dd>{e(cfg['name'])}{who}</dd>", f"<dt>Data</dt><dd>{linked(p['data'])}</dd>",
             f"<dt>Language</dt><dd>{e(p['language'])}</dd>",
             f"<dt>Licence</dt><dd>{e(p['license'])} (code)</dd>" if p["license"] else "",
             f'<dt>DOI</dt><dd><a href="https://doi.org/{p["doi"]}">https://doi.org/{p["doi"]}</a></dd>' if p.get("doi") else "",
             "<dt>Status</dt><dd>Published synthetic dataset and research code. For research and teaching only.</dd>" if ds else "<dt>Status</dt><dd>Research code.</dd>", "</dl>",
             "<h2>Keywords</h2><p>" + " ".join(f'<span class="tag">{e(k)}</span>' for k in p["keywords"]) + "</p>",
             "<h2>Cite the dataset</h2>" if ds else "<h2>Cite this project</h2>", f"<p>{linked(cite)}</p>" if ds else f"<p>{e(cite)}</p>",
             *([f'<p><a href="{path}citation.ris">Download RIS</a> · <a href="{path}citation.bib">Download BibTeX</a></p>',
                f'<p><a href="{p["url"]}/blob/main/results/leaderboard.csv">Compare model scores</a> · <a href="{p["url"]}/blob/main/docs/GUIDE_FOR_DENTAL_RESEARCHERS.md">Guide for dental researchers</a></p>'] if ds else []),
             "<h2>Related guides</h2><ul>" + "".join(
                 f'<li><a href="/guides/{x}/">{e(gtitle[x])}</a></li>' for x in p["guides"]) + "</ul>"]
        if p["paper"]:
            b.append(f'<p><a href="/publications/{p["paper"]["slug"]}/">Catalogue record for this software</a></p>')
        out(path, f"{p['title']} | {cfg['name']}", b, clip(f"{p['question']} {p['about']}", 280), [{k: v for k, v in {
            "@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": p["title"], "url": base + path,
            "description": f"{p['about']} {p['result']}", "codeRepository": p["url"], "programmingLanguage": p["language"],
            "license": "https://opensource.org/license/mit" if p["license"] == "MIT" else None,
            "author": {"@type": "Person", "@id": base + "/#person", "name": cfg["name"]},
            "keywords": ", ".join(p["keywords"]), "isAccessibleForFree": True,
            "sameAs": f"https://doi.org/{p['doi']}" if p.get("doi") else None}.items() if v is not None},
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": i, "name": n, "item": base + u} for i, (n, u) in enumerate(
                    (("Home", "/"), ("Projects", "/projects/"), (p["title"], path)), 1)]}] + dataset_ld, lastmod=p["updated"])
    out("/projects/", f"Open research projects: dental AI and bioinformatics | {cfg['name']}",
        ["<h1>Projects</h1>", f'<p class="lede">{len(projects)} open projects in dental AI, imaging and bioinformatics, '
         "with code and results on GitHub.</p>", '<ul class="cards">', *map(project_item, projects), "</ul>"],
        "Open code and results by " + cfg["name"] + ": " + "; ".join(p["title"] for p in projects[:4]) + ".",
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Projects", "url": base + "/projects/",
         "author": {"@id": base + "/#person"}, "hasPart": [
             {"@type": "SoftwareSourceCode", "name": p["title"], "url": f"{base}/projects/{p['repo']}/",
              "codeRepository": p["url"]} for p in projects]}, lastmod=pj["updated"])

    # Curated routes use the same publication and project records as the catalogue.
    routes = [
        ("ai-engineering", "For AI researchers and engineers", "Machine learning benchmarks and open code",
         "Explore machine learning benchmarks, computer vision, graph neural networks and external validation, with related concepts in trustworthy AI and reproducible research.", [
          ("Which parts of a model did the test actually evaluate?",
           "The PerioFM-Calib study selected its model at epoch 60. Graph attention began at epoch 61, so the test scores cannot show whether that component improved performance. When reproducing a study, check the training schedule against the saved model used for evaluation.",
           ["periofm-calib-a-multi-task-deep-learning-framework-for-high-sensitivity"], []),
          ("How much do additional viewing angles help?",
           "PerioMV-Bench lets engineers compare one, three and five views of the same simulated anatomy. Check map error separately from the proportion of defects at least 3 mm deep that the model scores below 3 mm.",
           [], ["PerioMV-Bench"]),
          ("Do model rankings transfer across datasets?",
           "In drug-response prediction, the definition of response affected how rankings transferred across studies. A separate project tests how missed labels affect rankings even when data are split by donor.",
           [], ["drug-response-rank-transfer", "donor-validation-missed-positives"]),
          ("How well does computer vision transfer to a new clinic?",
           "Compare object detectors on panoramic radiographs, then examine a separate test of a Swin Transformer on oral photographs from an unseen clinic. The two projects evaluate different tasks and use different metrics.",
           ["integrating-graph-neural-networks-and-vision-transformers-for-oral-health"], ["furcation-detection-benchmark", "oral-lesion-swinb-layerwise"]),
          ("How can a mixture of experts score genetic variants?",
           "The graph diffusion model combines eight expert networks to estimate disruption of microRNA–gene interactions. It explained about 12% of the variation in held-out scores. The outcome was a computational score, not a patient’s response to treatment.",
           ["predictive-modeling-of-periodontal-regenerative-snps-and-mirnas-with-a-graph"], []),
          ("Can a graph model predict links for unseen genes?",
           "The host–drug project holds out entire genes and includes degree-matched negative examples. The accompanying papers explore GraphSAGE, graph attention and graph autoencoders.",
           ["comparing-graph-sample-and-aggregation-sage-and-graph-attention-networks-in-the", "variational-graph-autoencoder-for-reconstructed-transcriptomic-data-associated"], ["endoperio-hgt-link-prediction"])]),
        ("clinical-ai", "For medical professionals", "Clinical AI in medicine and dentistry",
         "Explore clinical prediction, medical imaging AI and decision support, with questions about calibration, explainability and generalization to new patients.", [
          ("Does 96% sensitivity make a screening model useful?",
           "Sensitivity alone cannot answer that question. PerioFM-Calib detected 72 of 75 images with severe bone loss but also flagged 71 of 75 below the threshold. A separate review pooled five studies. Those pooled estimates describe a different body of evidence and cannot establish how this model would perform in another clinic.",
           ["periofm-calib-a-multi-task-deep-learning-framework-for-high-sensitivity", "diagnostic-accuracy-and-clinical-readiness-of-deep-learning-for-periodontal"], []),
          ("What can a model detect in an image?",
           "These studies examine pneumothorax on chest X-rays and signs of anaemia in photographs of the gums. Check how the diagnosis was confirmed and whether the investigators tested images from another hospital.",
           ["prediction-and-detection-of-pneumothorax-on-x-rays-using-neural-network", "artificial-intelligence-ai-based-detection-of-anaemia-using-the-clinical"], []),
          ("Can simulated X-rays show how well a model works in a clinic?",
           "Simulation gives researchers a known defect depth for each case. A comparison with real patient images is still needed to judge clinical accuracy.",
           [], ["PerioMV-Bench"]),
          ("Which outcomes matter to patients?",
           "Predicting kidney stones from clinical records and estimating quality of life after oral cancer treatment are different tasks. Look for when each predictor was measured and how the researchers defined the outcome.",
           ["neural-network-prediction-of-kidney-stones-using-clinical-data", "light-gradient-boosting-based-prediction-of-quality-of-life-among-oral-cancer"], []),
          ("Does a more complex model improve prediction?",
           "In the PerioTwin study, disease stage and baseline clinical attachment level alone performed about as well as the full model for identifying poor responders. The test patients came from the same institution. Performance in other settings remains an open question.",
           ["periotwin-deltacred-a-validation-aware-physiological-digital-twin-for"], [])])]
    route_cards = '<ul class="cards">' + "".join(
        f'<li><a href="/guides/{slug}/">{audience}</a><br><span class="meta">{desc}</span></li>'
        for slug, audience, _, desc, _ in routes) + '</ul>'
    papers_by_slug = {r["slug"]: r for r in good if not r["retracted"]}
    code_by_repo = {p["repo"]: p for p in projects}
    for slug, audience, title, desc, sections in routes:
        path = f"/guides/{slug}/"
        parts = []
        b = ['<p class="meta"><a href="/">Home</a> / <a href="/guides/">Guides</a></p>',
             f'<p class="eyebrow">{audience}</p><h1>{title}</h1>', f'<p class="lede">{desc}</p>',
             f'<p>Selected work by <a href="/about/">{e(profile_name)}</a> and colleagues.</p>']
        for question, answer, ids, repos in sections:
            records = [papers_by_slug[k] for k in ids if k in papers_by_slug]
            if not records and not repos:
                continue
            b += [f"<h2>{question}</h2><p>{answer}</p>", '<ul class="cards">']
            for key in repos:
                p = code_by_repo[key]
                b.append(project_item(p)[:-5] + f'<br><a href="{e(p["url"])}">View repository on GitHub</a></li>')
                parts.append({"@type": "SoftwareSourceCode", "name": p["title"], "codeRepository": p["url"], "url": base + "/projects/" + key + "/"})
            for r in records:
                url = "/publications/" + r["slug"] + "/"
                b.append(item(r, True)[:-5] + f'<br>Export citation · <a href="{url}citation.ris">RIS</a> · <a href="{url}citation.bib">BibTeX</a></li>')
                parts.append({"@type": "Dataset" if r["kind"] == "Dataset" else "ScholarlyArticle", "name": r["title"], "url": base + url})
            b.append("</ul>")
        adjacent = {
            "ai-engineering": [
                ("Trustworthy AI: robustness and distribution shift", "Distribution shift describes differences between development data and the setting where a model is used. Robustness asks how stable predictions remain when inputs or conditions change. External validation, subgroup analysis and error analysis help researchers investigate these questions. Use the linked benchmarks above to examine their specific validation designs."),
                ("Foundation models, transfer learning and self-supervised learning", "Transfer learning reuses representations learned on another task or dataset. Self-supervised learning learns from structure in data without requiring a manual label for every example. Foundation models can provide reusable representations, but their performance on a narrow medical task still needs to be measured. These are related methodological concepts, not claims that every linked project implements them."),
                ("Multimodal AI and vision-language models", "Multimodal learning combines information such as images, clinical measurements and text. Vision-language models connect image and language representations. A useful benchmark asks whether combining inputs improves performance over each input alone, and whether the comparison uses the same patients and data splits."),
                ("Retrieval-augmented generation and LLM evaluation", "Retrieval-augmented generation (RAG) supplies retrieved material to a language model. Evaluation should examine retrieval relevance, source attribution and whether answers are supported by the retrieved evidence. A fluent answer is not itself a demonstration of factual accuracy. The site's publication records and citation exports provide routes to the underlying research; this guide does not claim a deployed clinical RAG system."),
                ("Reproducible machine learning and MLOps", "Reproducibility depends on identifiable datasets, preprocessing, software versions, training settings and evaluation splits. MLOps extends attention to deployment, monitoring and version management. Dataset documentation, data provenance and leakage checks make benchmark comparisons easier to interpret. An open repository alone does not establish clinical readiness.")],
            "clinical-ai": [
                ("Clinical prediction models and risk stratification", "Risk stratification groups patients according to a defined outcome and time horizon. A model's predictors should be available at the time its prediction would be used. Look for clear outcome definitions, patient-level validation and comparisons with simpler clinical baselines."),
                ("Calibration, uncertainty and clinical utility", "Discrimination describes how well a model separates outcomes; calibration asks whether predicted probabilities agree with observed frequencies. Uncertainty concerns how much confidence to place in an estimate. Clinical utility asks whether using the model improves decisions under the relevant benefits and harms. These are different questions, so one accuracy score cannot answer them all."),
                ("Explainable AI and causal inference", "Explainable AI methods describe aspects of model behaviour. An explanation of a prediction does not establish that changing a predictor will change a patient's outcome. Causal inference addresses intervention questions and depends on the study design and its assumptions."),
                ("Electronic health records and longitudinal prediction", "Longitudinal models use information collected over time. For periodontal clinical data, relevant measurements include probing pocket depth (PPD), clinical attachment level (CAL), bleeding on probing (BOP) and tooth loss. Missing visits, repeated measurements and treatment timing affect how a prediction study should be designed."),
                ("Federated learning, privacy and model transportability", "Federated learning coordinates model training across sites while keeping training records at those sites. It does not by itself guarantee privacy or clinical performance. Transportability concerns performance in a different population or care setting. These are related research directions for readers, rather than claims of completed federated clinical deployments by the author.")]
        }
        b.append('<h2>Related concepts and research directions</h2><p>This section explains adjacent methods for readers exploring the field. Completed studies and their evidence are identified separately in the linked work above.</p>')
        for heading, explanation in adjacent[slug]:
            b.append(f'<h3>{e(heading)}</h3><p>{e(explanation)}</p>')
        b.append('<p><a href="/guides/dental-imaging-ai/">Explore dental imaging studies</a> · '
                 '<a href="/guides/ai-research/">Browse AI research</a> · '
                 '<a href="/contact/">Discuss a validation study</a></p>')
        out(path, f"{title} | {cfg['name']}", b, desc,
            {"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
             "url": base + path, "description": desc, "author": {"@id": base + "/#person", "@type": "Person", "name": cfg["name"]},
             "hasPart": parts}, lastmod=max("2027-01-02", gd["updated"], pj["updated"]))

    # ------------------------------------------------------------------ guides
    for g in guides:
        path, secs = f"/guides/{g['slug']}/", guide_sections(g, good)
        g["papers"] = [r for _, L in secs for r in L]
        mine = [p for p in projects if g["slug"] in p["guides"]]
        b = ['<p class="meta"><a href="/">Home</a> &rsaquo; <a href="/guides/">Guides</a></p>', f"<h1>{e(g['title'])}</h1>",
             f'<p class="lede">{e(g["question"])}</p>', f"<p>{e(g['intro'])}</p>",
             "<p>" + " ".join(f'<a class="tag" href="#{slugify(n)}">{e(n)} ({len(L)})</a>' for n, L in secs)
             + ' <a class="tag" href="#open-projects">Open projects</a></p>']
        if g["slug"] == "ai-research":
            b.insert(3, route_cards)
            b.append('<p>For citation details, open a paper below for its DOI and citation files. You can also <a href="/publications.bib">download the full BibTeX catalogue</a> or read <a href="/topics/large-language-models/">work on large language models</a>.</p>')
        for n, L in secs:
            b.append(f'<h2 id="{slugify(n)}">{e(n)}</h2><ul class="plain">')
            for r in L:
                found = re.search(r"### What did it find\?\n(.*?)(?=\n###|\Z)", r["summary"], re.S)
                b.append(item(r, True)[:-5] + (render_summary(found[1]) if found else "") + "</li>")
            b.append("</ul>")
        b += ['<h2 id="open-projects">Open projects</h2><ul class="cards">', *map(project_item, mine), "</ul>",
              "<h2>Other guides</h2><ul>" + "".join(f'<li><a href="/guides/{o["slug"]}/">{e(o["title"])}</a></li>'
                                                   for o in guides if o is not g) + "</ul>"]
        out(path, f"{g['title']} | {cfg['name']}", b, clip(f"{g['question']} {len(g['papers'])} papers and {len(mine)} open "
            f"projects by {cfg['name']}, grouped by use.", 280),
            {"@context": "https://schema.org", "@type": "CollectionPage", "name": g["title"], "url": base + path,
             "description": g["intro"], "about": g["title"], "author": {"@id": base + "/#person"}, "hasPart": [
                 {"@type": "Dataset" if r["kind"] == "Dataset" else "ScholarlyArticle", "name": r["title"], "url": f"{base}/publications/{r['slug']}/"}
                 for r in g["papers"]] + [{"@type": "SoftwareSourceCode", "name": p["title"],
                                           "url": f"{base}/projects/{p['repo']}/"} for p in mine]},
            lastmod=max([gd["updated"]] + [p["updated"] for p in mine] + [r["updated"] for r in g["papers"]]))
    out("/guides/", f"AI research and dentistry guides | {cfg['name']}", ["<h1>Guides</h1>", route_cards,
        '<p class="lede">Papers and open projects grouped by subject.</p>', '<ul class="cards">', *(
            f'<li><a href="/guides/{g["slug"]}/">{e(g["title"])}</a><br><span class="meta">{e(g["question"])}</span></li>'
            for g in guides), "</ul>"], "Guides: " + "; ".join(g["title"] for g in guides) + ".", lastmod=gd["updated"])

    # --------------------------------------------------------------- questions
    if focus:
        b = ["<h1>Research questions</h1>",
             f'<p class="lede">{len(focus)} questions in dentistry and AI, and the papers that address them.</p>']
        for r in focus:
            found = re.search(r"### What did it find\?\n(.*?)(?=\n###|\Z)", r["summary"], re.S)
            b += [f"<h2>{e(r['question'])}</h2>", render_summary(found[1]) if found else "",
                  f'<p><a href="/publications/{e(r["slug"])}/">{e(r["title"])}</a><br>'
                  f'<span class="meta">{e(citation_text(r))}</span></p>']
        out("/questions/", f"Research questions | {cfg['name']}", b,
            "Questions addressed by the publications of " + cfg["name"] + ", including: "
            + " ".join(r["question"] for r in focus[:3]),
            {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Research questions",
             "url": base + "/questions/", "author": {"@id": base + "/#person"}, "hasPart": [
                 {"@type": "Dataset" if r["kind"] == "Dataset" else "ScholarlyArticle", "name": r["title"], "url": f"{base}/publications/{r['slug']}/",
                  "sameAs": f"https://doi.org/{r['doi']}"} for r in focus]},
            lastmod=max(r["updated"] for r in focus))

    # -------------------------------------------------------------------- home
    recent = sorted((r for r in good if r["kind"] not in ("Software", "Dataset", "Letter or commentary")),
                    key=lambda r: (r["year"], r["pub_date"]), reverse=True)
    pinned = [r for d in cfg.get("featured_dois", []) for r in good if r["doi"] == d]
    top = sorted(good, key=cites, reverse=True)[:8]
    jr = len({r["journal"] for r in good if r["journal"]})
    b = ['<section class="hero">', f'<p class="eyebrow">{e(cfg["role_public"])}</p>', f'<h1>Dr. {e(cfg["name"])}<span class="degrees"> {e(credentials)}</span></h1>',
         f'<p class="lede">{e(cfg["bio_canonical"])}</p>',
         '<p class="btns"><a class="btn main" href="/guides/ai-research/">Explore AI research</a><a class="btn" href="/publications/">Browse publications</a>'
         '<a class="btn" href="/contact/">Contact</a></p></section>',
         route_cards,
         f'<ul class="stats"><li><b>{len(good)}</b> catalogue records</li><li><b>{n_oa}</b> open access</li>'
         f'<li><b>{jr}</b> publication sources</li>'
         f'<li><b>{sum(r["year"] == years[0] for r in good)}</b> in {years[0]}</li></ul>']
    if pinned:
        b += ["<h2>Featured work</h2>", '<ul class="cards">', *(item(r, True) for r in pinned), "</ul>"]
    if focus:
        b += ["<h2>Research questions</h2>", '<ul class="cards">', *(item(r, True, True) for r in focus), "</ul>"]
    b += ["<h2>Guides</h2>", '<ul class="cards">', *(
        f'<li><a href="/guides/{g["slug"]}/">{e(g["title"])}</a><br><span class="meta">{e(g["question"])}</span></li>'
        for g in guides), "</ul>", "<h2>Open projects</h2>", '<ul class="cards">', *map(project_item, projects[:4]), "</ul>",
        '<p><a href="/projects/">See all projects</a></p>']
    b += ["<h2>Latest publications</h2>", '<ul class="plain">',
          *(item(r, True) for r in [r for r in recent if r not in pinned][:6]), "</ul>",
          '<p><a href="/publications/">See all publications</a></p>',
          "<h2>Most cited</h2>", '<ul class="plain">', *(item(r, True) for r in top), "</ul>",
          '<h2>Research themes</h2><ul class="cards">' + "".join(
              f'<li><a href="/research/{t["slug"]}/">{e(t["title"])}</a><br><span class="meta">{e(t["question"])}</span></li>'
              for t in cfg["themes"]) + "</ul>"]
    out("/", f"{profile_name} | AI Researcher and Periodontist", b, cfg["bio_canonical"], person,
        """<style>
.hero h1{font-size:clamp(1.25rem,6.4vw,1.7rem);line-height:1.16;letter-spacing:-.028em;margin:.85rem 0 1rem}
.hero .degrees{font-size:.57em;font-weight:500;letter-spacing:0;color:var(--text);white-space:nowrap}
@media(min-width:44.01rem){.hero h1{font-size:min(5vw,2.75rem)}.hero .degrees::before{content:","}}
@media(max-width:44rem){.hero .degrees{display:block;margin-top:.38rem;font-size:1.05rem}}
</style>""" + (f'<meta name="google-site-verification" content="{e(cfg["google_site_verification"])}">\n'
        if cfg.get("google_site_verification") else ""), lastmod=max(asof, gd["updated"], pj["updated"]))

    # ------------------------------------------------------------------- about
    out("/about/", f"About | {profile_name}", [
        f"<h1>About {e(profile_name)}</h1>", f"<p>{e(cfg['bio_full'])}</p>",
        "<table>", f"<tr><th>Name in publications</th><td>{e(cfg['name'])}; {e(cfg['name_initials_form'])}</td></tr>",
        f"<tr><th>Affiliation</th><td>{e(cfg['affiliation'])}</td></tr>",
        f'<tr><th>ORCID</th><td><a href="https://orcid.org/{cfg["orcid"]}">{cfg["orcid"]}</a></td></tr>',
        *(f'<tr><th>{e(x["label"])}</th><td><a href="{e(x["url"])}">Profile</a></td></tr>'
          for x in cfg["same_as"] if x["label"] == "Google Scholar"), "</table>",
        "<h2>Research areas</h2><ul>" + "".join(
            f'<li><a href="/research/{t["slug"]}/">{e(t["title"])}</a>: {e(t["question"])}</li>'
            for t in cfg["themes"]) + "</ul>",
        *(["<h2>Independent findings</h2>"] if cfg.get("recognition") else []),
        *(f'<p>{e(x["text"])}</p><p class="meta">Source: {e(x["citation"])} '
          f'<a href="https://doi.org/{e(x["doi"])}">https://doi.org/{e(x["doi"])}</a></p>'
          for x in cfg.get("recognition", []))], cfg["bio_canonical"], person, lastmod=max(asof, gd["updated"]))

    # --------------------------------------------------------------- resources
    out("/resources/", f"Data downloads | {cfg['name']}", [
        "<h1>Data downloads</h1>", '<p class="lede">The full publication list in open formats.</p>',
        "<table><tr><th>File</th><th>Contents</th></tr>", *(
            f'<tr><td><a href="{u}">{u}</a></td><td>{d}</td></tr>' for u, d in (
                ("/api/publications.json", "Every publication with authors, DOI, PubMed ID, keywords, licence and links"),
                ("/api/publications.csv", "The same list as a spreadsheet"),
                ("/api/rag.jsonl", "One self-contained text passage per publication and project, for retrieval (RAG) systems"),
                ("/llms-full.txt", "The whole catalogue as plain text"),
                ("/api/projects.json", "Open projects with code links, results and keywords"),
                ("/api/keywords.json", "Keyword to DOI index"), ("/publications.bib", "BibTeX"),
                ("/feed.xml", "RSS feed of new publications"))), "</table>",
        "<p>Bibliographic data may be reused freely. Each article and abstract keeps its own licence, "
        "shown on its page.</p>"],
        "Publication list as JSON, CSV, BibTeX, RSS and plain text.")

    # ----------------------------------------------------------------- contact
    mail = cfg.get("contact_email")
    out("/contact/", f"Contact | {profile_name}", [
        "<h1>Contact</h1>", f"<p><strong>{e(profile_name)}</strong><br>{e(cfg['affiliation'])}</p>",
        f'<p>Email: <a href="mailto:{e(mail)}">{e(mail)}</a></p>' if mail else
        f'<p>Researcher profile: <a href="https://orcid.org/{cfg["orcid"]}">orcid.org/{cfg["orcid"]}</a></p>',
        "<h2>Research collaboration enquiries</h2><p>Researchers, engineers and medical professionals can use the email above to discuss:</p>"
        "<ul><li>Machine learning benchmarks, external validation and reproducible AI</li>"
        "<li>Computer vision for medical and dental imaging</li><li>Graph learning and bioinformatics</li>"
        "<li>Language-model evaluation and evidence-based clinical AI</li>"
        "<li>Prediction of periodontal treatment outcomes and open research datasets</li></ul>"
        "<p>Please include your research question, available data, proposed role and relevant paper or code link. "
        "Do not send identifiable patient records by email.</p>"
        '<h2>Dental appointments in Chennai</h2><p>For clinical care and appointments, visit '
        '<a href="https://aathityadental.netlify.app/">Aathitya Dental Clinic in T. Nagar, Chennai</a>. '
        'The clinic website lists treatments, contact details and opening hours.</p>'],
        f"Contact {cfg['name']} about AI research, medical imaging, graph learning and clinical prediction. Find Aathitya Dental Clinic appointments in Chennai.")

    # ------------------------------------------------------------- bulk files
    api = [{
        "title": r["title"], "authors": r["authors"], "journal": r["journal"], "year": r["year"],
        "publication_date": r["pub_date"], "type": r["kind"], "retracted": r["retracted"],
        "publisher_notices": r["notices"],
        "doi": r["doi"] or None, "doi_url": f"https://doi.org/{r['doi']}" if r["doi"] else None,
        "pmid": r["pmid"] or None, "pmcid": r["pmcid"] or None, "volume": r["volume"], "issue": r["issue"],
        "pages": r["pages"], "keywords": r["keywords"], "mesh_terms": r["mesh"], "openalex_topics": r["topics"],
        "open_access": r["is_open_access"], "license": r["license"] or None,
        "cited_by": {"openalex": r["cited_openalex"], "europe_pmc": r["cited_epmc"]},
        "abstract": r["abstract"] or None, "plain_language_summary": summary_text(r) or None,
        "full_text_urls": r["full_text_urls"], "themes": r["themes"],
        "indexed_in": r["found_in"], "page_url": f"{base}/publications/{r['slug']}/", "updated": r["updated"],
    } for r in works]
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=1)
    write(OUT / "api/publications.json", dump({
        "updated": max([asof] + [r["updated"] for r in works]), "author": {"name": cfg["name"], "orcid": cfg["orcid"], "affiliation": cfg["affiliation"]},
        "sources": ["ORCID", "Crossref", "OpenAlex", "Europe PMC", "PubMed", "Web of Science (export)"],
        "count": len(api), "publications": api}))
    with (OUT / "api/publications.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        cols = ["title", "authors", "journal", "year", "type", "retracted", "doi", "pmid", "pmcid",
                "open_access", "license", "keywords", "page_url"]
        w.writerow(cols)
        for a in api:
            w.writerow(["; ".join(a[c]) if isinstance(a[c], list) else a[c] for c in cols])
    write(OUT / "api/projects.json", dump({"updated": pj["updated"], "count": len(projects), "projects": [
        {**{k: p[k] for k in ("title", "question", "about", "result", "data", "language", "keywords")},
         **({"dataset": p["dataset"]} if "dataset" in p else {}),
         "license": p["license"] or None, "doi": p.get("doi"), "code_url": p["url"], "citation": p["cite"],
         "page_url": f"{base}/projects/{p['repo']}/"} for p in projects]}))
    write(OUT / "api/keywords.json", dump({k: [r["doi"] or r["title"] for r in kw[k]] for k in sorted(kw)}))
    write(OUT / "api/profile.json", dump({k: v for k, v in person.items() if k != "@context"}))
    write(OUT / "publications.bib", "\n".join(bibtex(r) for r in works))

    def passage(r):
        L = [("RETRACTED BY THE PUBLISHER. " if r["retracted"] else "") + r["title"],
             f"Authors: {r['author_string']}", f"Published: {r['journal']} {r['year']} ({r['kind']})"]
        if r["question"]:
            L.append(f"Question addressed: {r['question']}")
        if r["doi"]:
            L.append(f"DOI: https://doi.org/{r['doi']}")
        if r["pmid"]:
            L.append(f"PubMed: {r['pmid']}")
        kws = list(dict.fromkeys(r["keywords"] + r["topics"] + r["mesh"]))
        if kws:
            L.append("Keywords: " + ", ".join(kws))
        if r["summary"]:
            L.append("Plain-language summary: " + summary_text(r))
        if r["abstract"]:
            L.append("Abstract: " + r["abstract"])
        return "\n".join(L + [f"Page: {base}/publications/{r['slug']}/"])
    proj_text = lambda p: "\n".join([
        p["title"], f"Open research project by {cfg['name']} (research code)",
        f"Question addressed: {p['question']}", f"About: {p['about']}", f"Result: {p['result']}", f"Data: {p['data']}",
        "Keywords: " + ", ".join(p["keywords"]), f"Code: {p['url']}", f"Page: {base}/projects/{p['repo']}/"])
    write(OUT / "api/rag.jsonl", "\n".join(json.dumps(
        {"id": r["doi"] or r["slug"], "text": passage(r), "metadata": {
            "title": r["title"], "year": r["year"], "journal": r["journal"], "doi": r["doi"] or None,
            "retracted": r["retracted"], "license": r["license"] or None,
            "url": f"{base}/publications/{r['slug']}/", "citation": citation_text(r)}},
        ensure_ascii=False) for r in works) + "\n" + "\n".join(json.dumps(
        {"id": p["url"], "text": proj_text(p), "metadata": {
            **({"dataset": p["dataset"]} if "dataset" in p else {}),
            "title": p["title"], "year": p["year"], "journal": None, "doi": p.get("doi"), "retracted": False,
            "license": p["license"] or None, "url": f"{base}/projects/{p['repo']}/", "citation": p["cite"]}},
        ensure_ascii=False) for p in projects) + "\n")
    head = [f"# {profile_name}", "", f"> {cfg['bio_full']}", "",
            f"ORCID: https://orcid.org/{cfg['orcid']}", f"Email: {cfg['contact_email']}", f"Affiliation: {cfg['affiliation']}",
            f"Catalogue records: {len(works)} (updated {asof})", ""]
    write(OUT / "llms-full.txt", "\n".join(head) + "\n" + "\n\n---\n\n".join([*map(passage, works), *map(proj_text, projects)]) + "\n")
    line = lambda r: f"- [{r['title']}]({base}/publications/{r['slug']}/): {r['journal']} {r['year']}"
    write(OUT / "llms.txt", "\n".join(head + [
        "## Research by audience", "", *(f"- [{audience} — {title}]({base}/guides/{slug}/): {desc}" for slug, audience, title, desc, _ in routes), "",
        "## Full catalogue", "", f"- [Plain text]({base}/llms-full.txt): every publication with open abstracts",
        f"- [JSON]({base}/api/publications.json): structured records",
        f"- [RAG passages]({base}/api/rag.jsonl): one passage per publication",
        f"- [Publications page]({base}/publications/)", f"- [Keyword index]({base}/keywords/)", "",
        "## Guides", "", *(f"- [{g['title']}]({base}/guides/{g['slug']}/): {g['question']}" for g in guides), "",
        "## Open projects", "", *(f"- [{p['title']}]({base}/projects/{p['repo']}/): {p['question']} Code: {p['url']}"
                                  for p in projects), "",
        "## Research questions", "", *(f"- {r['question']} [{r['title']}]({base}/publications/{r['slug']}/): "
                                       f"{r['journal']} {r['year']}" for r in focus), "",
        "## Latest publications", "", *map(line, recent[:20]), "", "## Most cited", "", *map(line, top), "",
        "## Research themes", "", *(f"- [{t['title']}]({base}/research/{t['slug']}/): {t['question']}"
                                    for t in cfg["themes"]), "", "## Topics", "",
        *(f"- [{label(t)}]({base}/topics/{slugify(t)}/): {len(s)} publications" for t, s in topics.items()), ""]))

    bots = ["OAI-SearchBot", "ChatGPT-User", "GPTBot", "Claude-SearchBot", "Claude-User", "ClaudeBot",
            "PerplexityBot", "Perplexity-User", "Googlebot", "Google-Extended", "bingbot", "Applebot",
            "Applebot-Extended", "DuckDuckBot", "CCBot", "meta-externalagent", "Amazonbot"]
    write(OUT / "robots.txt", "\n".join([f"User-agent: {x}" for x in bots] + ["Allow: /", "", "User-agent: *",
                                        "Allow: /", "", f"Sitemap: {base}/sitemap.xml", ""]))
    # A summary edit does not change every topic page listing the paper.
    # Compare to the last deployed HTML, ignoring the generic footer date.
    previous = ROOT.parent / "sitemap.xml"
    if previous.exists():
        old_dates = {u.findtext("{*}loc"): u.findtext("{*}lastmod") for u in ET.parse(previous).getroot()}
        def significant(file):
            return re.sub(rb"Updated [0-9]{4}-[0-9]{2}-[0-9]{2}[.] <a href=", b"Updated", file.read_bytes())
        def page_date(path, proposed):
            old = old_dates.get(base + path)
            rel = Path(path.strip("/")) / "index.html"
            if not old or not (ROOT.parent / rel).exists():
                return proposed
            if significant(ROOT.parent / rel) == significant(OUT / rel):
                # Keep an otherwise identical page stable across catalogue refreshes.
                (OUT / rel).write_bytes((ROOT.parent / rel).read_bytes())
                return old
            changed = max(old, proposed, asof, "2027-01-02")
            page_file = OUT / rel
            write(page_file, re.sub(r'Updated [0-9-]{10}\. <a href="/api/publications.json',
                                    f'Updated {changed}. <a href="/api/publications.json', page_file.read_text(encoding="utf-8")))
            return changed
        pages = [(path, page_date(path, date)) for path, date in pages]
    write(OUT / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(
              f"<url><loc>{base}{p}</loc><lastmod>{m}</lastmod></url>" for p, m in pages) + "\n</urlset>\n")
    write(OUT / "feed.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
          f"<title>{e(cfg['name'])}: new publications</title><link>{base}/publications/</link>"
          f"<description>{e(cfg['bio_canonical'])}</description>" + "".join(
              f"<item><title>{e(r['title'])}</title><link>{base}/publications/{r['slug']}/</link>"
              f'<guid isPermaLink="false">{e(r["doi"] or r["slug"])}</guid>'
              f"<description>{e(r['journal'])} {r['year']}</description></item>" for r in recent[:40])
          + "</channel></rss>\n")
    if cfg.get("indexnow_key"):
        write(OUT / f"{cfg['indexnow_key']}.txt", cfg["indexnow_key"])
    # the old corrections page was already public; keep its address working
    write(OUT / "corrections/index.html", '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
          f'<title>Moved</title><link rel="canonical" href="{base}/contact/">'
          '<meta http-equiv="refresh" content="0;url=/contact/"></head><body><a href="/contact/">Contact</a></body></html>')
    write(OUT / ".nojekyll", "")
    shutil.copy2(ROOT / "content/social-card.png", OUT / "social-card.png")
    host = base.split("//")[1]
    if not host.endswith(".github.io"):      # GitHub Pages needs this file for a custom domain
        write(OUT / "CNAME", host + "\n")
    write(OUT / "404.html", page(cfg, path="/404.html", title="Page not found",
                                 body='<h1>Page not found</h1><p><a href="/publications/">See all publications</a></p>',
                                 description="Page not found", asof=asof))
    return works, pages


def check(cfg, works, pages) -> int:
    bad = []

    def chk(ok, msg):
        print(("  PASS  " if ok else "  FAIL  ") + msg)
        if not ok:
            bad.append(msg)
    files = [f for f in OUT.rglob("*.html")]
    text = {f: f.read_text(encoding="utf-8") for f in files}
    blob = "\n".join(text.values())
    pub = {r["slug"]: text[OUT / "publications" / r["slug"] / "index.html"] for r in works}
    chk(blob.count("<script") == blob.count('<script type="application/ld+json">'), "no script is needed to read any page")
    chk(all("noindex" not in t for f, t in text.items() if f.name != "404.html"),
        "all content pages remain indexable")
    chk('content="noindex, follow"' in text[OUT / "404.html"], "error page is excluded from indexing")
    chk(all('max-image-preview:large' in t for f, t in text.items()
            if f.name != "404.html" and f.parent.name != "corrections"),
        "large image previews are enabled on content pages")
    sq = re.sub(r"\s", "", blob).lower()
    chk(not any(x in sq for x in ("display:none", "visibility:hidden", "font-size:0", "text-indent:-")), "no hidden text")
    chk(not re.search(r"config/profile|content/summaries|contact_email|not written yet|Not linked here", blob),
        "no builder notes on public pages")
    chk(all("citation_title" in t and 'rel="canonical"' in t for t in pub.values()), "citation tags on every paper")
    chk(all('property="og:title"' in t and 'name="twitter:card"' in t for f, t in text.items()
            if f.parent.name != "corrections"), "share preview tags on every page")
    lds = {r["slug"]: json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',
                                           pub[r["slug"]], re.S)[1]) for r in works}
    chk(all(lds[r["slug"]][0]["headline"] == r["title"] and lds[r["slug"]][1]["@type"] == "BreadcrumbList"
            for r in works), "full headline and breadcrumbs on every paper")
    ask = [x["doi"] for x in cfg["focus_papers"]]
    chk(all(any(r["doi"] == d and r["question"] and e(r["question"]) in pub[r["slug"]] for r in works) for d in ask),
        f"all {len(ask)} focus papers found, with their question shown")
    pj = json.loads(PROJECTS.read_text(encoding="utf-8"))["projects"]
    bulk = [(OUT / f).read_text(encoding="utf-8") for f in ("llms.txt", "llms-full.txt", "api/rag.jsonl", "api/projects.json")]
    chk(all(f"/projects/{p['repo']}/" in t for p in pj for t in bulk) and all(
        p["result"] in html.unescape(text[OUT / "projects" / p["repo"] / "index.html"]) for p in pj),
        f"all {len(pj)} projects have a page with their result and are in the AI-readable files")
    for g in json.loads(GUIDES.read_text(encoding="utf-8"))["guides"]:
        c = len(set(re.findall(r'href="(/publications/[^"]+/)"', text[OUT / "guides" / g["slug"] / "index.html"])))
        chk(c >= 10 and not re.search(r"Anaesthetic Exposure|fracture resistance|Metal Copings|veneering", " ".join(
            re.findall(r'href="/publications/[^"]+/">([^<]+)<', text[OUT / "guides" / g["slug"] / "index.html"])), re.I),
            f"guide '{g['title']}' lists {c} papers, none off-topic")
    n = len(list(SUMMARIES.glob("*.md")))
    chk(n == sum("<h2>Plain-language summary</h2>" in t for t in pub.values()), f"all {n} summaries are shown")
    chk(all("retracted by the publisher" in pub[r["slug"]] for r in works if r["retracted"]),
        f"retracted papers clearly labelled ({sum(r['retracted'] for r in works)})")
    chk(not any(x in blob.lower() for x in cfg["exclude_dois"]), "excluded papers appear nowhere")
    t = [p for p, _ in pages]
    chk(len(set(t)) == len(t), "no two pages share an address")
    chk(all(any(SELF.search(a) for a in r["authors"]) for r in works if r["authors"]), "author is on every paper")
    chk(len({r["slug"] for r in works}) == len(works), "addresses are unique")
    d = [r["doi"] for r in works if r["doi"]]
    chk(len(set(d)) == len(d), f"no duplicate DOI ({len(d)} DOIs, {len(works) - len(d)} records without one)")
    chk(all(json.loads(m) for t in text.values() for m in
            re.findall(r'<script type="application/ld\+json">(.*?)</script>', t, re.S)), "structured data parses")
    chk(not re.search(r"&amp;(lt|gt|amp|#)", blob), "no double-escaped characters")
    broken = {h for t in text.values() for h in re.findall(r'href="(/[^"#]*)', t)
              if not ((OUT / h.strip("/")).is_file() or (OUT / h.strip("/") / "index.html").exists())}
    chk(not broken, "all internal links resolve" + (f": {sorted(broken)[:5]}" if broken else ""))
    chk((OUT / "sitemap.xml").read_text(encoding="utf-8").count("<loc>") == len(pages), f"sitemap lists all {len(pages)} pages")
    print(f"\n{len(bad)} failed")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    works, pages = build(cfg)
    print(f"built {len(pages)} pages for {len(works)} publications")
    return check(cfg, works, pages) if a.check else 0


if __name__ == "__main__":
    sys.exit(main())
