"""Two small models Jarvis runs on every turn, in plain numpy, so torch never loads while Jarvis runs.

    encoder = BertEncoder(PROJECT_ROOT / "models/e5-small")         # multilingual-e5-small: intents, stand-in
    vectors = encoder.encode(["query: hello"], normalize_embeddings=True)
    model = Wav2Vec2Emotion(PROJECT_ROOT / "models/emotion-baseline") # superb/wav2vec2-base-superb-er
    labels, probs, layers = model.run(audio_16k, 16000)

Why (15 Dec 2026): run through torch, e5 took 1.44 GB of the laptop's commit memory and the emotion
model 0.39 GB (measured 11 Dec), when the whole of Jarvis needed 7.3 GB and the laptop often had less
free. Here the weights are memory-mapped read-only from model.safetensors. Windows doesn't charge
read-only file pages to the commit limit, and torch, transformers and sentence-transformers are never
imported.

The folders are made by scripts/light_models.py, which also checks these models against torch on your
own sentences and recordings before a folder is used. The maths follows transformers' BertModel (with
sentence-transformers' mean pooling) and Wav2Vec2ForSequenceClassification, in eval mode (no dropout).
Both run on the CPU, as they did through torch (the torch here is the CPU build), on at most half the
logical cores ([general] model_threads), where torch took every core.
"""

from __future__ import annotations

import json
import mmap
import os
import threading
from pathlib import Path

import numpy as np

from .config import PROJECT_ROOT

# The models that have a torch-free copy, and where scripts/light_models.py puts it.
LOCAL_COPIES = {
    "intfloat/multilingual-e5-small": "models/e5-small",
    "superb/wav2vec2-base-superb-er": "models/emotion-baseline",
}
CHUNK_BYTES = 32 * 2**20          # the largest temporary a convolution makes (its unfolded windows)

_threads = 0                      # 0: half the logical cores
_applied: int | None = None
_threads_lock = threading.Lock()


def local_copy(model_id: str, root: Path | None = None) -> Path | None:
    """The torch-free copy of a model, if scripts/light_models.py made it (else None)."""
    rel = LOCAL_COPIES.get(model_id)
    if rel is None:
        return None
    folder = (root or PROJECT_ROOT) / rel
    if (folder / "model.safetensors").is_file() and (folder / "config.json").is_file():
        return folder
    return None


