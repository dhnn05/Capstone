"""Mengukur akurasi model dengan jujur dan menampilkan kalimat yang salah ditebak.

Jalankan:  python evaluate.py

Ada dua pengukuran:
1. Cross-validation pada data/intents.csv (kalimat latih).
2. Data uji terpisah data/test_cases.csv (kalimat yang TIDAK dipakai melatih).
   Angka nomor 2 lebih bisa dipercaya. Tambahkan chat asli ke file ini untuk mengukur kondisi nyata.
"""
import csv

from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from nlp import preprocess
from train import DATA_PATH, build_pipeline, load_data

TEST_PATH = DATA_PATH.parent / "test_cases.csv"


def main():
    X, y = load_data()
    labels = sorted(set(y))

    n = min(5, min(y.count(c) for c in labels))
    pred = cross_val_predict(build_pipeline(), X, y, cv=StratifiedKFold(n, shuffle=True, random_state=42))
    print("=== 1. Cross-validation pada data latih ===")
    print("Akurasi: %.1f%%" % (100 * sum(a == b for a, b in zip(y, pred)) / len(y)))

    model = build_pipeline().fit(X, y)
    if not TEST_PATH.exists():
        print("\n(data/test_cases.csv belum ada)")
        return
    with open(TEST_PATH, newline="", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    texts = [r["text"] for r in rows]
    truth = [r["intent"] for r in rows]
    proba = model.predict_proba([preprocess(t) for t in texts])
    guess = [str(model.classes_[p.argmax()]) for p in proba]
    ok = sum(a == b for a, b in zip(truth, guess))
    print("\n=== 2. Data uji terpisah (%d kalimat) ===" % len(rows))
    print("Akurasi: %.1f%%" % (100 * ok / len(rows)))
    print(classification_report(truth, guess, zero_division=0))
    print("Kalimat yang salah ditebak:")
    salah = False
    for t, a, b, p in zip(texts, truth, guess, proba):
        if a != b:
            salah = True
            print("  - %r  benar=%s  tebakan=%s (%.2f)" % (t, a, b, p.max()))
    if not salah:
        print("  (tidak ada)")
    print("\nTips: masukkan kalimat yang salah ke data/intents.csv dengan label benar, lalu python train.py.")


if __name__ == "__main__":
    main()
