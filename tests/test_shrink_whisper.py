"""scripts/shrink_whisper.py: the int8 copy of a Whisper model, on tiny made-up model files."""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

from jarvis.config import PROJECT_ROOT

_MISSING = object()


def _script():
    spec = importlib.util.spec_from_file_location("shrink_whisper", PROJECT_ROOT / "scripts" / "shrink_whisper.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["shrink_whisper"] = module        # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


shrink_whisper = _script()


@pytest.fixture(scope="module")
def specs():
    """CTranslate2's spec modules, imported without torch (they only try it; it's slow and large)."""
    saved = sys.modules.get("torch", _MISSING)
    if saved is _MISSING:
        sys.modules["torch"] = None
    try:
        from ctranslate2.specs import common_spec, model_spec
    finally:
        if saved is _MISSING:
            sys.modules.pop("torch", None)
    return common_spec, model_spec


# CTranslate2's DataType order, written out here so the test doesn't lean on the script's copy.
TYPE_ID = {"float32": 0, "int8": 1, "int16": 2, "int32": 3, "float16": 4}


def write_model(folder: Path, variables: dict[str, np.ndarray], aliases=(), *, spec="WhisperSpec",
                revision=3, version=6) -> Path:
    """A model.bin laid out the way CTranslate2's ModelSpec._serialize writes it."""
    folder.mkdir(parents=True, exist_ok=True)

    def string(text):
        data = text.encode()
        return struct.pack("<H", len(data) + 1) + data + b"\0"

    blob = struct.pack("<I", version) + string(spec) + struct.pack("<I", revision)
    blob += struct.pack("<I", len(variables))
    for name in sorted(variables):
        value = variables[name]
        blob += string(name) + struct.pack("<B", value.ndim)
        blob += b"".join(struct.pack("<I", d) for d in value.shape)
        blob += struct.pack("<B", TYPE_ID[value.dtype.name]) + struct.pack("<I", value.nbytes) + value.tobytes()
    blob += struct.pack("<I", len(aliases))
    for alias, target in aliases:
        blob += string(alias) + string(target)
    (folder / "model.bin").write_bytes(blob)
    for name in ("config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json", "README.md"):
        (folder / name).write_text(f"{name} of the original", encoding="utf-8")
    return folder


def tiny_whisper() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(7)

    def floats(*shape):
        return rng.normal(0, 0.05, shape).astype(np.float16)

    ffn = floats(6, 4)
    ffn[2] = 0                                                  # an all-zero row
    return {
        "encoder/num_heads": np.array(2, dtype=np.int16),
        "encoder/conv1/weight": floats(4, 3, 3),
        "encoder/conv1/bias": floats(4),
        "encoder/layer_0/self_attention/linear_0/weight": floats(12, 4),
        "encoder/layer_0/self_attention/linear_0/bias": floats(12),
        "encoder/layer_norm/gamma": floats(4),
        "decoder/num_heads": np.array(2, dtype=np.int16),
        "decoder/activation": np.array(3, dtype=np.int8),
        "decoder/embeddings/weight": floats(8, 4),
        "decoder/layer_0/ffn/linear_0/weight": ffn,
        "decoder/layer_0/ffn/linear_0/bias": floats(6),
        "decoder/layer_0/ffn/layer_norm/gamma": floats(4),
    }


ALIAS = [("decoder/projection/weight", "decoder/embeddings/weight")]
WEIGHTS = ["decoder/embeddings/weight", "decoder/layer_0/ffn/linear_0/weight", "encoder/conv1/weight",
           "encoder/layer_0/self_attention/linear_0/weight"]


def read_back(path: Path) -> tuple[dict[str, np.ndarray], list[tuple[str, str]], list[str]]:
    with open(path, "rb") as f:
        index = shrink_whisper.read_index(f)
        values = {}
        for e in index.variables:
            if e.shape:
                values[e.name] = shrink_whisper._load(f, e)
            else:
                values[e.name] = np.frombuffer(e.raw, dtype=np.dtype(e.dtype))[0]
    return values, index.aliases, [e.name for e in index.variables]


def ctranslate2_int8(specs, layer: str, weight: np.ndarray):
    """What CTranslate2's own converter stores for this weight with --quantization int8_float16."""
    common_spec, model_spec = specs
    spec = {"linear": common_spec.LinearSpec, "conv": common_spec.Conv1DSpec,
            "embeddings": common_spec.EmbeddingsSpec}[layer]()
    spec.weight = model_spec.NumpyVariable(weight.copy())
    spec._quantize("int8_float16")
    return spec.weight.numpy(), spec.weight_scale.numpy()


@pytest.mark.parametrize("layer,shape", [("linear", (6, 4)), ("conv", (4, 3, 3)), ("embeddings", (8, 4))])
def test_int8_is_exactly_what_ctranslate2_makes(specs, layer, shape):
    weight = np.random.default_rng(1).normal(0, 0.1, shape).astype(np.float16)
    weight[1] = 0
    ours, our_scale = shrink_whisper.quantize_int8(weight)
    theirs, their_scale = ctranslate2_int8(specs, layer, weight)
    assert ours.dtype == np.int8 and our_scale.dtype == np.float32
    assert ours.shape == shape
    assert ours.tobytes() == theirs.tobytes()
    assert our_scale.tobytes() == their_scale.tobytes()


def test_the_copy_has_int8_weights_and_everything_else_unchanged(specs, tmp_path):
    original = tiny_whisper()
    src = write_model(tmp_path / "whisper", original, ALIAS)
    before = (src / "model.bin").read_bytes()

    out = shrink_whisper.shrink(src, tmp_path / "whisper-int8", log=lambda *_: None)

    assert (src / "model.bin").read_bytes() == before            # the original is only read
    values, aliases, names = read_back(out)
    assert names == sorted(names)
    assert set(names) == set(original) | {f"{w}_scale" for w in WEIGHTS}
    for name in WEIGHTS:
        assert values[name].dtype == np.int8
        assert values[f"{name}_scale"].dtype == np.float32
        expected, scale = shrink_whisper.quantize_int8(original[name])
        assert values[name].tobytes() == expected.tobytes()
        assert values[f"{name}_scale"].tobytes() == scale.tobytes()
        # dequantized, each weight is within half a step of the original
        rows = values[name].reshape(values[name].shape[0], -1).astype(np.float32)
        back = rows / values[f"{name}_scale"][:, None]
        step = 1 / values[f"{name}_scale"][:, None]
        assert np.all(np.abs(back - original[name].reshape(rows.shape).astype(np.float32)) <= step / 2 + 1e-6)
    for name in ("encoder/conv1/bias", "encoder/layer_norm/gamma", "decoder/layer_0/ffn/linear_0/bias",
                 "decoder/layer_0/ffn/layer_norm/gamma"):
        assert values[name].dtype == np.float16
        assert values[name].tobytes() == original[name].tobytes()
    assert values["encoder/num_heads"] == 2 and values["decoder/activation"] == 3
    assert aliases == ALIAS
    assert (tmp_path / "whisper-int8" / "preprocessor_config.json").read_text(encoding="utf-8") == \
        "preprocessor_config.json of the original"
    assert "int8" in (tmp_path / "whisper-int8" / "SOURCE.txt").read_text(encoding="utf-8")
    assert not (tmp_path / "whisper-int8" / "model.bin.partial").exists()


def test_the_size_estimate_matches_the_file(specs, tmp_path):
    src = write_model(tmp_path / "whisper", tiny_whisper(), ALIAS)
    with open(src / "model.bin", "rb") as f:
        index = shrink_whisper.read_index(f)
    need = shrink_whisper.copy_size(index, shrink_whisper.quantizable(index))
    out = shrink_whisper.shrink(src, tmp_path / "copy", log=lambda *_: None)
    headers = out.stat().st_size - need
    assert 0 < headers < 4096


def test_an_already_shrunk_model_is_left_alone(specs, tmp_path):
    variables = tiny_whisper()
    variables["decoder/embeddings/weight_scale"] = np.ones(8, dtype=np.float32)
    src = write_model(tmp_path / "whisper", variables)
    with pytest.raises(shrink_whisper.ShrinkError, match="already"):
        shrink_whisper.shrink(src, tmp_path / "copy", log=lambda *_: None)
    assert not (tmp_path / "copy").exists()


def test_an_unknown_weight_stops_it_instead_of_guessing(specs, tmp_path):
    variables = tiny_whisper()
    variables["decoder/layer_0/ffn/mystery/weight"] = np.ones((2, 2), dtype=np.float16)
    src = write_model(tmp_path / "whisper", variables)
    with pytest.raises(shrink_whisper.ShrinkError, match="mystery"):
        shrink_whisper.shrink(src, tmp_path / "copy", log=lambda *_: None)
    assert not (tmp_path / "copy" / "model.bin").exists()


def test_other_models_and_formats_are_refused(specs, tmp_path):
    with pytest.raises(shrink_whisper.ShrinkError, match="Whisper"):
        shrink_whisper.shrink(write_model(tmp_path / "a", tiny_whisper(), spec="TransformerSpec"),
                              tmp_path / "a-int8", log=lambda *_: None)
    with pytest.raises(shrink_whisper.ShrinkError, match="format 5"):
        shrink_whisper.shrink(write_model(tmp_path / "b", tiny_whisper(), version=5),
                              tmp_path / "b-int8", log=lambda *_: None)
    with pytest.raises(shrink_whisper.ShrinkError, match="no model.bin"):
        shrink_whisper.shrink(tmp_path / "nothing", tmp_path / "nothing-int8", log=lambda *_: None)


def test_a_damaged_file_is_refused(specs, tmp_path):
    src = write_model(tmp_path / "whisper", tiny_whisper(), ALIAS)
    data = (src / "model.bin").read_bytes()
    (src / "model.bin").write_bytes(data[: len(data) // 2])
    with pytest.raises(shrink_whisper.ShrinkError, match="damaged"):
        shrink_whisper.shrink(src, tmp_path / "copy", log=lambda *_: None)


def test_an_existing_copy_needs_force(specs, tmp_path):
    src = write_model(tmp_path / "whisper", tiny_whisper(), ALIAS)
    dst = tmp_path / "copy"
    shrink_whisper.shrink(src, dst, log=lambda *_: None)
    with pytest.raises(shrink_whisper.ShrinkError, match="--force"):
        shrink_whisper.shrink(src, dst, log=lambda *_: None)
    shrink_whisper.shrink(src, dst, force=True, log=lambda *_: None)
    assert (dst / "model.bin").is_file()
    with pytest.raises(shrink_whisper.ShrinkError, match="own folder"):
        shrink_whisper.shrink(src, src, force=True, log=lambda *_: None)


def test_a_failure_halfway_leaves_no_model(specs, tmp_path, monkeypatch):
    src = write_model(tmp_path / "whisper", tiny_whisper(), ALIAS)
    calls = []

    def breaks(weight):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("disk full")
        return quantize(weight)

    quantize = shrink_whisper.quantize_int8
    monkeypatch.setattr(shrink_whisper, "quantize_int8", breaks)
    with pytest.raises(OSError):
        shrink_whisper.shrink(src, tmp_path / "copy", log=lambda *_: None)
    assert not (tmp_path / "copy" / "model.bin").exists()
    assert not (tmp_path / "copy" / "model.bin.partial").exists()


def test_the_real_whisper_spec_quantizes_linear_conv_and_embeddings_only(specs, tmp_path):
    src = write_model(tmp_path / "whisper", tiny_whisper(), ALIAS)
    with open(src / "model.bin", "rb") as f:
        index = shrink_whisper.read_index(f)
    assert shrink_whisper.quantizable(index) == set(WEIGHTS)
