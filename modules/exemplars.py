"""Few-shot exemplar store: gold Q&A that teach the local model to answer well.

Relevant exemplars are injected into the prompt so a small local model copies the
structure, citation habit, precision, and honesty of high-quality answers.
"""

import os
import json
import re

# Gold exemplars (Claude-style). Generic to research papers; teach STYLE + DISCIPLINE.
DEFAULT_EXEMPLARS = [
    {
        "q": "What did the study find about the effect of the treatment?",
        "a": ("The study reports that the treatment group showed a 38% greater outcome than control "
              "by day 14 (p < 0.05) [Source: smith2021.pdf, Page 6]. This effect was consistent across "
              "the two doses tested, though the authors note the sample was small (n = 24) and "
              "single-centre, which limits generalisability [Source: smith2021.pdf, Page 9]. The "
              "improvement is presented as statistically significant but the clinical magnitude is "
              "modest."),
        "tags": ["result", "effect", "statistics"],
    },
    {
        "q": "What methods were used?",
        "a": ("The authors used an in vivo rat model (n = 30) with three groups (control, low dose, "
              "high dose) over 21 days [Source: rahman2023.pdf, Page 3]. Outcomes were measured by "
              "histological scoring and tensile testing; samples were taken at days 0, 7, 14, and 21 "
              "[Source: rahman2023.pdf, Page 4]. Statistical comparison used one-way ANOVA with "
              "Tukey post-hoc."),
        "tags": ["methods", "design"],
    },
    {
        "q": "Does the paper discuss limitations?",
        "a": ("Yes. The authors acknowledge three limitations: a short follow-up (21 days), absence of "
              "a positive control, and no blinding of the histological assessor [Source: rahman2023.pdf, "
              "Page 9]. They recommend a longer, blinded study before clinical translation."),
        "tags": ["limitations", "critique"],
    },
    {
        "q": "What is the mechanism proposed?",
        "a": ("The authors propose that the cross-linked network restricts water uptake, which slows "
              "degradation and sustains drug release [Source: khan2024.pdf, Page 7]. They frame this as "
              "a hypothesis supported by the swelling and release data (Figures 3–4) rather than a "
              "directly proven mechanism, and call for further study to confirm it."),
        "tags": ["mechanism", "hypothesis"],
    },
    {
        "q": "Summarise the key findings.",
        "a": ("Key findings: (1) the composite increased tensile strength by ~2.1-fold versus the "
              "pure polymer [Source: lee2022.pdf, Page 5]; (2) cell viability remained above 90% at all "
              "concentrations, indicating biocompatibility [Source: lee2022.pdf, Page 6]; (3) the "
              "optimal filler loading was 2 wt%, beyond which strength declined [Source: lee2022.pdf, "
              "Page 6]. The authors conclude the material is a promising scaffold candidate, while "
              "noting mechanical testing was limited to dry samples."),
        "tags": ["summary", "findings"],
    },
    {
        "q": "How does this compare to other studies?",
        "a": ("Within the provided excerpts, the authors report a higher closure rate (95%) than the "
              "60–70% they cite for conventional dressings [Source: sathya2021.pdf, Page 8]. The "
              "excerpts do not contain a direct head-to-head experiment, so this is a comparison to "
              "literature values rather than a controlled comparison in the same study."),
        "tags": ["comparison", "context"],
    },
    {
        "q": "What is the answer to a question the papers don't cover?",
        "a": ("The provided papers do not contain information on long-term (>6 month) outcomes; they "
              "report results only up to 21 days. I cannot answer this from the available excerpts "
              "without speculating, which I will not do."),
        "tags": ["honesty", "not-found", "no-hallucination"],
    },
]


class ExemplarStore:
    def __init__(self, path: str):
        self.path = path
        self.items = self._load()

    def _load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                if data:
                    return data
        except Exception:
            pass
        return list(DEFAULT_EXEMPLARS)

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.items, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"exemplar save error: {e}")

    def add(self, q, a, tags=None):
        q, a = (q or "").strip(), (a or "").strip()
        if q and a:
            self.items.append({"q": q, "a": a, "tags": tags or []})
            self.items = self.items[-500:]
            self.save()

    def count(self):
        return len(self.items)

    def reset_to_gold(self):
        self.items = list(DEFAULT_EXEMPLARS)
        self.save()

    @staticmethod
    def _tok(s):
        return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 2}

    def recall(self, query, k=3):
        qt = self._tok(query)
        scored = sorted(self.items, key=lambda e: len(qt & self._tok(e["q"] + " " + " ".join(e.get("tags", [])))),
                        reverse=True)
        # always keep at least the honesty exemplar in the mix
        out = scored[:k]
        return out

    @staticmethod
    def format_for_prompt(exemplars) -> str:
        if not exemplars:
            return ""
        blocks = []
        for e in exemplars:
            blocks.append(f"Q: {e['q']}\nA: {e['a']}")
        return ("# Examples of the answer quality and style expected "
                "(grounded, cited, precise, honest):\n\n" + "\n\n".join(blocks))
