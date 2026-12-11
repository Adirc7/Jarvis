"""Recorder helpers: clip names never overwrite earlier recordings."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np

from jarvis.config import PROJECT_ROOT


def _load():
    spec = importlib.util.spec_from_file_location("record_eval_set", PROJECT_ROOT / "scripts" / "record_eval_set.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["record_eval_set"] = module
    spec.loader.exec_module(module)
    return module


def test_clip_names_are_unique(tmp_path):
    rec = _load()
    sentences = Path("eval/sentences_si.txt")
    first = rec.clip_name(tmp_path, "me", sentences, 3)
    assert first == "me_sentences_si_003.wav"
    (tmp_path / first).write_bytes(b"x")
    second = rec.clip_name(tmp_path, "me", sentences, 3)
    assert second == "me_sentences_si_003-2.wav"
    (tmp_path / second).write_bytes(b"x")
    assert rec.clip_name(tmp_path, "me", sentences, 3) == "me_sentences_si_003-3.wav"
    assert rec.clip_name(tmp_path, "friend1", sentences, 3) == "friend1_sentences_si_003.wav"


def test_sentence_files():
    rec = _load()
    assert rec.read_sentences(PROJECT_ROOT / "eval" / "sentences_singlish.txt") == []   # template, not filled yet
    assert len(rec.read_sentences(PROJECT_ROOT / "eval" / "sentences_en.txt")) == 20
    from jarvis.voice.clarity import foreign_script_share
    for name, at_least in (("sentences_si.txt", 30), ("sentences_si_study.txt", 50), ("sentences_si_talk.txt", 30)):
        si = rec.read_sentences(PROJECT_ROOT / "eval" / name)
        assert len(si) >= at_least, name
        assert all(foreign_script_share(s, "si") == 0 for s in si), name        # all in Sinhala script
        assert not any(ch.isdigit() for s in si for ch in s), name              # no numbers (see sentences_si.txt)
        assert len(set(si)) == len(si), name                                    # no repeats


# 11 Dec: the first 12 Sinhala clips were 0.0-1.8 s and silent (Enter pressed twice, nothing on screen
# to show it). Now a meter shows the voice arriving, empty clips are refused, earlier ones set aside.

def _voice(seconds=1.5, loud=0.2):
    t = np.arange(int(16000 * seconds)) / 16000
    return (loud * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_a_clip_without_a_voice_is_refused():
    rec = _load()
    assert "only 0.0 s" in rec.too_weak(np.zeros(0, np.float32))
    assert "only 0.4 s" in rec.too_weak(_voice(0.4))
    assert "almost silent" in rec.too_weak(_voice(1.8, loud=0.013))      # the 11 Dec "1.8 s" clip
    assert rec.too_weak(_voice()) is None


def test_the_meter_fills_with_the_voice():
    rec = _load()
    assert rec.meter(0.0, 0.0).count("█") == 0
    assert rec.meter(2.4, rec.METER_FULL / 2).count("█") == rec.METER_WIDTH // 2
    assert rec.meter(2.4, 5.0).count("█") == rec.METER_WIDTH and "2.4 s" in rec.meter(2.4, 5.0)


def test_empty_clips_from_before_are_set_aside_not_deleted(tmp_path):
    from jarvis.voice.audio_io import save_wav

    rec = _load()
    save_wav(tmp_path / "me_001.wav", np.zeros(0, np.float32), 16000)
    save_wav(tmp_path / "me_002.wav", _voice(1.8, loud=0.01), 16000)
    save_wav(tmp_path / "me_003.wav", _voice(), 16000)
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("file,text,speaker,lang\n"
                        "me_001.wav,ජාවිස්,me,si\nme_002.wav,දෙක,me,si\n"
                        "me_003.wav,බ්‍රවුසර් එක වහන්න.,me,si\nme_004.wav,නැති එක,me,si\n", encoding="utf-8")
    assert rec.set_aside_empty(tmp_path, manifest) == 3               # empty, silent, and a missing file
    assert sorted(p.name for p in (tmp_path / "rejected").iterdir()) == ["me_001.wav", "me_002.wav"]
    assert manifest.read_text(encoding="utf-8").splitlines() == [
        "file,text,speaker,lang", "me_003.wav,බ්‍රවුසර් එක වහන්න.,me,si"]
    assert rec.set_aside_empty(tmp_path, manifest) == 0               # a second run changes nothing