def threads() -> int:
    return _threads or max(1, (os.cpu_count() or 2) // 2)


def set_threads(n: int) -> None:
    """[general] model_threads: the most CPU threads these models use (0: half the logical cores)."""
    global _threads
    _threads = max(0, int(n or 0))
    if _applied is not None:
        _limit_threads()


def _limit_threads() -> None:
    """Caps numpy's OpenBLAS once, for the whole process, and only ever lowers it (OPENBLAS_NUM_THREADS=1
    stays 1). A cap set and restored around each call would race between the intent model and the
    emotion model, which run on different threads."""
    global _applied
    with _threads_lock:
        n = threads()
        if _applied == n:
            return
        try:
            from threadpoolctl import ThreadpoolController
            for lib in ThreadpoolController().select(internal_api="openblas").lib_controllers:
                if lib.num_threads > n:
                    lib.set_num_threads(n)
        except Exception:  # noqa: BLE001 - threadpoolctl missing or no OpenBLAS found: numpy's own default
            pass
        _applied = n


def read_safetensors(path: Path | str) -> dict[str, np.ndarray]:
    """Every tensor of a .safetensors file, as read-only arrays on a memory map of the file. Nothing is
    copied: pages are read from the disk when first used, and they don't count against the commit limit."""
    path = Path(path)
    with open(path, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    n = int.from_bytes(mm[:8], "little")
    if not 2 <= n <= len(mm) - 8:
        raise ValueError(f"{path.name}: not a safetensors file")
    header = json.loads(mm[8:8 + n])
    start = 8 + n
    tensors: dict[str, np.ndarray] = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        if info.get("dtype") != "F32":
            raise ValueError(f"{path.name}: {name} is {info.get('dtype')}; only F32 is supported. "
                             f"Make the folder again with scripts/light_models.py.")
        begin, end = info["data_offsets"]
        shape = tuple(int(d) for d in info["shape"])
        count = int(np.prod(shape)) if shape else 1
        if end - begin != 4 * count or start + end > len(mm):
            raise ValueError(f"{path.name}: {name}'s size doesn't match its shape; the file is damaged")
        tensors[name] = np.frombuffer(mm, dtype="<f4", count=count, offset=start + begin).reshape(shape)
    return tensors


# ---- shared pieces, as torch computes them ----

def _layer_norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, eps: float) -> np.ndarray:
    mean = x.mean(axis=-1, keepdims=True)
    centred = x - mean
    var = (centred * centred).mean(axis=-1, keepdims=True)
    return centred / np.sqrt(var + np.float32(eps)) * weight + bias


def _gelu(x: np.ndarray) -> np.ndarray:
    """The exact GELU (transformers' "gelu"), not the tanh approximation."""
    from scipy.special import erf
    return np.float32(0.5) * x * (np.float32(1.0) + erf(x * np.float32(1 / np.sqrt(2.0))))


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    e = np.exp(x - x.max(axis=axis, keepdims=True))
    return e / e.sum(axis=axis, keepdims=True)


def _attention(x: np.ndarray, q: tuple, k: tuple, v: tuple, heads: int,
               additive_mask: np.ndarray | None = None) -> np.ndarray:
    """Multi-head self-attention, before the output projection. x: (batch, time, dim)."""
    b, t, d = x.shape
    hd = d // heads

    def split(wb: tuple) -> np.ndarray:
        return (x @ wb[0].T + wb[1]).reshape(b, t, heads, hd).transpose(0, 2, 1, 3)

    scores = (split(q) @ split(k).transpose(0, 1, 3, 2)) * np.float32(hd ** -0.5)
    if additive_mask is not None:
        scores = scores + additive_mask
    context = _softmax(scores) @ split(v)
    return context.transpose(0, 2, 1, 3).reshape(b, t, d)


def _conv1d(x: np.ndarray, weight: np.ndarray, stride: int = 1, padding: int = 0, groups: int = 1,
            bias: np.ndarray | None = None) -> np.ndarray:
    """torch.nn.Conv1d on one sequence, with time first: x (time, in) -> (time_out, out). The windows are
    unfolded a chunk of time at a time, so no temporary is bigger than CHUNK_BYTES."""
    if padding:
        x = np.pad(x, ((padding, padding), (0, 0)))
    c_out, c_in_g, k = weight.shape
    t_out = (x.shape[0] - k) // stride + 1
    if t_out < 1:
        raise ValueError(f"the audio is too short for this model ({x.shape[0]} steps, the kernel needs {k})")
    windows = np.lib.stride_tricks.sliding_window_view(x, k, axis=0)[::stride]     # (t_out, in, k), a view
    out = np.empty((t_out, c_out), np.float32)
    g_out = c_out // groups
    step = max(1, CHUNK_BYTES // (4 * c_in_g * k))
    for g in range(groups):
        w = weight[g * g_out:(g + 1) * g_out].reshape(g_out, c_in_g * k)             # (out_g, in_g*k), a view
        part = windows[:, g * c_in_g:(g + 1) * c_in_g]
        for a in range(0, t_out, step):
            cols = part[a:a + step].reshape(-1, c_in_g * k)                         # the one copy
            out[a:a + step, g * g_out:(g + 1) * g_out] = cols @ w.T
    if bias is not None:
        out += bias
    return out


class BertEncoder:
    """multilingual-e5-small (a BertModel), mean-pooled and normalised like sentence-transformers. Its
    encode() takes the arguments Jarvis passes to SentenceTransformer.encode()."""

    runs_without_torch = True

    def __init__(self, folder: Path | str):
        folder = Path(folder)
        self.folder = folder
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        if config.get("model_type") != "bert" or config.get("position_embedding_type", "absolute") != "absolute":
            raise ValueError(f"{folder}: expected a BERT model with absolute positions")
        pooling_file = folder / "sentence_bert.json"
        pooling = json.loads(pooling_file.read_text(encoding="utf-8")) if pooling_file.is_file() else {}
        if pooling.get("pooling", "mean") != "mean":
            raise ValueError(f"{folder}: only mean pooling is supported")
        self.normalize = bool(pooling.get("normalize", True))
        self.max_length = int(pooling.get("max_seq_length", config.get("max_position_embeddings", 512)))
        self.heads = int(config["num_attention_heads"])
        self.layers = int(config["num_hidden_layers"])
        self.eps = float(config.get("layer_norm_eps", 1e-12))
        self.dim = int(config["hidden_size"])
        self.w = read_safetensors(folder / "model.safetensors")
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(max_length=self.max_length)
        _limit_threads()

    def encode(self, texts, normalize_embeddings: bool = True, batch_size: int = 32,
               show_progress_bar: bool = False, **_ignored) -> np.ndarray:
        single = isinstance(texts, str)
        texts = [texts] if single else list(texts)
        out = np.zeros((len(texts), self.dim), np.float32)
        if texts:
            ids = [e.ids for e in self.tokenizer.encode_batch(texts)]
            order = sorted(range(len(texts)), key=lambda i: -len(ids[i]))     # similar lengths, less padding
            for s in range(0, len(order), max(1, batch_size)):
                chosen = order[s:s + batch_size]
                out[chosen] = self._embed([ids[i] for i in chosen])
            if self.normalize or normalize_embeddings:
                out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), np.float32(1e-12))
        return out[0] if single else out

    def _embed(self, batch: list[list[int]]) -> np.ndarray:
        w, eps = self.w, self.eps
        t = max(len(ids) for ids in batch)
        ids = np.zeros((len(batch), t), np.int64)
        mask = np.zeros((len(batch), t), np.float32)
        for i, row in enumerate(batch):
            ids[i, :len(row)] = row
            mask[i, :len(row)] = 1
        x = (w["embeddings.word_embeddings.weight"][ids] + w["embeddings.position_embeddings.weight"][:t]
             + w["embeddings.token_type_embeddings.weight"][0])
        x = _layer_norm(x, w["embeddings.LayerNorm.weight"], w["embeddings.LayerNorm.bias"], eps)
        additive = ((1 - mask) * np.finfo(np.float32).min)[:, None, None, :]
        for i in range(self.layers):
            p = f"encoder.layer.{i}."

            def wb(name: str) -> tuple:
                return w[p + name + ".weight"], w[p + name + ".bias"]

            context = _attention(x, wb("attention.self.query"), wb("attention.self.key"),
                                 wb("attention.self.value"), self.heads, additive)
            dense_w, dense_b = wb("attention.output.dense")
            x = _layer_norm(context @ dense_w.T + dense_b + x, *wb("attention.output.LayerNorm"), eps)
            inter_w, inter_b = wb("intermediate.dense")
            out_w, out_b = wb("output.dense")
            x = _layer_norm(_gelu(x @ inter_w.T + inter_b) @ out_w.T + out_b + x, *wb("output.LayerNorm"), eps)
        summed = (x * mask[:, :, None]).sum(axis=1)
        return summed / np.maximum(mask.sum(axis=1, keepdims=True), np.float32(1e-9))


