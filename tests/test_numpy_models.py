"""e5 and the emotion model without torch (numpy_models.py, scripts/light_models.py): the numpy maths must
give what transformers gives, so your intent model and /mood features stay valid."""

import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from jarvis import encoders, numpy_models
from jarvis.numpy_models import BertEncoder, Wav2Vec2Emotion, read_safetensors

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    spec = importlib.util.spec_from_file_location("light_models", ROOT / "scripts" / "light_models.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---- no torch needed ----

def test_safetensors_are_read_without_copying(tmp_path):
    save_file = pytest.importorskip("safetensors.numpy").save_file
    a = np.arange(12, dtype=np.float32).reshape(3, 4)
    save_file({"a": a, "b": np.ones(5, np.float32)}, str(tmp_path / "m.safetensors"))
    got = read_safetensors(tmp_path / "m.safetensors")
    assert np.array_equal(got["a"], a) and got["b"].shape == (5,)
    assert not got["a"].flags.writeable and not got["a"].flags.owndata     # a view on the file, read-only


def test_other_number_types_are_refused(tmp_path):
    save_file = pytest.importorskip("safetensors.numpy").save_file
    save_file({"x": np.zeros(3, np.float16)}, str(tmp_path / "m.safetensors"))
    with pytest.raises(ValueError, match="only F32"):
        read_safetensors(tmp_path / "m.safetensors")


def test_a_damaged_file_is_refused(tmp_path):
    (tmp_path / "m.safetensors").write_bytes(b"\xff" * 8 + b"{}")
    with pytest.raises(ValueError, match="not a safetensors file"):
        read_safetensors(tmp_path / "m.safetensors")


def test_local_copies_count_only_when_made(tmp_path):
    assert numpy_models.local_copy("intfloat/multilingual-e5-small", tmp_path) is None
    folder = tmp_path / "models" / "e5-small"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text("{}")
    assert numpy_models.local_copy("intfloat/multilingual-e5-small", tmp_path) is None      # no weights yet
    (folder / "model.safetensors").write_bytes(b"")
    assert numpy_models.local_copy("intfloat/multilingual-e5-small", tmp_path) == folder
    assert numpy_models.local_copy("someone/else", tmp_path) is None


def test_threads_default_to_half_the_cores(monkeypatch):
    monkeypatch.setattr(numpy_models, "_threads", 0)
    monkeypatch.setattr(numpy_models.os, "cpu_count", lambda: 12)
    assert numpy_models.threads() == 6
    monkeypatch.setattr(numpy_models, "_applied", None)
    numpy_models.set_threads(3)
    assert numpy_models.threads() == 3


def test_without_the_folder_e5_runs_through_sentence_transformers(monkeypatch, capsys):
    made = []
    fake = types.SimpleNamespace(SentenceTransformer=lambda name, device: made.append((name, device)) or "st")
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    monkeypatch.setattr(numpy_models, "local_copy", lambda model_id, root=None: None)
    monkeypatch.setattr(encoders, "_loaded", {})
    assert encoders.sentence_encoder("intfloat/multilingual-e5-small") == "st"
    assert made == [("intfloat/multilingual-e5-small", "cpu")]
    assert "light_models.py e5" in capsys.readouterr().out


# ---- against transformers, on tiny random models ----

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")


@pytest.fixture(scope="module")
def lm():
    return load_script()


def test_the_convolution_matches_torch(monkeypatch):
    monkeypatch.setattr(numpy_models, "CHUNK_BYTES", 4096)               # several chunks
    rng = np.random.default_rng(1)
    for c_in, c_out, k, stride, pad, groups in [(1, 8, 10, 5, 0, 1), (6, 6, 3, 2, 0, 1), (8, 8, 16, 1, 8, 4)]:
        x = rng.standard_normal((300, c_in)).astype(np.float32)
        w = rng.standard_normal((c_out, c_in // groups, k)).astype(np.float32)
        b = rng.standard_normal(c_out).astype(np.float32)
        want = torch.nn.functional.conv1d(torch.from_numpy(x.T[None].copy()), torch.from_numpy(w), torch.from_numpy(b),
                                          stride=stride, padding=pad, groups=groups)[0].numpy().T
        got = numpy_models._conv1d(x, w, stride=stride, padding=pad, groups=groups, bias=b)
        np.testing.assert_allclose(got, want, atol=1e-4)


def tiny_bert_folder(lm, folder: Path):
    from tokenizers import Tokenizer, models, pre_tokenizers, processors
    vocab = {"[PAD]": 0, "[UNK]": 1, "[CLS]": 2, "[SEP]": 3, **{f"w{i}": i + 4 for i in range(60)}}
    tok = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tok.post_processor = processors.TemplateProcessing(single="[CLS] $A [SEP]", special_tokens=[("[CLS]", 2), ("[SEP]", 3)])
    torch.manual_seed(0)
    config = transformers.BertConfig(vocab_size=64, hidden_size=32, num_hidden_layers=2, num_attention_heads=4,
                                     intermediate_size=48, max_position_embeddings=40)
    bert = transformers.BertModel(config, add_pooling_layer=False).eval()
    weights, config_json = lm.bert_weights(bert)
    folder.mkdir()
    tok.save(str(folder / "tokenizer.json"))
    lm.write_folder(folder, weights, config_json,
                    {"sentence_bert.json": json.dumps({"pooling": "mean", "normalize": True, "max_seq_length": 40})})
    return bert, tok


def test_bert_matches_transformers_with_mean_pooling(lm, tmp_path):
    bert, tok = tiny_bert_folder(lm, tmp_path / "bert")
    texts = ["w1 w2 w3", "w5", "w7 w8 w9 w10 w11 w12 w13", "w2 zz w4"]           # mixed lengths: padding, unknown word
    got = BertEncoder(tmp_path / "bert").encode(texts, normalize_embeddings=True, batch_size=3)
    for text, vector in zip(texts, got, strict=True):
        ids = torch.tensor([tok.encode(text).ids])
        with torch.no_grad():
            hidden = bert(input_ids=ids, attention_mask=torch.ones_like(ids)).last_hidden_state[0].mean(0)
        want = (hidden / hidden.norm()).numpy()
        np.testing.assert_allclose(vector, want, atol=1e-5)
    single = BertEncoder(tmp_path / "bert").encode("w1 w2 w3")
    np.testing.assert_allclose(single, got[0], atol=1e-6)


def tiny_wav2vec2(**changes):
    torch.manual_seed(0)
    settings = dict(hidden_size=32, num_hidden_layers=2, num_attention_heads=2, intermediate_size=48,
                    conv_dim=(16, 16), conv_stride=(5, 4), conv_kernel=(10, 8), num_conv_pos_embeddings=16,
                    num_conv_pos_embedding_groups=2, classifier_proj_size=16, num_labels=4,
                    id2label={0: "neu", 1: "hap", 2: "ang", 3: "sad"}, label2id={"neu": 0, "hap": 1, "ang": 2, "sad": 3})
    settings.update(changes)
    model = transformers.Wav2Vec2ForSequenceClassification(transformers.Wav2Vec2Config(**settings)).eval()
    with torch.no_grad():                                 # random but not uniform, so the weighted sum matters
        if getattr(model, "layer_weights", None) is not None:
            model.layer_weights.copy_(torch.linspace(-1, 1, model.layer_weights.numel()))
    return model


@pytest.mark.parametrize("changes", [{}, {"use_weighted_layer_sum": True}, {"feat_extract_norm": "layer"}])
def test_wav2vec2_matches_transformers(lm, tmp_path, changes):
    model = tiny_wav2vec2(**changes)
    weights, config_json = lm.wav2vec2_weights(model)
    lm.write_folder(tmp_path / "w2v", weights, config_json)
    audio = (0.1 * np.random.default_rng(2).standard_normal(16000)).astype(np.float32)
    with torch.no_grad():
        out = model(torch.from_numpy(audio)[None], attention_mask=torch.ones(1, 16000, dtype=torch.long),
                    output_hidden_states=True)
    want_probs = torch.softmax(out.logits, -1)[0].numpy()
    want_layers = torch.stack([h.mean(1)[0] for h in out.hidden_states]).numpy()
    labels, probs, layers = Wav2Vec2Emotion(tmp_path / "w2v").run(audio, 16000)
    assert labels == ["neu", "hap", "ang", "sad"]
    assert layers.shape == want_layers.shape
    np.testing.assert_allclose(layers, want_layers, atol=1e-4)
    np.testing.assert_allclose(probs, want_probs, atol=1e-5)


def test_the_emotion_model_loads_without_torch_when_the_folder_is_there(lm, tmp_path, monkeypatch):
    from jarvis.perception import emotion
    weights, config_json = lm.wav2vec2_weights(tiny_wav2vec2())
    lm.write_folder(tmp_path / "w2v", weights, config_json)
    monkeypatch.setattr(numpy_models, "local_copy", lambda model_id, root=None: tmp_path / "w2v")
    ears = emotion.EmotionEars(loader=emotion._load_pretrained)
    heard = ears.hear(np.zeros(16000, np.float32))
    assert ears.where == "the CPU, without torch"
    assert heard.label in ("calm", "happy", "upset", "sad") and len(heard.features) == 32
    assert heard.layers.shape == (3, 32)


def test_e5_uses_the_numpy_copy_when_it_is_there(lm, tmp_path, monkeypatch):
    tiny_bert_folder(lm, tmp_path / "bert")
    monkeypatch.setattr(numpy_models, "local_copy", lambda model_id, root=None: tmp_path / "bert")
    monkeypatch.setattr(encoders, "_loaded", {})
    assert isinstance(encoders.sentence_encoder("intfloat/multilingual-e5-small"), BertEncoder)


def test_neither_model_imports_torch(lm, tmp_path):
    tiny_bert_folder(lm, tmp_path / "bert")
    weights, config_json = lm.wav2vec2_weights(tiny_wav2vec2(use_weighted_layer_sum=True))
    lm.write_folder(tmp_path / "w2v", weights, config_json)
    code = ("import sys, numpy as np; from jarvis.numpy_models import BertEncoder, Wav2Vec2Emotion; "
            f"BertEncoder(r'{tmp_path / 'bert'}').encode(['w1 w2']); "
            f"Wav2Vec2Emotion(r'{tmp_path / 'w2v'}').run(np.zeros(8000, np.float32)); "
            "print([m for m in ('torch', 'transformers', 'sentence_transformers') if m in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# ---- the real models, once scripts/light_models.py has made them ----

def _enough_memory(gb: float) -> bool:
    spec = importlib.util.spec_from_file_location("shrink_whisper", ROOT / "scripts" / "shrink_whisper.py")
    sw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sw)
    free = sw.free_commit_gb()
    return free is None or free >= gb


@pytest.mark.skipif(numpy_models.local_copy("intfloat/multilingual-e5-small") is None,
                    reason="models/e5-small isn't made (scripts/light_models.py)")
def test_real_e5_gives_the_same_vectors_as_sentence_transformers():
    if not _enough_memory(3.0):
        pytest.skip("not enough free memory to load e5 through torch as well")
    st = pytest.importorskip("sentence_transformers")
    texts = ["query: what's the weather tomorrow", "query: Chrome eka open karanna",
             "query: මට මේක තේරෙන්නේ නැහැ", "query: set a timer for twenty minutes", "query: hi"]
    want = st.SentenceTransformer("intfloat/multilingual-e5-small", device="cpu").encode(texts, normalize_embeddings=True)
    got = BertEncoder(numpy_models.local_copy("intfloat/multilingual-e5-small")).encode(texts)
    assert (got * want).sum(axis=1).min() >= 0.99999
