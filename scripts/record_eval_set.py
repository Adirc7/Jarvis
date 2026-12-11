"""Record yourself reading test sentences, to measure speech recognition later.

    uv run python scripts/record_eval_set.py eval/sentences_en.txt --lang en
    uv run python scripts/record_eval_set.py eval/sentences_si.txt --lang si
    uv run python scripts/record_eval_set.py eval/sentences_singlish.txt --lang si --set singlish
    uv run python scripts/record_eval_set.py eval/sentences_si.txt --lang si --speaker friend1

For each sentence: press Enter FIRST, then read it aloud, then press Enter again.
While it records, a meter shows the seconds and how loud the microphone hears
you; a clip with no voice in it (too short, or silent) is refused and asked for
again, and empty clips from earlier runs go to rejected/. Recordings go
to eval/recordings/<set>/ (the language code unless --set is given) with a
manifest.csv of file -> correct text. Recording again never overwrites a clip.
Stop any time (q, or a power cut): the next run skips sentences you already
recorded (--again records them anyway).

Recordings for TRAINING go in their own set, never mixed with the test set:
    uv run python scripts/record_eval_set.py data/generated/si_reading_list.txt --lang si --set si-train
They stay on your laptop (the folder is in .gitignore). Only record other
people if they agree.

Then score models with scripts/eval_stt.py.
"""

from __future__ import annotations

import argparse
import csv
import sys
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jarvis.voice.audio_io import load_wav, save_wav  # noqa: E402

RATE = 16000
# A clip that caught a voice. 11 Dec: the first 12 clips were 0.0-1.8 s and peaked at 0.006-0.013,
# room noise; a voice near the laptop's microphone peaks around 0.1 and up.
MIN_SECONDS = 0.6
MIN_PEAK = 0.02
METER_FULL = 0.3      # the level meter is full at this peak
METER_WIDTH = 24


