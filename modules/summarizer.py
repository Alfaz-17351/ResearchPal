import re
from typing import List, Dict, Optional

import pandas as pd


class Summarizer:
    def __init__(self, llm_manager):
        self.llm = llm_manager

    # ── Single paper analysis ────────────────────────────────────────────────

    def summarize_paper(self, text: str, paper_name: str) -> Dict:
        excerpt = text[:6000]
        prompt = f"""Analyze this research paper and provide a structured summary.
Paper filename: {paper_name}

Text:
{excerpt}

Respond in EXACTLY this format (keep the ** markers):
**Title:** [paper title]
**Authors:** [authors if found, else N/A]
**Year:** [year if found, else N/A]
**Objective:** [main research objective, 1-2 sentences]
**Methods:** [key methods used, 2-3 sentences]
**Key Results:** [main findings, 3-5 bullet points starting with •]
**Conclusion:** [main conclusion, 1-2 sentences]
**Keywords:** [5-10 key terms, comma separated]
**Limitations:** [limitations mentioned, or N/A]"""

        response = self.llm.generate(
            prompt, system="You are a scientific paper summarization expert. Be concise and accurate."
        )
        return self._parse_sections(
            response,
            paper_name,
            ["Title", "Authors", "Year", "Objective", "Methods", "Key Results", "Conclusion", "Keywords", "Limitations"],
        )

    def extract_pico(self, text: str, paper_name: str) -> Dict:
        excerpt = text[:5000]
        prompt = f"""Extract the PICO (Population, Intervention, Comparison, Outcome) framework from this biomedical paper.

Text:
{excerpt}

Respond in EXACTLY this format:
**Population:** [who/what was studied — patients, cell lines, animal model, etc.]
**Intervention:** [what was tested — treatment, material, compound, procedure]
**Comparison:** [control group or comparison condition, or N/A]
**Outcome:** [what was measured and key results]
**Study Type:** [RCT / in vitro / in vivo / review / observational / etc.]
**Sample Size:** [if mentioned, else N/A]
**Key Conclusion:** [one-sentence conclusion]"""

        response = self.llm.generate(
            prompt, system="You are a biomedical research expert. Extract PICO elements precisely."
        )
        return self._parse_sections(
            response,
            paper_name,
            ["Population", "Intervention", "Comparison", "Outcome", "Study Type", "Sample Size", "Key Conclusion"],
        )

    def extract_themes(self, text: str, paper_name: str) -> Dict:
        excerpt = text[:5000]
        prompt = f"""Identify the research themes and contributions of this paper.

Text:
{excerpt}

Respond in EXACTLY this format:
**Main Theme:** [primary research theme, 1 sentence]
**Sub-themes:** [3-5 sub-themes as bullet points starting with •]
**Key Concepts:** [important concepts/terms used]
**Research Domain:** [specific field/subdomain]
**Contribution:** [what this paper uniquely adds to the field]
**Relevance:** [why this paper matters, practical impact]"""

        response = self.llm.generate(
            prompt, system="You are a research theme analysis expert."
        )
        return self._parse_sections(
            response,
            paper_name,
            ["Main Theme", "Sub-themes", "Key Concepts", "Research Domain", "Contribution", "Relevance"],
        )

    def find_gaps(self, text: str, paper_name: str) -> Dict:
        excerpt = text[:5000]
        prompt = f"""Identify research gaps and future directions in this paper.

Text:
{excerpt}

Respond in EXACTLY this format:
**Identified Gaps:** [gaps explicitly or implicitly revealed by this paper]
**Limitations:** [study limitations the authors acknowledge]
**Future Directions:** [future research suggested by authors]
**Open Questions:** [unresolved scientific questions remaining]
**Opportunities:** [specific research opportunities for follow-up work]"""

        response = self.llm.generate(
            prompt, system="You are a research gap analysis expert."
        )
        return self._parse_sections(
            response,
            paper_name,
            ["Identified Gaps", "Limitations", "Future Directions", "Open Questions", "Opportunities"],
        )

    def extract_for_matrix(self, text: str, paper_name: str) -> Dict:
        excerpt = text[:5000]
        prompt = f"""Extract key data points from this paper for a literature comparison matrix.

Text:
{excerpt}

Respond in EXACTLY this format (one line per field):
**Title:** [paper title]
**Year:** [year]
**First Author:** [first author surname et al.]
**Study Type:** [in vitro / in vivo / clinical / review / computational / etc.]
**Material or Compound:** [main material or compound studied]
**Application:** [application area, e.g. wound healing, drug delivery]
**Key Method:** [main analytical/experimental method]
**Main Finding:** [most important result, 1 sentence]
**Outcome Metrics:** [key metrics measured, e.g. cell viability, tensile strength]
**Sample Size:** [if applicable, else N/A]"""

        response = self.llm.generate(
            prompt, system="You are a systematic literature review expert."
        )
        return self._parse_sections(
            response,
            paper_name,
            ["Title", "Year", "First Author", "Study Type", "Material or Compound",
             "Application", "Key Method", "Main Finding", "Outcome Metrics", "Sample Size"],
        )

    def generate_literature_review(self, summaries: List[Dict], topic: str) -> str:
        """Generate a connected, cited literature review paragraph from paper summaries."""
        if not summaries:
            return ""

        summary_text = ""
        for i, s in enumerate(summaries, 1):
            paper = s.get("paper", f"Paper {i}")
            obj = s.get("Objective", s.get("Main Theme", ""))
            results = s.get("Key Results", s.get("Main Finding", ""))
            summary_text += f"[{i}] {paper}: {obj} {results}\n\n"

        prompt = f"""Write a coherent, academic literature review section on the topic: "{topic}"

Use ONLY the following paper summaries as sources. Cite them using [number] format (e.g., [1], [2,3]).
Connect ideas thematically, identify agreements and contradictions, and synthesize findings.
Write in formal academic English. Aim for 4-6 paragraphs.

Paper summaries:
{summary_text[:8000]}

Write the literature review section:"""

        return self.llm.generate(
            prompt,
            system=(
                "You are an expert academic writer specializing in literature reviews. "
                "Write in formal, flowing academic prose with proper citations."
            ),
        )

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _parse_sections(self, response: str, paper_name: str, sections: List[str]) -> Dict:
        result: Dict = {"paper": paper_name, "raw": response}
        for section in sections:
            pattern = rf"\*\*{re.escape(section)}:\*\*\s*(.*?)(?=\*\*\w|\Z)"
            m = re.search(pattern, response, re.DOTALL | re.IGNORECASE)
            if m:
                result[section] = m.group(1).strip()
        return result

    def results_to_dataframe(self, results: List[Dict]) -> pd.DataFrame:
        rows = [r for r in results if "error" not in r]
        if not rows:
            return pd.DataFrame()
        cols = [k for k in rows[0] if k not in ("paper", "raw")]
        df = pd.DataFrame(rows)
        ordered = ["paper"] + [c for c in cols if c in df.columns]
        return df[[c for c in ordered if c in df.columns]]
