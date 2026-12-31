#!/usr/bin/env python3
"""Copy the freshly built site/ into the root of the deploy repository.

    python sync_site.py <repository folder>
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEEP = {".git", ".github", "_generator"}


def readme(cfg, n):
    u = cfg["site_url"]
    return f"""# {cfg['name']}: publications

{cfg['bio_canonical']}

**Website: <{u}>**

- ORCID: [{cfg['orcid']}](https://orcid.org/{cfg['orcid']})
- Affiliation: {cfg['affiliation']}

{n} publications with individual pages, keywords, citation files and DOI links where available.
The list is refreshed automatically from ORCID, Crossref, OpenAlex and Europe PMC.

Subject guides: [AI research in medicine and bioinformatics]({u}/guides/ai-research/) · [AI in periodontics]({u}/guides/ai-in-periodontics/) · [AI for dental images]({u}/guides/dental-imaging-ai/) · [Bioinformatics in periodontics]({u}/guides/bioinformatics-in-periodontics/). Open code: [projects]({u}/projects/).

| File | Contents |
| --- | --- |
| [publications.json]({u}/api/publications.json) | every record, structured |
| [publications.csv]({u}/api/publications.csv) | spreadsheet |
| [rag.jsonl]({u}/api/rag.jsonl) | one text passage per publication, for retrieval systems |
| [projects.json]({u}/api/projects.json) | open projects with code links and results |
| [llms-full.txt]({u}/llms-full.txt) | whole catalogue as plain text |
| [publications.bib]({u}/publications.bib) | BibTeX |
"""


def sync(repo: Path):
    site = ROOT / "site"
    if not (site / "index.html").exists() or not (repo / ".git").exists():
        sys.exit("nothing to publish, or the target is not a git repository")
    for x in repo.iterdir():
        if x.name not in KEEP:
            shutil.rmtree(x) if x.is_dir() else x.unlink()
    shutil.copytree(site, repo, dirs_exist_ok=True)
    cfg = json.loads((ROOT / "config/profile.json").read_text(encoding="utf-8"))
    n = len(json.loads((ROOT / "data/works.json").read_text(encoding="utf-8"))["works"])
    (repo / "README.md").write_text(readme(cfg, n), encoding="utf-8")
    (repo / ".gitignore").write_text("_generator/site/\n__pycache__/\n", encoding="utf-8")


if __name__ == "__main__":
    sync(Path(sys.argv[1]).resolve())