def read_sentences(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()   # -sig: Notepad may add a BOM
    return [l.strip() for l in lines if l.strip() and not l.lstrip().startswith("#")]


def clip_name(out_dir: Path, speaker: str, sentences: Path, index: int) -> str:
    """me_sentences_si_003.wav, or me_sentences_si_003-2.wav if that exists."""
    base = f"{speaker}_{sentences.stem}_{index:03d}"
    name, n = f"{base}.wav", 1
    while (out_dir / name).exists():
        n += 1
        name = f"{base}-{n}.wav"
    return name


def too_weak(audio: np.ndarray) -> str | None:
    """Why a clip didn't catch a voice ("only 0.2 s", "almost silent"), or None if it did."""
    seconds = len(audio) / RATE
    if seconds < MIN_SECONDS:
        return f"only {seconds:.1f} s long"
    peak = float(np.abs(audio).max())
    return None if peak >= MIN_PEAK else f"almost silent: loudest {peak:.3f}, a voice reaches {MIN_PEAK} and up"


def meter(seconds: float, peak: float) -> str:
    """'  2.4 s  ██████··················' : what the microphone is hearing right now."""
    bars = round(min(1.0, peak / METER_FULL) * METER_WIDTH)
    return f"   {seconds:4.1f} s  {'█' * bars}{'·' * (METER_WIDTH - bars)} "


def set_aside_empty(out_dir: Path, manifest: Path) -> int:
    """Clips from earlier runs that caught nothing go to rejected/ and leave the manifest, so they're
    recorded again and never scored. Nothing is deleted. Returns how many."""
    with open(manifest, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames or ["file", "text", "speaker", "lang"], list(reader)
    keep, empty = [], []
    for row in rows:
        path = out_dir / row["file"]
        try:
            audio, _ = load_wav(path)
        except (OSError, ValueError, EOFError):
            audio = None
        (empty if audio is None or too_weak(audio) else keep).append(row)
    if not empty:
        return 0
    rejected = out_dir / "rejected"
    rejected.mkdir(exist_ok=True)
    for row in empty:
        path = out_dir / row["file"]
        if path.is_file():
            path.replace(rejected / path.name)
    with open(manifest, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(keep)
    return len(empty)


def record_until_enter() -> np.ndarray:
    """Record until Enter, showing the time and a level meter so you can see your voice arrive."""
    import sounddevice as sd

    frames: list[np.ndarray] = []
    heard = {"n": 0, "peak": 0.0, "loudest": 0.0}
    stop = threading.Event()

    def callback(indata, n, t, status):
        block = indata[:, 0].copy()
        frames.append(block)
        heard["n"] += len(block)
        heard["peak"] = float(np.abs(block).max()) if len(block) else 0.0
        heard["loudest"] = max(heard["loudest"], heard["peak"])

    def wait_for_enter():
        input()
        stop.set()

    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=callback):
        print("   ● Recording: read the sentence now, then press Enter.")
        threading.Thread(target=wait_for_enter, daemon=True).start()
        while not stop.wait(0.1):
            print("\r" + meter(heard["n"] / RATE, heard["peak"]), end="", flush=True)
    # 11 Dec: the last line showed the silence after the sentence, so a good clip looked empty.
    print("\r" + meter(heard["n"] / RATE, heard["loudest"]) + "(the loudest moment)")
    return np.concatenate(frames) if frames else np.zeros(0, np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sentences", type=Path)
    ap.add_argument("--lang", required=True, help="Jarvis language code: en, si, ta")
    ap.add_argument("--speaker", default="me", help="label for whoever is reading")
    ap.add_argument("--set", dest="set_name", help="folder under eval/recordings (default: the language code)")
    ap.add_argument("--again", action="store_true", help="also record sentences already in the manifest")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    sentences = read_sentences(args.sentences)
    out_dir = ROOT / "eval" / "recordings" / (args.set_name or args.lang)
    manifest = out_dir / "manifest.csv"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import sounddevice as sd
        print(f"Microphone: {sd.query_devices(kind='input')['name']} (Windows' default input)")
    except Exception as exc:  # noqa: BLE001 - recording itself reports a missing microphone
        print(f"Microphone: not found ({exc})")
    if manifest.is_file():
        moved = set_aside_empty(out_dir, manifest)
        if moved:
            print(f"{moved} earlier clip(s) caught no voice; moved to {out_dir / 'rejected'} "
                  "and they'll be recorded again.")
    print("For each sentence: press Enter FIRST, then read it aloud, then press Enter again.")
    existing = manifest.is_file()
    done: set[tuple[str, str]] = set()
    if existing and not args.again:
        with open(manifest, encoding="utf-8") as f:
            done = {(row["text"], row["speaker"]) for row in csv.DictReader(f)}
        left = sum((t, args.speaker) not in done for t in sentences)
        print(f"{len(sentences) - left} of {len(sentences)} already recorded; {left} to go.")
    with open(manifest, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not existing:
            writer.writerow(["file", "text", "speaker", "lang"])
        for i, text in enumerate(sentences, 1):
            if (text, args.speaker) in done:
                continue
            print(f"\n[{i}/{len(sentences)}] {text}")
            prompt = "   Enter = start recording, s = skip, q = quit: "
            audio: np.ndarray | None = None
            while True:
                cmd = input(prompt).strip().lower()
                if cmd in ("q", "s") or (cmd == "k" and audio is not None):
                    break
                audio = record_until_enter()
                problem = too_weak(audio)
                if problem is None:
                    cmd = "k"
                    break
                print(f"   ✗ That didn't catch your voice ({problem}).")
                prompt = "   Enter = record it again, k = keep it anyway, s = skip, q = quit: "
            if cmd == "q":
                break
            if cmd == "s":
                continue
            name = clip_name(out_dir, args.speaker, args.sentences, i)
            save_wav(out_dir / name, audio, RATE)
            writer.writerow([name, text, args.speaker, args.lang])
            f.flush()
            print(f"   saved {name} ({len(audio) / RATE:.1f} s)")
    print(f"\nManifest: {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
