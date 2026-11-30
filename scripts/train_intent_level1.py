"""Level 1 intent model: character n-grams + logistic regression."""
import json
import time
from datetime import date
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "intent"
OUT = ROOT / "models" / "intent" / "level1.joblib"


def load(name):
    lines = (DATA / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


train = load("train.jsonl")
texts = [r["text"] for r in train]
intents = [r["intent"] for r in train]

pipeline = Pipeline([
    ("features", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)),
    ("model", LogisticRegression(max_iter=2000, class_weight="balanced")),
])
start = time.time()
pipeline.fit(texts, intents)
print(f"trained on {len(texts)} sentences in {time.time() - start:.0f} s")

OUT.parent.mkdir(parents=True, exist_ok=True)
joblib.dump({"kind": "text", "pipeline": pipeline, "trained": str(date.today())}, OUT)
print("saved", OUT)