"""AI Service 4: similarity detector (TF-IDF cosine over word 1-2 grams; embeddings can be swapped in)."""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


def similarity_matrix(texts: list[str]) -> np.ndarray:
    if len(texts) < 2:
        return np.zeros((len(texts), len(texts)))
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")
    m = cosine_similarity(vec.fit_transform(texts))
    np.fill_diagonal(m, 0.0)
    return m


def similar_pairs(texts: list[str], threshold: float = 0.9) -> list[tuple[int, int, float]]:
    m = similarity_matrix(texts)
    idx = np.argwhere(np.triu(m, 1) >= threshold)
    return sorted([(int(i), int(j), round(float(m[i, j]), 3)) for i, j in idx], key=lambda t: -t[2])
