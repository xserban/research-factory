"""A lexical ranker: TF-IDF similarity of each record to the development seeds (shakedown
la-brief-6).

The embedding ranker (decision 116, `ranking_model`) needs the `ranker` extra and supplied weights;
without them a capped tier served its queue in work-id order, so a brief screened the
alphabetically first 40 of 13k records. This scorer needs nothing beyond the standard library and
fills the same slot: `ranking.compute_ranking` takes it in place of an embedder and records its
`model_id`, so a ranking says which method made it.

Invariants (as for the embedding ranker): it orders and never judges; for fixed inputs the scores
are the same; a work's score is its maximum cosine to any reference text, rounded by the caller.
The vectors are TF-IDF over the reference and candidate texts together (smoothed IDF, sublinear
term frequency, unigrams and bigrams of lowercased words with English stop words removed,
L2-normalised), so a term common to the whole corpus weighs little.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from itertools import pairwise

MODEL_ID = "factory-lexical-tfidf"
VERSION = "1"

_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STOP_WORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "let",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "upon",
        "very",
        "via",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "within",
        "without",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "we",
        "our",
        "paper",
        "propose",
        "proposed",
        "show",
        "shows",
        "method",
        "methods",
        "approach",
        "based",
        "new",
        "using",
        "use",
        "used",
        "results",
        "result",
    ]
)


def terms(text: str) -> list[str]:
    """The unigrams and bigrams of `text`: lowercased words (hyphenated words kept whole), stop
    words and one-character tokens removed before the bigrams are formed."""
    words = [w for w in _WORD.findall(text.lower()) if len(w) > 1 and w not in STOP_WORDS]
    return words + [f"{a} {b}" for a, b in pairwise(words)]


def _vectors(texts: Sequence[str]) -> list[dict[str, float]]:
    counts = [Counter(terms(t)) for t in texts]
    df: Counter[str] = Counter()
    for c in counts:
        df.update(c.keys())
    n = len(texts)
    idf = {term: math.log((1 + n) / (1 + d)) + 1.0 for term, d in df.items()}
    out = []
    for c in counts:
        v = {term: (1.0 + math.log(tf)) * idf[term] for term, tf in c.items()}
        norm = math.sqrt(math.fsum(x * x for x in v.values()))
        out.append({term: x / norm for term, x in v.items()} if norm > 0 else {})
    return out


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return math.fsum(x * b[t] for t, x in a.items() if t in b)


class LexicalScorer:
    """Scores candidates by TF-IDF cosine to the references; the slot of an `Embedder` in
    `ranking.compute_ranking`."""

    model_id = MODEL_ID
    software = f"factory lexical ranker v{VERSION} (standard library)"

    @property
    def weights_hash(self) -> str:
        """No weights: the hash names the version and the stop-word list, which fix the method."""
        spec = f"{VERSION}|{' '.join(sorted(STOP_WORDS))}"
        return hashlib.sha256(spec.encode("utf-8")).hexdigest()

    def scores(self, references: Sequence[str], candidates: Sequence[str]) -> list[float]:
        """Each candidate's maximum cosine to any reference, in candidate order."""
        vectors = _vectors([*references, *candidates])
        refs, cands = vectors[: len(references)], vectors[len(references) :]
        return [max((_cosine(c, r) for r in refs), default=0.0) for c in cands]
