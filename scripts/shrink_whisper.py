"""Make a lighter copy of a Whisper model: its int8 weights saved on disk.

Friday's Sinhala model (models/whisper-si-large-v3) is stored as float16, 2.9 GB.
Jarvis runs it as int8_float16, so on every load CTranslate2 reads all 2.9 GB
into ordinary memory and converts the weights there before moving them to the
graphics card. On 8 Dec that conversion ran out of memory (mkl_malloc). This
script saves the int8 version once, so a load reads about 1.5 GB and converts
nothing. The graphics card runs the same kind of int8 numbers as before, so
accuracy and speed should stay the same: check with scripts/eval_stt.py.

    uv run python scripts/shrink_whisper.py models/whisper-si-large-v3             # makes models/whisper-si-large-v3-int8
    uv run python scripts/shrink_whisper.py models/whisper-si-large-v3 --compare   # also measures the original's load
    uv run python scripts/shrink_whisper.py models/whisper-si-large-v3 --check-only --compare   # measure only

Nothing is downloaded and the original is only read. Which weights become int8,
and how, is CTranslate2's own rule and formula (ctranslate2/specs/model_spec.py),
applied one weight at a time, so making the copy needs about 1 GB of memory
and a few seconds. Close Jarvis first anyway.

Measured on 11 Dec (Friday's model, the same Piper sentences): loading the
copy peaks at 2.5 GB instead of 3.7 GB and takes 3.2 s instead of 5.9 s; 17 of
18 sentences came out word for word the same, CER 8.9% against 9.1%. Both hold
2.5 GB while loaded: on Windows the graphics card's memory counts too.

After it, in config/languages.toml under [si]:
    stt_model = "models/whisper-si-large-v3-int8"
"""

from __future__ import annotations

import argparse
import ctypes
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import BinaryIO

import numpy as np

ROOT = Path(__file__).resolve().parents[1]

BINARY_VERSION = 6                     # what CTranslate2 4.x writes (model_spec.CURRENT_BINARY_VERSION)
# Order of CTranslate2's DataType enum (include/ctranslate2/types.h), as model_spec._dtype_to_type_id has it.
DTYPES = ("float32", "int8", "int16", "int32", "float16", "bfloat16")
COPY_FILES = ("config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json", "README.md")
SPARE_DISK = 256 * 1024**2             # room to spare on top of the copy's own size
MIN_FREE_COMMIT_FOR_ORIGINAL = 5.0     # GB: loading the float16 original is what failed on 8 Dec


class ShrinkError(Exception):
    """A plain reason the copy can't be made; nothing has been written when it's raised early."""


@dataclass(frozen=True)
class Entry:
    name: str
    shape: tuple[int, ...]
    dtype: str
    offset: int                        # where the data starts in model.bin
    nbytes: int
    raw: bytes = b""                   # kept only for scalars (num_heads and the like)


@dataclass
class Index:
    version: int
    spec: str
    revision: int
    variables: list[Entry] = field(default_factory=list)
    aliases: list[tuple[str, str]] = field(default_factory=list)


# ---------- reading and writing CTranslate2's model.bin ----------

def _read(f: BinaryIO, fmt: str):
    size = struct.calcsize(fmt)
    data = f.read(size)
    if len(data) != size:
        raise ShrinkError("model.bin ends too early; the file looks damaged.")
    return struct.unpack(fmt, data)[0]


def _read_string(f: BinaryIO) -> str:
    n = _read(f, "<H")
    data = f.read(n)
    if len(data) != n:
        raise ShrinkError("model.bin ends too early; the file looks damaged.")
    return data.rstrip(b"\0").decode("utf-8")


