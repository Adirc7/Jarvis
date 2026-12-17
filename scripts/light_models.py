"""Make torch-free copies of the two small models Jarvis runs on every turn, checked against torch.

    uv run python scripts/light_models.py              # both: models/e5-small and models/emotion-baseline
    uv run python scripts/light_models.py e5           # only e5 (your intent model and the stand-in)
    uv run python scripts/light_models.py emotion      # only the emotion baseline
    uv run python scripts/light_models.py --force      # make them again
    uv run python scripts/light_models.py --measure    # how much memory each way takes (no files written)

Why: through torch, e5 took 1.44 GB of the laptop's commit memory and the emotion model 0.39 GB
(11 Dec), when the whole of Jarvis needed 7.3 GB. With these folders, Jarvis runs both in plain
numpy (src/jarvis/numpy_models.py), with the weights memory-mapped from the file, and never imports
torch, transformers or sentence-transformers.

For each model it:
1. loads it through torch from the Hugging Face cache, offline (nothing is downloaded);
2. writes its weights as float32 safetensors to models/<name>.partial (wav2vec2's positional
   convolution with its weight norm already applied), plus its config, and SOURCE.txt;
3. runs the numpy version and torch on the same inputs:
   - e5: every sentence in eval/sentences_*.txt and data/intent/test_real.jsonl, and your intent model
     on both sets of vectors;
   - emotion: clips from eval/recordings (read here, never kept or sent anywhere);
4. renames the folder only if every check passes (CHECK.json says how close they were); otherwise it
   removes it, and Jarvis keeps torch for that model.

It runs at below-normal priority on half the CPU threads, so other apps stay responsive, and it won't
start with less than 4 GB of memory free. Close Jarvis first. Peak memory is about 2 GB, for a minute.
"""

from __future__ import annotations

import argparse
import gc
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

E5_ID = "intfloat/multilingual-e5-small"
EMOTION_ID = "superb/wav2vec2-base-superb-er"
MIN_FREE_GB = 4.0
SPEED_LIMIT = 1.25            # numpy may take at most this many times torch's time
E5_MIN_COSINE = 0.99999
PROB_TOLERANCE = 1e-4
LAYER_TOLERANCE = 1e-3
SOURCES = {
    E5_ID: ("intfloat/multilingual-e5-small (MIT licence, https://huggingface.co/intfloat/multilingual-e5-small)",
            "Used by Jarvis for your intent model (level 2) and the stand-in."),
    EMOTION_ID: ("superb/wav2vec2-base-superb-er (Apache-2.0, https://huggingface.co/superb/wav2vec2-base-superb-er)",
                 "Jarvis's emotion baseline. Changed: the positional convolution's weight norm is applied "
                 "and stored as a plain weight."),
}


class LightError(Exception):
    """Something the person running the script should read and act on."""


def _sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


def be_gentle(threads: int, torch_too: bool = True) -> None:
    """Below-normal priority and a few threads: the conversion shouldn't make other apps lag."""
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x00004000)   # BELOW_NORMAL
    if torch_too:
        import torch
        torch.set_num_threads(threads)
    from jarvis import numpy_models
    numpy_models.set_threads(threads)


# ---- torch weights -> numpy ----

def bert_weights(bert) -> tuple[dict[str, np.ndarray], str]:
    """A transformers BertModel's float weights (no pooler: sentence-transformers doesn't use it), and its config."""
    weights = {k: v.detach().float().cpu().numpy() for k, v in bert.state_dict().items()
               if v.is_floating_point() and not k.startswith("pooler.")}
    return weights, bert.config.to_json_string()


