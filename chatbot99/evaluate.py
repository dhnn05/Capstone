"""Uji model intent yang digunakan aplikasi pada kalimat yang ditahan."""
from sklearn.metrics import classification_report, f1_score

from train import DATA_PATH, check_test_data, load_data, load_model


def main():
    test_texts, labels = load_data(DATA_PATH.parent / "test_cases.csv")
    train_texts, _ = load_data()
    check_test_data(train_texts, test_texts)
    model = load_model()
    predictions = model.predict(test_texts)
    correct = sum(actual == predicted for actual, predicted in zip(labels, predictions))
    print(f"Data uji: {len(labels)} kalimat, tanpa duplikat dari data latih setelah normalisasi.")
    print(f"Akurasi intent: {correct}/{len(labels)} ({correct / len(labels):.1%}).")
    print(f"Macro-F1 intent: {f1_score(labels, predictions, average='macro', zero_division=0):.3f}")
    print(classification_report(labels, predictions, zero_division=0))
    for text, actual, predicted in zip(test_texts, labels, predictions):
        if actual != predicted:
            print(f"- {text!r} | label={actual} | tebakan={predicted}")


if __name__ == "__main__":
    main()