def read_index(f: BinaryIO) -> Index:
    """The layout of model.bin: names, shapes, types and where each weight is. Weights aren't read."""
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(0)
    index = Index(_read(f, "<I"), "", 0)
    if index.version != BINARY_VERSION:
        raise ShrinkError(f"model.bin is CTranslate2 format {index.version}; this script knows format "
                          f"{BINARY_VERSION} only.")
    index.spec = _read_string(f)
    index.revision = _read(f, "<I")
    for _ in range(_read(f, "<I")):
        name = _read_string(f)
        shape = tuple(_read(f, "<I") for _ in range(_read(f, "<B")))
        type_id = _read(f, "<B")
        if type_id >= len(DTYPES):
            raise ShrinkError(f"{name} has an unknown number type ({type_id}).")
        nbytes = _read(f, "<I")
        offset = f.tell()
        if offset + nbytes > size:
            raise ShrinkError("model.bin ends too early; the file looks damaged.")
        raw = f.read(nbytes) if not shape else b""
        f.seek(offset + nbytes)
        index.variables.append(Entry(name, shape, DTYPES[type_id], offset, nbytes, raw))
    index.aliases = [(_read_string(f), _read_string(f)) for _ in range(_read(f, "<I"))]
    if f.tell() != size:
        raise ShrinkError("model.bin has extra bytes at the end; the file looks damaged.")
    return index


def _write_string(out: BinaryIO, text: str) -> None:
    data = text.encode("utf-8")
    out.write(struct.pack("<H", len(data) + 1))
    out.write(data)
    out.write(b"\0")


def _write_header(out: BinaryIO, name: str, shape: tuple[int, ...], dtype: str, nbytes: int) -> None:
    _write_string(out, name)
    out.write(struct.pack("<B", len(shape)))
    for dim in shape:
        out.write(struct.pack("<I", dim))
    out.write(struct.pack("<B", DTYPES.index(dtype)))
    out.write(struct.pack("<I", nbytes))


def _write_array(out: BinaryIO, name: str, array: np.ndarray) -> None:
    _write_header(out, name, tuple(array.shape), array.dtype.name, array.nbytes)
    out.write(np.ascontiguousarray(array).tobytes())


def _load(f: BinaryIO, entry: Entry) -> np.ndarray:
    f.seek(entry.offset)
    data = f.read(entry.nbytes)
    return np.frombuffer(data, dtype=np.dtype(entry.dtype)).reshape(entry.shape)


# ---------- CTranslate2's int8 rule ----------

