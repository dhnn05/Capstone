"""Melatih model pengenal maksud (intent) dari data/intents.csv.

Jalankan:  python train.py
Hasil:     model.joblib
"""
import csv
import warnings
from collections import Counter
from pathlib import Path

import joblib
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline

from nlp import preprocess

BASE = Path(__file__).parent
DATA_PATH = BASE / "data" / "intents.csv"
MODEL_PATH = BASE / "model.joblib"


def load_data():
    with open(DATA_PATH, newline="", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    return [preprocess(r["text"]) for r in rows], [r["intent"] for r in rows]


def build_pipeline():
    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5))),
        ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", C=10)),
    ])


def train_and_save(verbose=True):
    X, y = load_data()
    if verbose:
        print("Jumlah data:", len(X), dict(Counter(y)))
        n_splits = min(5, min(Counter(y).values()))
        pred = cross_val_predict(build_pipeline(), X, y, cv=StratifiedKFold(n_splits, shuffle=True, random_state=42))
        print("\nHasil evaluasi (cross-validation):")
        print(classification_report(y, pred, zero_division=0))
    model = build_pipeline().fit(X, y)
    joblib.dump(model, MODEL_PATH)
    if verbose:
        print("Model disimpan ke", MODEL_PATH.name)
    return model


def load_model():
    """Baca model.joblib. Jika tidak ada, rusak, atau dibuat dengan versi scikit-learn yang berbeda,
    model dilatih ulang dari data/intents.csv."""
    if MODEL_PATH.exists():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", InconsistentVersionWarning)
                return joblib.load(MODEL_PATH)
        except Exception as err:
            print("Model lama tidak bisa dipakai (%s). Melatih ulang dari data/intents.csv..." % type(err).__name__)
    return train_and_save(verbose=False)


if __name__ == "__main__":
    train_and_save()
