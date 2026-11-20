"""Level 2 intent model: multilingual-e5-small sentence vectors + logistic regression."""
import json
import time
from datetime import date
from pathlib import Path

import joblib
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression

ENCODER = "intfloat/multilingual-e5-small"
PREFIX = "query: "                    # e5 was trained with this in front of every query
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "intent"
OUT = ROOT / "models" / "intent" / "level2.joblib"


def load(name):
    lines = (DATA / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


train = load("train.jsonl")
encoder = SentenceTransformer(ENCODER)       # about 470 MB, downloaded once
start = time.time()
vectors = encoder.encode([PREFIX + r["text"] for r in train], batch_size=64,
                         normalize_embeddings=True, show_progress_bar=True)
print(f"encoded {len(train)} sentences in {time.time() - start:.0f} s; vectors {vectors.shape}")

model = LogisticRegression(max_iter=3000, class_weight="balanced", C=10)
model.fit(vectors, [r["intent"] for r in train])

OUT.parent.mkdir(parents=True, exist_ok=True)
joblib.dump({"kind": "embedding", "encoder": ENCODER, "prefix": PREFIX,
             "classifier": model, "trained": str(date.today())}, OUT)
print("saved", OUT)