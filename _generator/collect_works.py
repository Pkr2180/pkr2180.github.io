#!/usr/bin/env python3
"""
Collect the publication record from open scholarly sources and merge it.

Sources (all free, all official APIs):
    ORCID, Crossref, OpenAlex, Europe PMC (which includes PubMed)
plus data/extra_works.json for papers found only in a Web of Science export.

Google Scholar and ResearchGate have no public API and forbid automated
collection, so they are deliberately not queried.

Safety: each source is cached in data/cache/. If a source fails, its last good
copy is used, so an outage can never remove papers from the site.

    python collect_works.py
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
OUT = DATA / "works.json"
ORCID = "0000-0002-6653-4123"
UA = {"User-Agent": "publication-catalogue/1.0"}
SELF = re.compile(r"\bP(radeep)?\b.*\bYadalam\b|\bYadalam,?\s+(Pradeep|P\.?\s?K?)\b", re.I)
NOT_A_PAPER = {"erratum", "peer-review", "paratext"}


# ------------------------------------------------------------- small helpers
def nd(doi) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip().lower())


def clean(s) -> str:
    """Plain text: inline tags vanish, block tags become spaces."""
    s = html.unescape(html.unescape(s or ""))
    s = re.sub(r"</?(i|b|em|strong|sub|sup|scp|u|span|jats:(italic|bold|sub|sup|sc))\b[^>]*>",
               "", s, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"</?[a-zA-Z][^>]*>", " ", s)).strip()


def tkey(t) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^retracted:?\s*", "", clean(t).lower()))[:90]


def get(url, params=None, headers=None):
    for i in range(4):
        try:
            r = requests.get(url, params=params, headers={**UA, **(headers or {})}, timeout=60)
        except requests.RequestException:
            if i == 3:
                raise
            time.sleep(3 * (i + 1))
            continue
        if r.status_code in (429, 500, 502, 503) and i < 3:
            time.sleep(4 * (i + 1))
            continue
        r.raise_for_status()
        return r.json()


# ------------------------------------------------------------------- sources
def src_orcid():
    j = get(f"https://pub.orcid.org/v3.0/{ORCID}/works", headers={"Accept": "application/json"})
    out = []
    for g in j["group"]:
        s = g["work-summary"][0]
        doi = next((nd(x["external-id-value"])
                    for x in (g.get("external-ids") or {}).get("external-id", [])
                    if x["external-id-type"] == "doi"), "")
        out.append({"doi": doi, "title": s["title"]["title"]["value"],
                    "year": ((s.get("publication-date") or {}).get("year") or {}).get("value"),
                    "journal": (s.get("journal-title") or {}).get("value"), "type": s["type"]})
    return out


def _crossref(params, limit):
    items, cur = [], "*"
    while len(items) < limit:
        m = get("https://api.crossref.org/works", {**params, "rows": 200, "cursor": cur,
                                                      "select": ",".join(CR_KEEP)})["message"]
        items += m["items"]
        cur = m.get("next-cursor")
        if len(m["items"]) < 200 or not cur:
            break
    return items


CR_KEEP = ("DOI", "title", "author", "container-title", "short-container-title", "issued",
           "type", "volume", "issue", "page", "article-number", "ISSN", "license",
           "abstract", "updated-by", "publisher")


def slim(i):
    return {k: i[k] for k in CR_KEEP if k in i}


def src_crossref():
    with ThreadPoolExecutor(2) as ex:
        a = ex.submit(_crossref, {"filter": f"orcid:{ORCID}"}, 1000)
        b = ex.submit(_crossref, {"query.author": "Pradeep Kumar Yadalam", "filter": "from-pub-date:2014"}, 400)
        a, b = a.result(), b.result()
    b = [i for i in b if any(SELF.search(f"{x.get('given', '')} {x.get('family', '')}")
                             for x in i.get("author", []))]
    return [slim(i) for i in {i["DOI"].lower(): i for i in b + a}.values()]


def src_europepmc():
    q = f'AUTHORID:"{ORCID}" OR AUTH:"Yadalam PK" OR AUTH:"Yadalam P"'
    out, cur = [], "*"
    while True:
        j = get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                {"query": q, "format": "json", "pageSize": 1000, "resultType": "core",
                 "cursorMark": cur})
        x = j["resultList"]["result"]
        out += x
        n = j.get("nextCursorMark")
        if not x or not n or n == cur:
            break
        cur = n
    keep = ("id", "source", "pmid", "pmcid", "doi", "title", "authorString", "authorList",
            "journalInfo", "pageInfo", "pubYear", "firstPublicationDate", "pubTypeList",
            "abstractText", "keywordList", "meshHeadingList", "isOpenAccess", "license",
            "inPMC", "citedByCount", "fullTextUrlList", "bookOrReportDetails")
    return [{k: r[k] for k in keep if k in r} for r in out]


def src_openalex():
    out, page = [], 1
    key = os.environ.get("OPENALEX_API_KEY")
    while True:
        p = {"filter": f"author.orcid:{ORCID}", "per-page": 25, "page": page}
        if key:
            p["api_key"] = key
        j = get("https://api.openalex.org/works", p)
        out += j["results"]
        if not j["results"] or len(out) >= j["meta"]["count"]:
            break
        page += 1
        time.sleep(0.2)
    keep = ("id", "doi", "title", "publication_year", "publication_date", "type", "authorships",
            "primary_location", "best_oa_location", "open_access", "cited_by_count",
            "is_retracted", "biblio", "keywords", "abstract_inverted_index", "ids")
    res = []
    for w in out:
        w = {k: w.get(k) for k in keep}
        w["authorships"] = [x["author"]["display_name"] for x in w["authorships"] or []]
        w["keywords"] = [k["display_name"] for k in w["keywords"] or []]
        res.append(w)
    return res


def shareable(r):
    """Drop abstracts without an open licence: these files are stored publicly."""
    lic = [r.get("license")] if isinstance(r.get("license"), str) else \
        [x.get("URL") for x in r.get("license") or []]
    lic += [(r.get(k) or {}).get("license") for k in ("best_oa_location", "primary_location")]
    if r.get("isOpenAccess") == "Y" or any(is_cc(x) for x in lic):
        return r
    return {k: v for k, v in r.items()
            if k not in ("abstractText", "abstract", "abstract_inverted_index")}


def load_source(name, fn):
    """Fetch; on failure or a suspicious shrink, fall back to the last good copy."""
    f = CACHE / f"{name}.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    try:
        skip = json.loads((ROOT / "config/profile.json").read_text(encoding="utf-8")).get("exclude_dois", [])
        new = [r for r in fn() if nd(r.get("doi") or r.get("DOI")) not in skip]
        if old and len(new) < 0.9 * len(old):
            raise RuntimeError(f"returned {len(new)} records, previously {len(old)}")
        f.write_text(json.dumps([shareable(r) for r in new], ensure_ascii=False, sort_keys=True),
                     encoding="utf-8")
        return name, new, "ok"
    except Exception as ex:                                       # noqa: BLE001
        if old is None:
            sys.exit(f"{name} failed and there is no cached copy: {ex}")
        return name, old, f"FAILED, using cached copy ({str(ex)[:120]})"


def crossref_details(dois):
    """Full Crossref records (licence, retraction notices) for every DOI."""
    chunks = [dois[i:i + 30] for i in range(0, len(dois), 30)]

    def one(c):
        m = get("https://api.crossref.org/works",
                {"filter": ",".join(f"doi:{d}" for d in c), "rows": 100})
        return [slim(i) for i in m["message"]["items"]]
    with ThreadPoolExecutor(2) as ex:
        return [i for part in ex.map(one, chunks) for i in part]


# --------------------------------------------------------------------- merge
def cr_date(i):
    p = ((i.get("issued") or {}).get("date-parts") or [[None]])[0]
    return "-".join(f"{x:02d}" if n else str(x) for n, x in enumerate(p) if x) if p and p[0] else ""


def inverted(ix):
    if not ix:
        return ""
    pos = sorted((p, w) for w, ps in ix.items() for p in ps)
    return " ".join(w for _, w in pos)


def is_cc(s):
    s = (s or "").lower()
    return "creativecommons" in s or s.startswith("cc")


def lic_label(s):
    s = (s or "").strip()
    m = re.search(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-]+)/?([\d.]*)", s, re.I)
    if m:
        return ("CC " + m.group(2).upper() + " " + m.group(3)).strip()
    return re.sub(r"^cc[ -]?", "CC ", s, flags=re.I).upper() if is_cc(s) else ""


def kind(oa, ep, cr, orc):
    pt = " ".join((ep.get("pubTypeList") or {}).get("pubType", [])).lower() if ep else ""
    t = (oa or {}).get("type") or (cr or {}).get("type") or (orc or {}).get("type") or ""
    if t == "software":
        return "Software"
    if "chapter" in t:
        return "Book chapter"
    if "conference" in t or "proceedings" in t:
        return "Conference paper"
    if "review" in pt or t == "review":
        return "Review"
    if "letter" in pt or "comment" in pt or t == "letter":
        return "Letter or commentary"
    if "editorial" in pt or t == "editorial":
        return "Editorial"
    if (t in ("preprint", "posted-content") or pt == "preprint"):
        return "Preprint"
    return "Journal article"


def merge(orcid, crossref, epmc, openalex, extra, prev):
    groups, idx = [], {}

    def put(src, rec, doi, title):
        g = idx.get("d" + doi) if doi else None
        k = tkey(title)
        if g is None and len(k) > 25:
            g = idx.get("t" + k)
        if g is None:
            g = {}
            groups.append(g)
        g.setdefault(src, []).append(rec)
        if doi:
            idx["d" + doi] = g
        if len(k) > 25:
            idx["t" + k] = g

    for r in epmc:
        put("epmc", r, nd(r.get("doi")), r["title"])
    for r in openalex:
        if r["type"] not in NOT_A_PAPER:
            put("openalex", r, nd(r["doi"]), r["title"])
    for r in orcid:
        put("orcid", r, r["doi"], r["title"])
    for r in crossref:
        if r.get("title") and r.get("type") != "peer-review":
            put("crossref", r, nd(r["DOI"]), r["title"][0])
    for r in extra:
        put("extra", r, nd(r.get("doi")), r["title"])

    slugs = {(p["doi"] or tkey(p["title"])): p["slug"] for p in prev if p.get("slug")}
    works = []
    for g in groups:
        # a published paper outranks its own preprint
        def best(src):
            L = g.get(src, [])
            pre = lambda x: nd(x.get("doi") or x.get("DOI")).startswith(("10.21203", "10.1101", "10.64898"))
            return sorted(L, key=pre)[0] if L else {}
        ep, oa, orc, cr, xt = (best(s) for s in ("epmc", "openalex", "orcid", "crossref", "extra"))
        title = clean(ep.get("title") or (cr.get("title") or [""])[0] or oa.get("title")
                      or orc.get("title") or xt.get("title")).rstrip(".")
        if re.match(r"(corrigendum|erratum|correction|author response)\b", title, re.I):
            continue
        doi = nd(ep.get("doi")) or nd(cr.get("DOI")) or nd(oa.get("doi")) or orc.get("doi", "") \
            or nd(xt.get("doi"))

        cr_auth = [clean(f"{a.get('given', '')} {a.get('family', '')}") for a in cr.get("author", [])
                   if a.get("family")]
        oa_auth = [clean(a) for a in oa.get("authorships") or [] if a and "doi.org" not in a.lower()]
        ep_auth = [clean(f"{a.get('firstName', '')} {a['lastName']}") for a in
                   (ep.get("authorList") or {}).get("author", []) if a.get("lastName")]
        authors = next((a for a in (cr_auth, oa_auth, ep_auth, xt.get("authors") or [])
                        if a and any(SELF.search(x) for x in a)), cr_auth or oa_auth or ep_auth)
        if not any(SELF.search(a) for a in authors):
            continue                                  # someone else's, or authorship unknown

        ji = ep.get("journalInfo") or {}
        jr = ji.get("journal") or {}
        loc = (oa.get("primary_location") or {})
        bib = oa.get("biblio") or {}
        lics = [ep.get("license")] + [x.get("URL") for x in cr.get("license", [])] \
            + [(oa.get("best_oa_location") or {}).get("license"), loc.get("license")]
        licence = next((lic_label(x) for x in lics if is_cc(x)), "")
        is_oa = (ep.get("isOpenAccess") == "Y") or bool((oa.get("open_access") or {}).get("is_oa")) \
            or bool(licence)

        upd = cr.get("updated-by") or []
        types = [t for t in (ep.get("pubTypeList") or {}).get("pubType", []) if t]
        retr = next((u for u in upd if u.get("type") == "retraction"), None)
        retracted = bool(retr or oa.get("is_retracted") or "Retracted Publication" in types
                         or title.lower().startswith("retracted"))
        notices = [{"type": u.get("type"), "doi": u.get("DOI"),
                    "date": "-".join(f"{x:02d}" for x in (u.get("updated") or {}).get("date-parts", [[0]])[0])}
                   for u in {x.get("DOI"): x for x in upd}.values()]

        pages = ep.get("pageInfo") or cr.get("page") or cr.get("article-number") or ""
        if not pages and bib.get("first_page"):
            pages = bib["first_page"] + (f"-{bib['last_page']}" if bib.get("last_page")
                                         and bib["last_page"] != bib["first_page"] else "")
        urls = [{"url": u["url"], "style": u.get("documentStyle") or "",
                 "availability": u.get("availability") or "", "site": u.get("site") or ""}
                for u in (ep.get("fullTextUrlList") or {}).get("fullTextUrl", []) if u.get("url")]
        o = oa.get("best_oa_location") or {}
        if not urls and (o.get("pdf_url") or o.get("landing_page_url")):
            urls = [{"url": o.get("pdf_url") or o["landing_page_url"],
                     "style": "pdf" if o.get("pdf_url") else "html",
                     "availability": "Open access", "site": "Open-access copy"}]
        if not doi and not urls and loc.get("landing_page_url"):
            urls = [{"url": loc["landing_page_url"], "style": "html", "availability": "",
                     "site": "Publisher page"}]

        works.append({
            "doi": doi, "pmid": ep.get("pmid") or "", "pmcid": ep.get("pmcid") or "",
            "title": re.sub(r"^RETRACTED:?\s*", "", title), "authors": authors,
            "journal": clean(jr.get("title") or (cr.get("container-title") or [""])[0]
                             or (loc.get("source") or {}).get("display_name")
                             or orc.get("journal") or xt.get("journal") or ""),
            "journal_iso": jr.get("isoabbreviation") or (cr.get("short-container-title") or [""])[0:1][0]
            if (jr or cr.get("short-container-title")) else "",
            "issn": jr.get("issn") or jr.get("essn") or (cr.get("ISSN") or [""])[0],
            "volume": str(ji.get("volume") or cr.get("volume") or bib.get("volume") or ""),
            "issue": str(ji.get("issue") or cr.get("issue") or bib.get("issue") or ""),
            "pages": pages,
            "year": str(ep.get("pubYear") or cr_date(cr)[:4] or oa.get("publication_year")
                        or orc.get("year") or xt.get("year") or ""),
            "pub_date": ep.get("firstPublicationDate") or cr_date(cr)
            or oa.get("publication_date") or "",
            "kind": kind(oa, ep, cr, orc), "retracted": retracted, "notices": notices,
            "abstract_raw": ep.get("abstractText") or cr.get("abstract")
            or inverted(oa.get("abstract_inverted_index")),
            "keywords": [clean(k) for k in (ep.get("keywordList") or {}).get("keyword", []) if k],
            "mesh": [m["descriptorName"] for m in (ep.get("meshHeadingList") or {}).get("meshHeading", [])
                     if m.get("descriptorName")],
            "topics": oa.get("keywords") or [],
            "is_open_access": is_oa, "license": licence,
            "abstract_ok": bool(licence) or ep.get("isOpenAccess") == "Y",
            "in_pmc": ep.get("inPMC") == "Y",
            "cited_openalex": oa.get("cited_by_count"), "cited_epmc": ep.get("citedByCount"),
            "full_text_urls": urls, "openalex_id": oa.get("id") or "",
            "epmc_source": ep.get("source") or "", "epmc_id": ep.get("id") or "",
            "found_in": sorted({"epmc": "Europe PMC", "openalex": "OpenAlex", "orcid": "ORCID",
                                "crossref": "Crossref", "extra": "Web of Science"}[s] for s in g),
        })

    kept = {p["doi"] or tkey(p["title"]): p for p in prev}
    for r in works:
        if not r["abstract_ok"]:
            r["abstract_raw"] = ""
        elif not r["abstract_raw"]:
            r["abstract_raw"] = kept.get(r["doi"] or tkey(r["title"]), {}).get("abstract_raw", "")
    skip = json.loads((ROOT / "config/profile.json").read_text(encoding="utf-8")).get("exclude_dois", [])
    works = [r for r in works if r["doi"] not in skip]
    works.sort(key=lambda r: (r["year"], r["pub_date"], r["title"]), reverse=True)
    used = set(slugs.values())
    for r in works:                                   # published addresses never change
        k = r["doi"] or tkey(r["title"])
        s = slugs.get(k)
        if not s:
            b = re.sub(r"[^a-z0-9]+", "-", r["title"].lower()).strip("-")
            b = (b[:80].rsplit("-", 1)[0] if len(b) > 80 else b) or "paper"
            s, n = b, 2
            while s in used:
                s, n = f"{b}-{n}", n + 1
        used.add(s)
        r["slug"] = s
    return works


def main() -> int:
    CACHE.mkdir(parents=True, exist_ok=True)
    jobs = {"orcid": src_orcid, "crossref": src_crossref, "europepmc": src_europepmc,
            "openalex": src_openalex}
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda kv: load_source(*kv), jobs.items()))
    S = {n: d for n, d, _ in got}
    for n, d, st in got:
        print(f"  {n:10} {len(d):4} records  {st}")
    extra = json.loads((DATA / "extra_works.json").read_text(encoding="utf-8"))

    dois = sorted({d for d in [nd(r.get("doi")) for r in S["europepmc"] + S["openalex"] + extra]
                   + [r["doi"] for r in S["orcid"]] if d and "," not in d})
    # Fetch featured records even before author indexes catch up.
    profile = json.loads((ROOT / "config/profile.json").read_text(encoding="utf-8"))
    featured = profile.get("featured_dois", [])
    dois = sorted(set(dois).union(featured))
    _, det, st = load_source("crossref_details", lambda: crossref_details(dois))
    print(f"  {'details':10} {len(det):4} of {len(dois)} DOIs  {st}")
    cr = {i["DOI"].lower(): i for i in S["crossref"] + det}

    prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"works": []}
    works = merge(S["orcid"], list(cr.values()), S["europepmc"], S["openalex"], extra, prev["works"])
    # Retain a verified featured record during temporary Crossref outages.
    present = {w["doi"] for w in works}
    works.extend(w for w in prev["works"] if w["doi"] in featured and w["doi"] not in present
                 and w["doi"] not in profile.get("exclude_dois", [])
                 and not any(tkey(v["title"]) == tkey(w["title"]) for v in works))
    works.sort(key=lambda w: (w["year"], w["pub_date"], w["title"]), reverse=True)
    if len(works) < 0.95 * len(prev["works"]):
        sys.exit(f"refusing to shrink the catalogue from {len(prev['works'])} to {len(works)}")

    old = {p["slug"]: p for p in prev["works"]}
    new = [w for w in works if w["slug"] not in old]
    today = date.today().isoformat()
    vol = ("cited_openalex", "cited_epmc", "updated")
    core = lambda w: {k: v for k, v in w.items() if k not in vol}
    for w in works:                                   # honest per-page "last changed" date
        o = old.get(w["slug"])
        w["updated"] = o["updated"] if o and o.get("updated") and core(o) == core(w) else today
    changed = works != prev["works"]
    if changed:
        OUT.write_text(json.dumps({"collected": today, "works": works}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"  merged: {len(works)} works, {len(new)} new, "
          f"{'changed' if changed else 'no change'}")
    for w in new[:15]:
        print(f"    + {w['year']} {w['title'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
