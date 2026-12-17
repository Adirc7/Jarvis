"""One copy of each sentence encoder, shared: the intent model (intents/classifier.py) and the stand-in
(standin/lookup.py) both use multilingual-e5-small, which loaded twice at every start (4 Nov: "Loading
weights 199/199" twice), once of them on the graphics card. On the CPU it takes about 20 ms a sentence.

Since 15 Dec it runs without torch (numpy_models.py) once scripts/light_models.py has made
models/e5-small: about 1 GB less memory, the same vectors. Without that folder it's sentence-transformers,
as before."""

from __future__ import annotations

import threading
from typing import Any

_lock = threading.Lock()
_loaded: dict[tuple[str, str], Any] = {}


def sentence_encoder(name: str, device: str = "cpu") -> Any:
    with _lock:
        if (name, device) not in _loaded:
            _loaded[(name, device)] = _load(name, device)
        return _loaded[(name, device)]


def _load(name: str, device: str) -> Any:
    from .numpy_models import LOCAL_COPIES, BertEncoder, local_copy

    folder = local_copy(name)
    if folder is not None:
        try:
            return BertEncoder(folder)
        except (OSError, ValueError, KeyError) as exc:
            print(f"[e5] couldn't use {folder.name} ({type(exc).__name__}: {exc}); using sentence-transformers.")
    elif name in LOCAL_COPIES:
        print(f"[e5] {LOCAL_COPIES[name]} isn't made yet, so e5 runs through torch (about 1 GB more memory). "
              f"Make it once with: uv run python scripts/light_models.py e5")
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(name, device=device)


__all__ = ["sentence_encoder"]