def wav2vec2_weights(model) -> tuple[dict[str, np.ndarray], str]:
    """A Wav2Vec2ForSequenceClassification's float weights, with the positional convolution's weight norm
    (g * v / |v| over every dimension but the kernel's) applied and stored as a plain weight."""
    import torch
    conv = model.wav2vec2.encoder.pos_conv_embed.conv
    if hasattr(conv, "parametrizations"):
        g, v = conv.parametrizations.weight.original0, conv.parametrizations.weight.original1
    else:
        g, v = conv.weight_g, conv.weight_v
    with torch.no_grad():
        pos_weight = torch._weight_norm(v, g, 2).float().cpu().numpy()
    weights = {k: t.detach().float().cpu().numpy() for k, t in model.state_dict().items()
               if t.is_floating_point() and "pos_conv_embed.conv.parametrizations" not in k
               and not k.endswith(("pos_conv_embed.conv.weight_g", "pos_conv_embed.conv.weight_v"))}
    weights["wav2vec2.encoder.pos_conv_embed.conv.weight"] = pos_weight
    return weights, model.config.to_json_string()


def write_folder(folder: Path, weights: dict[str, np.ndarray], config_json: str,
                 extra: dict[str, Path | str] | None = None, source: str = "") -> None:
    from safetensors.numpy import save_file
    folder.mkdir(parents=True, exist_ok=True)
    save_file({k: np.ascontiguousarray(v, dtype=np.float32) for k, v in weights.items()},
              str(folder / "model.safetensors"), metadata={"made_by": "scripts/light_models.py"})
    (folder / "config.json").write_text(config_json, encoding="utf-8")
    for name, content in (extra or {}).items():
        if isinstance(content, Path):
            shutil.copyfile(content, folder / name)
        else:
            (folder / name).write_text(content, encoding="utf-8")
    if source:
        (folder / "SOURCE.txt").write_text(source, encoding="utf-8")


def source_text(model_id: str) -> str:
    origin, note = SOURCES[model_id]
    return (f"{origin}\n{note}\nConverted to float32 safetensors for src/jarvis/numpy_models.py by "
            f"scripts/light_models.py on {date.today().isoformat()}; checked against torch (CHECK.json).\n")


# ---- test inputs ----

def test_sentences() -> list[str]:
    """Your sentences: eval/sentences_*.txt and the real phrasings of the intent test set."""
    found: list[str] = []
    for path in sorted((ROOT / "eval").glob("sentences_*.txt")):
        found += [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                  if line.strip() and not line.lstrip().startswith("#")]
    intents = ROOT / "data" / "intent" / "test_real.jsonl"
    if intents.is_file():
        for line in intents.read_text(encoding="utf-8").splitlines():
            if line.strip():
                found.append(str(json.loads(line).get("text", "")).strip())
    return list(dict.fromkeys(s for s in found if s))


def test_clips(n: int) -> list[np.ndarray]:
    """n of your recordings, spread over every set, at 16 kHz."""
    from jarvis.voice.audio_io import load_wav, resample
    paths = sorted((ROOT / "eval" / "recordings").glob("*/*.wav"))
    if not paths:
        return []
    picked = [paths[round(i * (len(paths) - 1) / max(1, n - 1))] for i in range(min(n, len(paths)))]
    clips = []
    for path in dict.fromkeys(picked):
        audio, rate = load_wav(path)
        clips.append(resample(audio, rate, 16000) if rate != 16000 else audio)
    return clips


def _ms(fn) -> float:
    start = time.perf_counter()
    fn()
    return (time.perf_counter() - start) * 1000


# ---- the checks ----

