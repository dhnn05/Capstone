"""Latih model pengenal maksud secara lokal atau dari Google Colab."""
import csv
import hashlib
import json
import warnings
from collections import Counter
from pathlib import Path

import joblib
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import FeatureUnion, Pipeline
from threadpoolctl import threadpool_limits

from nlp import preprocess


BASE = Path(__file__).parent
DATA_PATH = BASE / "data" / "intents.csv"
MODEL_PATH = BASE / "model.joblib"


def load_data(path=None):
    path = path if path is not None else DATA_PATH
    with open(path, newline="", encoding="utf8") as file:
        rows = list(csv.DictReader(file))
    return [preprocess(row["text"]) for row in rows], [row["intent"] for row in rows]


def training_signature(texts, labels):
    examples = json.dumps(list(zip(texts, labels)), ensure_ascii=False).encode("utf8")
    return hashlib.sha256(examples).hexdigest()


def check_test_data(train_texts, test_texts):
    overlap = sorted(set(train_texts) & set(test_texts))
    if overlap:
        raise ValueError(f"{len(overlap)} kalimat uji juga ada di data latih setelah normalisasi: {overlap[:3]}")


def build_pipeline(c=10, use_words=False):
    chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
    features = chars
    if use_words:
        words = TfidfVectorizer(ngram_range=(1, 2), token_pattern=r"\b\w+\b", sublinear_tf=True)
        features = FeatureUnion([("karakter", chars), ("kata", words)])
    return Pipeline([
        ("tfidf", features),
        ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", C=c)),
    ])


def fit_model(texts, labels, verbose=False):
    counts = Counter(labels)
    if len(counts) < 2 or min(counts.values()) < 2:
        raise ValueError("Training perlu setidaknya dua intent dan dua contoh untuk setiap intent.")
    cv = StratifiedKFold(min(5, min(counts.values())), shuffle=True, random_state=42)
    candidates = [(10, False), (50, False), (10, True), (50, True)]
    if verbose:
        print(f"Data latih: {len(texts)} kalimat | {len(counts)} intent")
    with threadpool_limits(limits=1):
        ranked = []
        for c, use_words in candidates:
            candidate = build_pipeline(c=c, use_words=use_words)
            score = cross_val_score(candidate, texts, labels, cv=cv, scoring="f1_macro").mean()
            ranked.append((score, candidate))
            if verbose:
                print(f"C={c:2d} | fitur {'karakter+kata' if use_words else 'karakter':13} | macro-F1 {score:.3f}")
        best_score, model = max(ranked, key=lambda item: item[0])
        model.fit(texts, labels)
    model.training_data_signature_ = training_signature(texts, labels)
    if verbose:
        print(f"Macro-F1 cross-validation terpilih: {best_score:.3f}")
    return model


def train_and_save(verbose=True):
    model = fit_model(*load_data(), verbose=verbose)
    joblib.dump(model, MODEL_PATH)
    if verbose:
        print(f"Model disimpan ke {MODEL_PATH.name}")
    return model


def load_model():
    """Gunakan model yang cocok dengan versi library dan data latih saat ini."""
    if MODEL_PATH.exists():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", InconsistentVersionWarning)
                model = joblib.load(MODEL_PATH)
            if getattr(model, "training_data_signature_", None) == training_signature(*load_data()):
                return model
            print("Data latih telah berubah. Melatih model ulang dari intents.csv.")
        except Exception as error:
            print(f"Model lama tidak bisa dipakai ({type(error).__name__}). Melatih ulang dari intents.csv.")
    return train_and_save(verbose=False)


if __name__ == "__main__":
    train_and_save()
