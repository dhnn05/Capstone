import train


def test_model_rusak_dilatih_ulang(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "MODEL_PATH", tmp_path / "model.joblib")
    (tmp_path / "model.joblib").write_bytes(b"ini bukan model")
    model = train.load_model()
    assert hasattr(model, "predict_proba")
    assert (tmp_path / "model.joblib").stat().st_size > 100   # diganti model yang valid


def test_tanpa_model_dilatih_otomatis(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "MODEL_PATH", tmp_path / "model.joblib")
    assert hasattr(train.load_model(), "predict_proba")