def check_e5(st_model, folder: Path, sentences: list[str], intent_file: Path | None) -> dict:
    from jarvis.numpy_models import BertEncoder
    numpy_model = BertEncoder(folder)
    texts = [f"query: {s}" for s in sentences]
    a = np.asarray(st_model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False))
    b = numpy_model.encode(texts, normalize_embeddings=True, batch_size=32)
    cosines = (a * b).sum(axis=1)
    result = {"sentences": len(texts), "min_cosine": float(cosines.min()),
              "max_abs_diff": float(np.abs(a - b).max())}
    torch_ms, numpy_ms = [], []
    for t in texts[:40]:                                   # one sentence at a time, as Jarvis asks
        torch_ms.append(_ms(lambda t=t: st_model.encode([t], normalize_embeddings=True, show_progress_bar=False)))
        numpy_ms.append(_ms(lambda t=t: numpy_model.encode([t], normalize_embeddings=True)))
    result["torch_ms"], result["numpy_ms"] = statistics.median(torch_ms), statistics.median(numpy_ms)
    result["passed"] = result["min_cosine"] >= E5_MIN_COSINE
    if intent_file is not None and intent_file.is_file():
        import joblib
        saved = joblib.load(intent_file)
        if isinstance(saved, dict) and saved.get("kind") == "embedding":
            prefix = str(saved.get("prefix", "query: "))
            pa = saved["classifier"].predict_proba(st_model.encode([prefix + s for s in sentences],
                                                                   normalize_embeddings=True, show_progress_bar=False))
            pb = saved["classifier"].predict_proba(numpy_model.encode([prefix + s for s in sentences],
                                                                      normalize_embeddings=True))
            result["intent_same_label"] = float((pa.argmax(1) == pb.argmax(1)).mean())
            result["intent_max_prob_diff"] = float(np.abs(pa - pb).max())
            result["passed"] = (result["passed"] and result["intent_same_label"] == 1.0
                                and result["intent_max_prob_diff"] <= PROB_TOLERANCE)
    result["passed"] = bool(result["passed"] and result["numpy_ms"] <= SPEED_LIMIT * result["torch_ms"])
    return result


def check_emotion(extractor, torch_model, folder: Path, clips: list[np.ndarray]) -> dict:
    from jarvis.numpy_models import Wav2Vec2Emotion
    from jarvis.perception.emotion import MAX_SECONDS, EmotionEars
    torch_ears = EmotionEars(loader=lambda m, d: (extractor, torch_model, "cpu"))
    numpy_ears = EmotionEars(loader=lambda m, d: (None, Wav2Vec2Emotion(folder), "numpy"))
    torch_ears.load()
    numpy_ears.load()
    same, layer_diff, prob_diff, torch_ms, numpy_ms = [], 0.0, 0.0, [], []
    for clip in clips:
        audio = np.asarray(clip, np.float32)[: int(MAX_SECONDS * 16000)]
        got: dict = {}
        torch_ms.append(_ms(lambda: got.__setitem__("t", torch_ears._run(audio, 16000))))
        numpy_ms.append(_ms(lambda: got.__setitem__("n", numpy_ears._run(audio, 16000))))
        (lt, pt, yt), (ln, pn, yn) = got["t"], got["n"]
        same.append(lt == ln and int(np.argmax(pt)) == int(np.argmax(pn)))
        prob_diff = max(prob_diff, float(np.abs(pt - pn).max()))
        layer_diff = max(layer_diff, float(np.abs(yt - yn).max()))
    result = {"clips": len(clips), "same_label": float(np.mean(same)) if same else 0.0,
              "max_prob_diff": prob_diff, "max_layer_diff": layer_diff,
              "torch_ms": statistics.median(torch_ms) if torch_ms else 0.0,
              "numpy_ms": statistics.median(numpy_ms) if numpy_ms else 0.0}
    result["passed"] = bool(clips and result["same_label"] == 1.0 and prob_diff <= PROB_TOLERANCE
                            and layer_diff <= LAYER_TOLERANCE
                            and result["numpy_ms"] <= SPEED_LIMIT * result["torch_ms"])
    return result


# ---- making the folders ----

