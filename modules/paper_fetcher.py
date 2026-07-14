import requests
import re
import os
import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import List, Dict, Optional


class PaperFetcher:
    def __init__(self, config: dict):
        self.email = config.get("email", "researcher@example.com")
        self.api_key = config.get("api_key", "")
        # Optional user-supplied DOI resolver (e.g. an institutional OpenURL / library
        # link resolver). Generic base URL; "{doi}" is substituted, else appended.
        self.custom_resolver = config.get("custom_resolver", "")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "ResearchPal/1.0 (academic research tool)"})

    # ── PubMed ──────────────────────────────────────────────────────────────

    def search_pubmed(self, query: str, max_results: int = 20) -> List[Dict]:
        results = []
        try:
            params = {
                "db": "pubmed",
                "term": query,
                "retmax": max_results,
                "retmode": "json",
                "email": self.email,
            }
            if self.api_key:
                params["api_key"] = self.api_key

            r = self.session.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                params=params,
                timeout=15,
            )
            ids = r.json().get("esearchresult", {}).get("idlist", [])
            if not ids:
                return []

            time.sleep(0.4)

            fetch_params = {
                "db": "pubmed",
                "id": ",".join(ids),
                "retmode": "xml",
                "email": self.email,
            }
            if self.api_key:
                fetch_params["api_key"] = self.api_key

            fr = self.session.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                params=fetch_params,
                timeout=30,
            )

            root = ET.fromstring(fr.text)
            for article in root.findall(".//PubmedArticle"):
                results.append(self._parse_pubmed_article(article))

        except Exception as e:
            print(f"PubMed error: {e}")

        return [r for r in results if r]

    def _parse_pubmed_article(self, article) -> Optional[Dict]:
        try:
            title_el = article.find(".//ArticleTitle")
            title = "".join(title_el.itertext()).strip() if title_el is not None else "Unknown"

            authors = []
            for a in article.findall(".//Author"):
                last = a.find("LastName")
                fore = a.find("ForeName")
                if last is not None:
                    authors.append(f"{last.text}{', ' + fore.text if fore is not None else ''}")

            abstract_el = article.find(".//AbstractText")
            abstract = "".join(abstract_el.itertext()).strip() if abstract_el is not None else ""

            year_el = article.find(".//PubDate/Year")
            year = year_el.text if year_el is not None else ""

            pmid_el = article.find(".//PMID")
            pmid = pmid_el.text if pmid_el is not None else ""

            doi, pmc_id = "", ""
            for id_el in article.findall(".//ArticleId"):
                if id_el.get("IdType") == "doi":
                    doi = id_el.text or ""
                elif id_el.get("IdType") == "pmc":
                    pmc_id = id_el.text or ""

            pdf_url = None
            if pmc_id:
                pdf_url = f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmc_id}/pdf/"
            elif doi:
                pdf_url = self._unpaywall_pdf(doi)

            return {
                "source": "PubMed",
                "title": title,
                "authors": authors,
                "year": year,
                "abstract": abstract,
                "doi": doi,
                "pmid": pmid,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
                "pdf_url": pdf_url,
            }
        except Exception:
            return None

    # ── arXiv ───────────────────────────────────────────────────────────────

    def search_arxiv(self, query: str, max_results: int = 20) -> List[Dict]:
        results = []
        try:
            r = self.session.get(
                "http://export.arxiv.org/api/query",
                params={"search_query": f"all:{query}", "start": 0, "max_results": max_results},
                timeout=15,
            )
            root = ET.fromstring(r.text)
            ns = {"a": "http://www.w3.org/2005/Atom"}

            for entry in root.findall("a:entry", ns):
                title_el = entry.find("a:title", ns)
                summary_el = entry.find("a:summary", ns)
                pub_el = entry.find("a:published", ns)
                id_el = entry.find("a:id", ns)

                authors = [
                    a.find("a:name", ns).text
                    for a in entry.findall("a:author", ns)
                    if a.find("a:name", ns) is not None
                ]

                pdf_url = None
                for link in entry.findall("a:link", ns):
                    if link.get("type") == "application/pdf":
                        pdf_url = link.get("href")

                arxiv_id = id_el.text.split("/")[-1] if id_el is not None else ""
                if not pdf_url:
                    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

                results.append(
                    {
                        "source": "arXiv",
                        "title": title_el.text.strip() if title_el is not None else "Unknown",
                        "authors": authors,
                        "year": pub_el.text[:4] if pub_el is not None else "",
                        "abstract": summary_el.text.strip() if summary_el is not None else "",
                        "doi": "",
                        "url": f"https://arxiv.org/abs/{arxiv_id}",
                        "pdf_url": pdf_url,
                    }
                )
        except Exception as e:
            print(f"arXiv error: {e}")
        return results

    # ── bioRxiv ─────────────────────────────────────────────────────────────

    def search_biorxiv(self, query: str, max_results: int = 20) -> List[Dict]:
        results = []
        try:
            today = time.strftime("%Y-%m-%d")
            r = self.session.get(
                f"https://api.biorxiv.org/details/biorxiv/2022-01-01/{today}/0/json",
                timeout=15,
            )
            data = r.json()
            collection = data.get("collection", [])

            query_terms = query.lower().split()
            for paper in collection:
                haystack = (paper.get("title", "") + " " + paper.get("abstract", "")).lower()
                if any(t in haystack for t in query_terms):
                    doi = paper.get("doi", "")
                    results.append(
                        {
                            "source": "bioRxiv",
                            "title": paper.get("title", ""),
                            "authors": paper.get("authors", "").split("; "),
                            "year": paper.get("date", "")[:4],
                            "abstract": paper.get("abstract", ""),
                            "doi": doi,
                            "url": f"https://www.biorxiv.org/content/{doi}" if doi else "",
                            "pdf_url": f"https://www.biorxiv.org/content/{doi}.full.pdf" if doi else None,
                        }
                    )
                    if len(results) >= max_results:
                        break
        except Exception as e:
            print(f"bioRxiv error: {e}")
        return results

    # ── DOI fetch (legal open-access resolvers) ──────────────────────────────

    @staticmethod
    def _norm_doi(doi: str) -> str:
        doi = (doi or "").strip()
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.I)
        doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
        return doi.strip()

    def fetch_by_doi(self, doi: str) -> Optional[Dict]:
        """Resolve a DOI to metadata + a LEGAL open-access PDF link.
        Sources: OpenAlex, Unpaywall, Crossref, Europe PMC. Returns a result dict or None."""
        doi = self._norm_doi(doi)
        if not doi or "/" not in doi:
            return None

        meta = self._openalex_by_doi(doi) or {}
        if not meta.get("title"):
            meta.update(self._crossref_meta(doi))

        pdf = meta.get("pdf_url") or self._unpaywall_pdf(doi) or self._europepmc_pdf(doi)

        # Fall back to a user-configured resolver (institutional/library) if no OA PDF
        if not pdf and self.custom_resolver:
            pdf = self._custom_resolve(doi)

        if not meta.get("title") and not pdf:
            return None

        return {
            "source": "DOI",
            "title": meta.get("title", f"DOI {doi}"),
            "authors": meta.get("authors", []),
            "year": meta.get("year", ""),
            "abstract": meta.get("abstract", ""),
            "doi": doi,
            "url": f"https://doi.org/{doi}",
            "pdf_url": pdf,
            "oa": bool(pdf),
        }

    def _custom_resolve(self, doi: str) -> Optional[str]:
        base = self.custom_resolver.strip()
        if not base:
            return None
        if "{doi}" in base:
            return base.replace("{doi}", doi)
        return base.rstrip("/") + "/" + doi

    def _openalex_by_doi(self, doi: str) -> Optional[Dict]:
        try:
            r = self.session.get(f"https://api.openalex.org/works/doi:{doi}",
                                 params={"mailto": self.email}, timeout=10)
            if r.status_code != 200:
                return None
            d = r.json()
            authors = [a.get("author", {}).get("display_name", "")
                       for a in d.get("authorships", [])][:25]
            pdf = None
            for loc_key in ("best_oa_location", "primary_location"):
                loc = d.get(loc_key) or {}
                pdf = loc.get("pdf_url") or pdf
            # reconstruct abstract from inverted index
            abstract = ""
            inv = d.get("abstract_inverted_index")
            if inv:
                pos = {}
                for word, idxs in inv.items():
                    for i in idxs:
                        pos[i] = word
                abstract = " ".join(pos[i] for i in sorted(pos))[:2000]
            return {
                "title": (d.get("title") or "").strip(),
                "authors": [a for a in authors if a],
                "year": str(d.get("publication_year", "")),
                "abstract": abstract,
                "pdf_url": pdf,
            }
        except Exception as e:
            print(f"OpenAlex error: {e}")
            return None

    def _crossref_meta(self, doi: str) -> Dict:
        try:
            r = self.session.get(f"https://api.crossref.org/works/{doi}",
                                 params={"mailto": self.email}, timeout=10)
            if r.status_code != 200:
                return {}
            m = r.json().get("message", {})
            authors = [f"{a.get('family','')}, {a.get('given','')}".strip(", ")
                       for a in m.get("author", [])]
            year = ""
            for k in ("published-print", "published-online", "issued"):
                parts = m.get(k, {}).get("date-parts", [[None]])
                if parts and parts[0] and parts[0][0]:
                    year = str(parts[0][0]); break
            title = (m.get("title") or [""])[0]
            return {"title": title.strip(), "authors": authors, "year": year,
                    "journal": (m.get("container-title") or [""])[0]}
        except Exception as e:
            print(f"Crossref error: {e}")
            return {}

    def _europepmc_pdf(self, doi: str) -> Optional[str]:
        try:
            r = self.session.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": f"DOI:{doi}", "format": "json", "resultType": "core"},
                timeout=10)
            res = r.json().get("resultList", {}).get("result", [])
            if not res:
                return None
            rec = res[0]
            pmcid = rec.get("pmcid")
            if pmcid:
                return f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextPDF"
            for u in rec.get("fullTextUrlList", {}).get("fullTextUrl", []):
                if u.get("documentStyle") == "pdf" and u.get("availabilityCode") == "OA":
                    return u.get("url")
        except Exception as e:
            print(f"Europe PMC error: {e}")
        return None

    # ── Helpers ─────────────────────────────────────────────────────────────

    def _unpaywall_pdf(self, doi: str) -> Optional[str]:
        try:
            r = self.session.get(
                f"https://api.unpaywall.org/v2/{doi}?email={self.email}",
                timeout=5,
            )
            if r.status_code == 200:
                loc = r.json().get("best_oa_location")
                if loc:
                    return loc.get("url_for_pdf") or loc.get("url")
        except Exception:
            pass
        return None

    def download_pdf(self, url: str, title: str, save_dir: str) -> Optional[str]:
        try:
            safe = re.sub(r"[^\w\s-]", "", title)[:80].strip()
            safe = re.sub(r"[-\s]+", "_", safe)
            filepath = os.path.join(save_dir, f"{safe}.pdf")

            if os.path.exists(filepath):
                return filepath

            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
            r = self.session.get(url, headers=headers, timeout=60, stream=True)

            ct = r.headers.get("content-type", "")
            if r.status_code == 200 and ("pdf" in ct or url.endswith(".pdf")):
                with open(filepath, "wb") as f:
                    for chunk in r.iter_content(8192):
                        f.write(chunk)
                return filepath
        except Exception as e:
            print(f"Download error: {e}")
        return None