class Wav2Vec2Emotion:
    """superb/wav2vec2-base-superb-er (a Wav2Vec2ForSequenceClassification). run() returns what
    EmotionEars._run returns through torch: the labels, their probabilities, and every hidden state
    averaged over time (layers x hidden)."""

    runs_without_torch = True
    where = "the CPU, without torch"

    def __init__(self, folder: Path | str):
        folder = Path(folder)
        self.folder = folder
        c = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        if c.get("model_type") != "wav2vec2" or c.get("do_stable_layer_norm", False):
            raise ValueError(f"{folder}: expected a wav2vec2 model without the stable layer norm")
        if c.get("feat_extract_norm", "group") not in ("group", "layer"):
            raise ValueError(f"{folder}: unknown feat_extract_norm {c.get('feat_extract_norm')!r}")
        if c.get("hidden_act", "gelu") != "gelu" or c.get("feat_extract_activation", "gelu") != "gelu":
            raise ValueError(f"{folder}: only the exact GELU activation is supported")
        self.config = c
        self.kernels = [int(k) for k in c["conv_kernel"]]
        self.strides = [int(s) for s in c["conv_stride"]]
        self.group_norm = c.get("feat_extract_norm", "group") == "group"
        self.heads = int(c["num_attention_heads"])
        self.layers = int(c["num_hidden_layers"])
        self.eps = float(c.get("layer_norm_eps", 1e-5))
        self.pos_groups = int(c["num_conv_pos_embedding_groups"])
        self.pos_kernel = int(c["num_conv_pos_embeddings"])
        self.weighted_sum = bool(c.get("use_weighted_layer_sum", False))
        id2label = c.get("id2label") or {}
        self.labels = [str(id2label.get(str(i), id2label.get(i, i))) for i in range(len(id2label))]
        self.rate = 16000
        self.w = read_safetensors(folder / "model.safetensors")
        _limit_threads()

    def run(self, audio: np.ndarray, rate: int = 16000) -> tuple[list[str], np.ndarray, np.ndarray]:
        if rate != self.rate:
            raise ValueError(f"the emotion model needs {self.rate} Hz audio, not {rate} Hz")
        states = self._hidden_states(np.asarray(audio, dtype=np.float32).reshape(-1))
        w = self.w
        if self.weighted_sum:
            weights = _softmax(w["layer_weights"].astype(np.float32))
            mixed = sum(weights[i] * s for i, s in enumerate(states))
        else:
            mixed = states[-1]
        projected = mixed @ w["projector.weight"].T + w["projector.bias"]
        logits = projected.mean(axis=0) @ w["classifier.weight"].T + w["classifier.bias"]
        layers = np.stack([s.mean(axis=0) for s in states]).astype(np.float32)
        return list(self.labels), _softmax(logits).astype(np.float32), layers

    def _hidden_states(self, audio: np.ndarray) -> list[np.ndarray]:
        w, p, eps = self.w, "wav2vec2.", self.eps
        x = audio[:, None]                                                    # (time, 1 channel)
        for i, (k, s) in enumerate(zip(self.kernels, self.strides, strict=True)):
            q = f"{p}feature_extractor.conv_layers.{i}."
            x = _conv1d(x, w[q + "conv.weight"], stride=s, bias=w.get(q + "conv.bias"))
            if self.group_norm and i == 0:                     # GroupNorm with one group per channel: over time
                mean = x.mean(axis=0, keepdims=True)
                centred = x - mean
                var = (centred * centred).mean(axis=0, keepdims=True)
                x = centred / np.sqrt(var + np.float32(1e-5)) * w[q + "layer_norm.weight"] + w[q + "layer_norm.bias"]
            elif not self.group_norm:
                x = _layer_norm(x, w[q + "layer_norm.weight"], w[q + "layer_norm.bias"], 1e-5)
            x = _gelu(x)
        x = _layer_norm(x, w[p + "feature_projection.layer_norm.weight"],
                        w[p + "feature_projection.layer_norm.bias"], eps)
        h = x @ w[p + "feature_projection.projection.weight"].T + w[p + "feature_projection.projection.bias"]

        e = p + "encoder."
        pos = _conv1d(h, w[e + "pos_conv_embed.conv.weight"], padding=self.pos_kernel // 2, groups=self.pos_groups,
                      bias=w[e + "pos_conv_embed.conv.bias"])
        if self.pos_kernel % 2 == 0:
            pos = pos[:-1]                                     # Wav2Vec2SamePadLayer
        h = _layer_norm(h + _gelu(pos), w[e + "layer_norm.weight"], w[e + "layer_norm.bias"], eps)
        states = [h]
        for i in range(self.layers):
            q = f"{e}layers.{i}."

            def wb(name: str) -> tuple:
                return w[q + name + ".weight"], w[q + name + ".bias"]

            context = _attention(h[None], wb("attention.q_proj"), wb("attention.k_proj"),
                                 wb("attention.v_proj"), self.heads)[0]
            out_w, out_b = wb("attention.out_proj")
            h = _layer_norm(h + context @ out_w.T + out_b, *wb("layer_norm"), eps)
            inter_w, inter_b = wb("feed_forward.intermediate_dense")
            ff_w, ff_b = wb("feed_forward.output_dense")
            h = _layer_norm(h + _gelu(h @ inter_w.T + inter_b) @ ff_w.T + ff_b, *wb("final_layer_norm"), eps)
            states.append(h)
        return states


__all__ = ["LOCAL_COPIES", "BertEncoder", "Wav2Vec2Emotion", "local_copy", "read_safetensors", "set_threads",
           "threads"]