def _finish(partial: Path, final: Path, result: dict, log) -> bool:
    (partial / "CHECK.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if not result["passed"]:
        shutil.rmtree(partial, ignore_errors=True)
        log(f"  Not close enough or not fast enough, so no {final.name}: Jarvis keeps torch for this model.")
        return False
    if final.exists():
        shutil.rmtree(final)
    os.replace(partial, final)
    log(f"  Passed: {final.relative_to(ROOT)} is ready. Restart Jarvis to use it.")
    return True


def make_e5(final: Path, log=print) -> dict:
    from sentence_transformers import SentenceTransformer
    from sentence_transformers.models import Normalize, Pooling
    st_model = SentenceTransformer(E5_ID, device="cpu")
    transformer = st_model[0]
    pooling = next((m for m in st_model if isinstance(m, Pooling)), None)
    if pooling is None or pooling.get_pooling_mode_str() != "mean":
        raise LightError("e5's pooling isn't the mean any more; numpy_models.BertEncoder only does the mean")
    weights, config_json = bert_weights(transformer.auto_model)
    tokenizer_file = Path(transformer.tokenizer.name_or_path) / "tokenizer.json"
    if not tokenizer_file.is_file():
        from huggingface_hub import hf_hub_download
        tokenizer_file = Path(hf_hub_download(E5_ID, "tokenizer.json", local_files_only=True))
    partial = final.with_name(final.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        write_folder(partial, weights, config_json, {
            "tokenizer.json": tokenizer_file,
            "sentence_bert.json": json.dumps({"pooling": "mean",
                                              "normalize": any(isinstance(m, Normalize) for m in st_model),
                                              "max_seq_length": int(st_model.max_seq_length)}, indent=2),
        }, source_text(E5_ID))
        del weights
        log(f"  Checking e5 on {len(test_sentences())} of your sentences ...")
        result = check_e5(st_model, partial, test_sentences(), ROOT / "models" / "intent" / "intent.joblib")
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    _finish(partial, final, result, log)
    return result


def make_emotion(final: Path, clips: int, log=print) -> dict:
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification
    extractor = AutoFeatureExtractor.from_pretrained(EMOTION_ID)
    model = AutoModelForAudioClassification.from_pretrained(EMOTION_ID).eval()
    weights, config_json = wav2vec2_weights(model)
    audio = test_clips(clips)
    if not audio:
        raise LightError("no recordings in eval/recordings to check the emotion model on")
    partial = final.with_name(final.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    try:
        write_folder(partial, weights, config_json, None, source_text(EMOTION_ID))
        del weights
        log(f"  Checking the emotion model on {len(audio)} of your recordings ...")
        result = check_emotion(extractor, model, partial, audio)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    _finish(partial, final, result, log)
    return result


def show(name: str, result: dict, log=print) -> None:
    lines = {"e5": [("sentences", "{:.0f}"), ("min_cosine", "{:.7f}"), ("max_abs_diff", "{:.2e}"),
                    ("intent_same_label", "{:.0%}"), ("intent_max_prob_diff", "{:.2e}")],
             "emotion": [("clips", "{:.0f}"), ("same_label", "{:.0%}"), ("max_prob_diff", "{:.2e}"),
                         ("max_layer_diff", "{:.2e}")]}[name]
    for key, fmt in lines + [("torch_ms", "{:.1f} ms"), ("numpy_ms", "{:.1f} ms")]:
        if key in result:
            log(f"    {key:<22} {fmt.format(result[key])}")


# ---- measuring: the same models loaded each way, in a fresh process ----

def _measure_child(way: str) -> dict:
    sw = _sibling("shrink_whisper")
    steps = {"start": sw.process_memory()[0]}
    rng = np.random.default_rng(0)
    audio = (0.05 * rng.standard_normal(16000 * 4)).astype(np.float32)
    if way == "numpy":
        from jarvis import numpy_models as nm
        e5 = nm.BertEncoder(nm.local_copy(E5_ID))
        e5.encode(["query: what's the weather tomorrow"])
        steps["e5"] = sw.process_memory()[0]
        nm.Wav2Vec2Emotion(nm.local_copy(EMOTION_ID)).run(audio, 16000)
        steps["emotion"] = sw.process_memory()[0]
    else:
        from sentence_transformers import SentenceTransformer
        SentenceTransformer(E5_ID, device="cpu").encode(["query: what's the weather tomorrow"])
        steps["e5"] = sw.process_memory()[0]
        from jarvis.perception.emotion import EmotionEars
        ears = EmotionEars(loader=_torch_loader)
        ears.hear(audio)
        steps["emotion"] = sw.process_memory()[0]
    steps["torch imported"] = "torch" in sys.modules
    steps["peak"] = sw.process_memory()[1]
    return steps


def _torch_loader(model_id: str, device: str):
    from transformers import AutoFeatureExtractor, AutoModelForAudioClassification
    return (AutoFeatureExtractor.from_pretrained(model_id),
            AutoModelForAudioClassification.from_pretrained(model_id).eval(), "cpu")


def measure(log=print) -> None:
    from jarvis.numpy_models import local_copy
    if local_copy(E5_ID) is None or local_copy(EMOTION_ID) is None:
        raise LightError("make both folders first (run this script without --measure)")
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "OPENBLAS_NUM_THREADS": "1"}
    log("Memory each way, in a fresh process (GB of commit memory):")
    for way in ("torch", "numpy"):
        done = subprocess.run([sys.executable, __file__, "--measure-child", way], capture_output=True, text=True,
                              env=env, cwd=ROOT, timeout=600)
        if done.returncode != 0:
            raise LightError(f"measuring the {way} way failed:\n{done.stderr[-2000:]}")
        s = json.loads(done.stdout.strip().splitlines()[-1])
        log(f"  {way:<6} start {s['start']:.2f}, with e5 {s['e5']:.2f} (+{s['e5'] - s['start']:.2f}), "
            f"with emotion {s['emotion']:.2f} (+{s['emotion'] - s['e5']:.2f}), peak {s['peak']:.2f}; "
            f"torch imported: {s['torch imported']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("models", nargs="*", default=[], help="e5, emotion, or both (the default)")
    parser.add_argument("--force", action="store_true", help="make a folder again even if it exists")
    parser.add_argument("--clips", type=int, default=12, help="how many of your recordings the emotion check uses")
    parser.add_argument("--threads", type=int, default=0, help="CPU threads to use (0: half the logical cores)")
    parser.add_argument("--measure", action="store_true", help="measure memory each way; writes nothing")
    parser.add_argument("--measure-child", choices=["torch", "numpy"], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    unknown = [m for m in args.models if m not in ("e5", "emotion")]
    if unknown:
        parser.error(f"unknown model {unknown[0]!r}: use e5, emotion, or neither for both")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    from jarvis.config import load_settings
    load_settings(load_env=False)                       # sets HF_HOME from [general] model_cache
    from jarvis.numpy_models import LOCAL_COPIES
    threads = args.threads or max(1, (os.cpu_count() or 2) // 2)
    try:
        if args.measure_child:
            be_gentle(1, torch_too=False)                # importing torch here would spoil the numpy numbers
            print(json.dumps(_measure_child(args.measure_child)))
            return 0
        free = _sibling("shrink_whisper").free_commit_gb()
        if free is not None and free < MIN_FREE_GB:
            raise LightError(f"only {free:.1f} GB of memory is free; this needs {MIN_FREE_GB:.0f} GB. Close Jarvis "
                             f"and a few apps (WSL: wsl --shutdown), then run it again.")
        if args.measure:
            measure()
            return 0
        be_gentle(threads)
        wanted = args.models or ["e5", "emotion"]
        ok = True
        for name in wanted:
            model_id = E5_ID if name == "e5" else EMOTION_ID
            final = ROOT / LOCAL_COPIES[model_id]
            if final.exists() and not args.force:
                print(f"{final.relative_to(ROOT)} is already there (--force makes it again).")
                continue
            print(f"Making {final.relative_to(ROOT)} from {model_id} ({threads} threads, below-normal priority)")
            result = make_e5(final) if name == "e5" else make_emotion(final, args.clips)
            show(name, result)
            ok = ok and result["passed"]
            gc.collect()
        peak = _sibling("shrink_whisper").process_memory()
        if peak:
            print(f"This took {peak[1]:.1f} GB of memory at most.")
        return 0 if ok else 1
    except LightError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