def quantize_int8(weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """int8 weights and one float32 scale per row: the int8 branch of CTranslate2's LayerSpec._quantize."""
    value = weight.astype(np.float32)
    old_shape = None
    if value.ndim == 3:                                 # conv1d: scale per output channel
        old_shape = value.shape
        value = value.reshape(value.shape[0], -1)
    amax = np.amax(np.absolute(value), axis=1)
    amax[amax == 0] = 127.0
    scale = 127.0 / amax
    value *= np.expand_dims(scale, 1)
    value = np.rint(value).astype(np.int8)
    if old_shape:
        value = value.reshape(old_shape)
    return value, scale


def _layer_count(index: Index, part: str) -> int:
    pattern = re.compile(rf"^{part}/layer_(\d+)/")
    numbers = [int(m.group(1)) for e in index.variables if (m := pattern.match(e.name))]
    return max(numbers) + 1 if numbers else 0


def _scalar(index: Index, name: str) -> int:
    for e in index.variables:
        if e.name == name and not e.shape:
            return int(np.frombuffer(e.raw, dtype=np.dtype(e.dtype))[0])
    raise ShrinkError(f"model.bin has no {name}; is it a Whisper model?")


def quantizable(index: Index) -> set[str]:
    """Names CTranslate2's converter would store as int8: a weight whose layer has a <name>_scale slot."""
    from ctranslate2.specs import model_spec, whisper_spec

    spec = whisper_spec.WhisperSpec(_layer_count(index, "encoder"), _scalar(index, "encoder/num_heads"),
                                    _layer_count(index, "decoder"), _scalar(index, "decoder/num_heads"))
    if index.revision != spec.revision:
        raise ShrinkError(f"model.bin is WhisperSpec revision {index.revision}; this CTranslate2 knows "
                          f"revision {spec.revision}.")
    names = set()
    for entry in index.variables:
        scope, key = model_spec._parent_scope(entry.name)
        try:
            layer = model_spec.index_spec(spec, scope)
            getattr(layer, key)
        except Exception:
            raise ShrinkError(f"{entry.name} isn't part of a Whisper model as this CTranslate2 knows it; "
                              "stopping rather than guessing.") from None
        if entry.shape and hasattr(layer, f"{key}_scale"):
            names.add(entry.name)
    return names


def _check(index: Index) -> None:
    if index.spec != "WhisperSpec":
        raise ShrinkError(f"this is a {index.spec or 'unnamed'} model; the script only knows Whisper.")
    names = {e.name for e in index.variables}
    if any(n.endswith("_scale") for n in names) or any(e.dtype == "int8" and e.shape for e in index.variables):
        raise ShrinkError("this model already has int8 weights; it's already shrunk.")
    if any(e.dtype == "bfloat16" for e in index.variables):
        raise ShrinkError("this model has bfloat16 weights, which this script doesn't read.")
    missing = [target for _, target in index.aliases if target not in names]
    if missing:
        raise ShrinkError(f"model.bin points to weights it doesn't have ({missing[0]}).")


def copy_size(index: Index, targets: set[str]) -> int:
    """Bytes the shrunk model.bin will take (headers aside)."""
    total = 0
    for e in index.variables:
        count = int(np.prod(e.shape)) if e.shape else 1
        if e.name in targets:
            total += count + 4 * e.shape[0]             # int8 values, float32 scale per row
        elif e.shape and e.dtype == "float32":
            total += 2 * count                           # becomes float16
        else:
            total += e.nbytes
    return total


# ---------- making the copy ----------

def shrink(src: Path, dst: Path, *, force: bool = False, log=print) -> Path:
    """Write the int8 copy of src to dst and return dst/model.bin. src is only read."""
    model = src / "model.bin"
    if not model.is_file():
        raise ShrinkError(f"there's no model.bin in {src}.")
    if src.resolve() == dst.resolve():
        raise ShrinkError("the copy needs its own folder; the original is never written to.")
    if (dst / "model.bin").exists() and not force:
        raise ShrinkError(f"{dst} already has a model; add --force to make it again.")

    with open(model, "rb") as f:
        index = read_index(f)
    _check(index)
    targets = quantizable(index)
    need = copy_size(index, targets)
    probe_dir = dst
    while not probe_dir.exists() and probe_dir != probe_dir.parent:
        probe_dir = probe_dir.parent
    free = shutil.disk_usage(probe_dir).free
    if free < need + SPARE_DISK:
        raise ShrinkError(f"the drive has {free / 1e9:.1f} GB free; the copy needs {need / 1e9:.1f} GB.")
    log(f"{len(targets)} of {len(index.variables)} weights become int8: "
        f"{model.stat().st_size / 1e9:.2f} GB -> about {need / 1e9:.2f} GB.")

    dst.mkdir(parents=True, exist_ok=True)
    partial = dst / "model.bin.partial"
    entries = {e.name: e for e in index.variables}
    order = sorted([*entries, *(f"{name}_scale" for name in targets)])   # the order ModelSpec._serialize uses
    pending: dict[str, np.ndarray] = {}
    t0 = time.perf_counter()
    try:
        with open(model, "rb") as f, open(partial, "wb") as out:
            out.write(struct.pack("<I", BINARY_VERSION))
            _write_string(out, index.spec)
            out.write(struct.pack("<I", index.revision))
            out.write(struct.pack("<I", len(order)))
            for i, name in enumerate(order, 1):
                if name in pending:                     # the scale of a weight written just before
                    _write_array(out, name, pending.pop(name))
                    continue
                entry = entries[name]
                if name in targets:
                    weight, scale = quantize_int8(_load(f, entry))
                    _write_array(out, name, weight)
                    pending[f"{name}_scale"] = scale
                    del weight
                elif entry.shape and entry.dtype == "float32":   # int8_float16 keeps other floats as float16
                    _write_array(out, name, _load(f, entry).astype(np.float16))
                else:                                   # float16, integers, scalars: byte for byte
                    _write_header(out, name, entry.shape, entry.dtype, entry.nbytes)
                    f.seek(entry.offset)
                    out.write(f.read(entry.nbytes))
                if i % 100 == 0:
                    log(f"  {i}/{len(order)}")
            out.write(struct.pack("<I", len(index.aliases)))
            for alias, target in index.aliases:
                _write_string(out, alias)
                _write_string(out, target)
            out.flush()
            os.fsync(out.fileno())
        if pending:
            raise ShrinkError(f"scales left unwritten: {sorted(pending)[:3]}")
        for name in COPY_FILES:
            if (src / name).is_file():
                shutil.copy2(src / name, dst / name)
        (dst / "SOURCE.txt").write_text(
            f"An int8 copy of the model in {src.name}/, made by scripts/shrink_whisper.py on "
            f"{date.today().isoformat()}.\n\n"
            "What changed: the weights of the linear, convolution and embedding layers are stored as int8 "
            "with one float32 scale per row (CTranslate2's int8_float16 format, the way its own converter "
            "does it). Everything else is unchanged. README.md is the original's: it says where the model "
            "comes from and its licence.\n", encoding="utf-8")
        os.replace(partial, dst / "model.bin")          # last, so a model.bin is always complete
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    log(f"Saved {dst / 'model.bin'} ({(dst / 'model.bin').stat().st_size / 1e9:.2f} GB) "
        f"in {time.perf_counter() - t0:.0f} s.")
    return dst / "model.bin"


# ---------- measuring a load ----------

class _Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def process_memory() -> tuple[float, float] | None:
    """(now, peak) memory this process has claimed, in GB (Windows commit charge); None elsewhere."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD]
    counters = _Counters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return counters.PagefileUsage / 1024**3, counters.PeakPagefileUsage / 1024**3


def free_commit_gb() -> float | None:
    """How much more memory the whole computer can hand out now (Windows); None elsewhere."""
    if sys.platform != "win32":
        return None

    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = Status()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullAvailPageFile / 1024**3


def _test_clips(settings, clips_file: Path | None) -> tuple[list[str], list[np.ndarray]] | None:
    """The dilu voice reading the Sinhala test sentences. Piper sounds a little different every run,
    so the clips are saved once and every model hears the same ones."""
    if clips_file and clips_file.is_file():
        with np.load(clips_file, allow_pickle=False) as data:
            sentences = [str(s) for s in data["sentences"]]
            return sentences, [data[f"clip{i}"] for i in range(len(sentences))]
    dilu_path = settings.path("tts.piper_dir", "models/piper") / "si_LK-dilu-medium.onnx"
    if not dilu_path.is_file():
        return None
    from jarvis.voice.audio_io import resample
    from jarvis.voice.tts import PiperTTS

    spec = importlib.util.spec_from_file_location("get_sinhala_whisper", ROOT / "scripts" / "get_sinhala_whisper.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    sentences = helper.test_sentences()
    dilu = PiperTTS(dilu_path)
    clips = [resample(dilu.synthesize(s), dilu.sample_rate, 16000).astype(np.float32) for s in sentences]
    if clips_file:
        np.savez(clips_file, sentences=np.array(sentences), **{f"clip{i}": c for i, c in enumerate(clips)})
    return sentences, clips


def _probe_child(folder: Path, clips_file: Path | None = None) -> dict:
    """Runs in its own process: load the model the way Jarvis does, then read the dilu sentences to it."""
    sys.path.insert(0, str(ROOT / "src"))
    from jarvis.config import load_settings
    from jarvis.gpu import prepare_cuda
    from jarvis.voice.stt import load_whisper

    settings = load_settings(load_env=False)
    prepare_cuda()
    import faster_whisper  # noqa: F401  (imported before measuring, so only the load itself counts)

    before = process_memory()
    t0 = time.perf_counter()
    model = load_whisper(str(folder), settings.get("stt.device", "cuda"),
                         settings.get("stt.compute_type", "int8_float16"))
    result = {"load_s": round(time.perf_counter() - t0, 2), "device": str(model.model.device)}
    after = process_memory()
    if before and after:
        result.update(before_gb=round(before[0], 2), peak_gb=round(after[1], 2), kept_gb=round(after[0], 2))

    from jarvis.evaluation.wer import corpus_score

    test = _test_clips(settings, clips_file)
    if test:
        sentences, clips = test
        texts = []
        for clip in clips:
            segments, _ = model.transcribe(clip, language="si", beam_size=1, vad_filter=True)
            texts.append(" ".join(s.text.strip() for s in segments).strip())
        result.update(texts=texts, cer=round(corpus_score(zip(sentences, texts)).cer, 4))
    return result


def probe(folder: Path, clips_file: Path | None = None) -> dict | None:
    """Measure loading folder in a separate process, so a failure or a big peak can't hurt this one."""
    command = [sys.executable, str(Path(__file__).resolve()), "--probe-child", str(folder)]
    if clips_file:
        command += ["--probe-clips", str(clips_file)]
    run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    lines = [ln for ln in run.stdout.splitlines() if ln.startswith("{")]
    if run.returncode != 0 or not lines:
        tail = (run.stderr or run.stdout).strip().splitlines()[-3:]
        print(f"  Loading {folder.name} failed: {' | '.join(tail) or 'no output'}")
        return None
    return json.loads(lines[-1])


def report(label: str, result: dict | None) -> None:
    if not result:
        return
    memory = (f"; memory {result['before_gb']:.2f} GB before, {result['peak_gb']:.2f} GB at the peak, "
              f"{result['kept_gb']:.2f} GB while loaded" if "peak_gb" in result else "")
    cer = f"; CER on the dilu sentences {result['cer']:.1%}" if "cer" in result else ""
    print(f"  {label}: loaded on {result['device']} in {result['load_s']:.1f} s{memory}{cer}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, nargs="?", help="a CTranslate2 Whisper folder (float16)")
    ap.add_argument("--out", type=Path, help="where to put the copy (default: <source>-int8)")
    ap.add_argument("--force", action="store_true", help="make the copy again if it's already there")
    ap.add_argument("--no-check", action="store_true", help="don't load the copy afterwards")
    ap.add_argument("--check-only", action="store_true", help="don't make anything; measure the copy")
    ap.add_argument("--compare", action="store_true", help="also measure loading the original")
    ap.add_argument("--probe-child", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--probe-clips", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args.probe_child:
        print(json.dumps(_probe_child(args.probe_child, args.probe_clips)))
        return 0
    if not args.source:
        ap.error("give the model folder, e.g. models/whisper-si-large-v3")
    src = args.source if args.source.is_absolute() else ROOT / args.source
    dst = args.out or src.with_name(src.name + "-int8")
    dst = dst if dst.is_absolute() else ROOT / dst

    if not args.check_only:
        sys.modules.setdefault("torch", None)   # CTranslate2's spec module tries torch; it isn't needed here
        try:
            shrink(src, dst, force=args.force)
        except ShrinkError as exc:
            print(f"Not made: {exc}")
            return 1
        memory = process_memory()
        if memory:
            print(f"Making it took {memory[1]:.2f} GB of memory at most.")
    if args.no_check:
        return 0

    print("\nLoading it the way Jarvis does, in a separate process...")
    with tempfile.TemporaryDirectory() as tmp:
        clips_file = Path(tmp) / "dilu-clips.npz"       # the first load saves them, the second reuses them
        copy = probe(dst, clips_file)
        report(dst.name, copy)
        if args.compare:
            free = free_commit_gb()
            if free is not None and free < MIN_FREE_COMMIT_FOR_ORIGINAL:
                print(f"  Skipped the original: only {free:.1f} GB of memory is free (it needs "
                      f"{MIN_FREE_COMMIT_FOR_ORIGINAL:.0f}). Close other apps and use --check-only --compare.")
            else:
                original = probe(src, clips_file)
                report(src.name, original)
                if copy and original and "texts" in copy and "texts" in original:
                    same = sum(a == b for a, b in zip(copy["texts"], original["texts"]))
                    print(f"\n  The same text for {same} of {len(copy['texts'])} sentences (same audio).")
                    for a, b in zip(original["texts"], copy["texts"]):
                        if a != b:
                            print(f"    original: {a}\n    copy:     {b}")
    rel = dst.relative_to(ROOT).as_posix() if dst.is_relative_to(ROOT) else str(dst)
    print(f"\nTo use it, in config/languages.toml under [si]:\n  stt_model = \"{rel}\"")
    print("Then score it on your recordings: uv run python scripts/eval_stt.py --lang si "
          f"--model {args.source.as_posix()} --model {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
