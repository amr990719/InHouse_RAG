"""Keyword ranking (BM25), to go with vector search.

Vectors find what means the same; keywords find the exact name, number or code a question asks
for ("FINEMP1042", "§ 7"). The two are merged by rank. A keyword match counts for as much as it
covers of the question: a question in English about a German text shares only chance words like
"in" with it, and those must not push the right piece down.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

RRF_K = 60
_STOP = """
what which who whom whose when where why how do does did is are was were be been can could may must
should would will has have had the a an of to in on at for from by with and or if as it its this
that these those there their they we you i me my your our not
was welche welcher welches wer wen wem wann wo warum wie viel viele ist sind war waren wird werden
kann können darf dürfen muss müssen soll hat haben der die das den dem des ein eine einer eines
einem einen und oder für von mit im in am an auf zu zur zum bei nach es sich nicht
que quel quelle quels quelles qui quand où pourquoi comment combien est sont le la les un une des
du de et ou pour par avec dans sur au aux il elle ne pas
qué cuál cuáles quién cuándo dónde por cómo cuánto cuántos es son el los las una unos con para
del al y o en se no
ما ماذا من متى اين كيف كم هل هي هو هذا هذه في على عن الى او و مع التي الذي
"""
_ARABIC_MARKS = re.compile(r"[\u064b-\u065f\u0670\u0640]")


def tokens(text: str) -> list[str]:
    """Words, lower-cased, without Arabic vowel marks and article or an English plural s."""
    text = _ARABIC_MARKS.sub("", unicodedata.normalize("NFKC", text).casefold())
    text = re.sub("[إأآ]", "ا", text)
    out: list[str] = []
    for w in re.findall(r"\w+", text):
        if w.startswith("ال") and len(w) > 4:
            w = w[2:]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


_SKIP = frozenset(tokens(_STOP))


def terms(text: str) -> set[str]:
    """The words that carry meaning: no "the", "what" or "how many"."""
    return set(tokens(text)) - _SKIP


class Keywords:
    """BM25 over a fixed list of texts."""

    def __init__(self, texts: Sequence[str]) -> None:
        self._docs = [Counter(tokens(t)) for t in texts]
        self._len = [sum(d.values()) for d in self._docs]
        self._avg = sum(self._len) / len(self._len) if self._len else 0.0
        self._df: Counter[str] = Counter(w for d in self._docs for w in d)

    def ranking(self, query: str) -> list[tuple[int, float]]:
        """The texts that share a word with the query, best first, each with a weight (0 to 1): the
        root of the share of the query it covers. Rare words count more, also those no text has."""
        n = len(self._docs)
        scores: dict[int, float] = {}
        covered: dict[int, float] = {}
        total = 0.0
        for w in terms(query):
            df = self._df.get(w, 0)
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            total += idf
            if not df:
                continue
            for i, d in enumerate(self._docs):
                if tf := d.get(w, 0):
                    norm = tf + 1.5 * (0.25 + 0.75 * self._len[i] / (self._avg or 1))
                    scores[i] = scores.get(i, 0.0) + idf * tf * 2.5 / norm
                    covered[i] = covered.get(i, 0.0) + idf
        return [
            (i, math.sqrt(covered[i] / total))
            for i in sorted(scores, key=lambda i: (-scores[i], i))
        ]


def outdone(query: str, rows: Sequence[str]) -> set[int]:
    """The table rows that match only a part of what another row matches in the query.

    Asked about Aadhya Patel, the row of Aadhya Singh is left out: the right row has both names. A
    small model mixes such rows up and gives one person's salary for another's. Rows that match
    different words ("Aadhya Patel and Diya Nair") or the same ones ("managers in Pune") all stay.
    """
    asked = terms(query)
    shares = [frozenset(asked & set(tokens(r))) for r in rows]
    best = set(shares)
    lost = {s for s in best if any(s < other for other in best)}
    return {i for i, s in enumerate(shares) if s in lost}


def rrf(ranking: Iterable[int], keywords: Iterable[tuple[int, float]] = ()) -> dict[int, float]:
    """Points from reciprocal rank fusion of a ranking by meaning and one by keywords."""
    points = {i: 1.0 / (RRF_K + rank) for rank, i in enumerate(ranking, 1)}
    for rank, (i, weight) in enumerate(keywords, 1):
        points[i] = points.get(i, 0.0) + weight / (RRF_K + rank)
    return points


def fuse(rankings: Sequence[Sequence[int]]) -> list[int]:
    """Reciprocal rank fusion of rankings over the same list."""
    total: Counter[int] = Counter()
    for r in rankings:
        total.update(rrf(r))
    return best_first(total)


def best_first(points: Mapping[int, float]) -> list[int]:
    return sorted(points, key=lambda i: (-points[i], i))


def by_similarity(query: Sequence[float], vectors: Sequence[Sequence[float]]) -> list[int]:
    """Indices ordered by cosine similarity."""

    def norm(v: Sequence[float]) -> float:
        return math.sqrt(math.sumprod(v, v)) or 1.0

    q = norm(query)
    scores = [math.sumprod(query, v) / (q * norm(v)) for v in vectors]
    return sorted(range(len(vectors)), key=lambda i: (-scores[i], i))
