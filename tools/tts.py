"""Supertonic 3 Korean TTS wrapper. synth(text, voice) -> (wav, sr)."""
import os, sys
import numpy as np
import soundfile as sf

ST = os.environ.get("ST3", "/home/claude/st3")
sys.path.insert(0, os.environ.get("ST_PY", "/home/claude/supertonic/py"))
from helper import load_text_to_speech, load_voice_style  # noqa: E402

_tts = None


def tts():
    global _tts
    if _tts is None:
        _tts = load_text_to_speech(f"{ST}/onnx")
    return _tts


def synth(text, voice="F1", speed=1.15, steps=10):
    t = tts()
    st = load_voice_style([f"{ST}/voice_styles/{voice}.json"])
    wav, dur = t(text, "ko", st, steps, speed=speed, silence_duration=0.15)
    w = wav[0][: int(float(np.ravel(dur)[0]) * t.sample_rate)]
    return w, t.sample_rate


if __name__ == "__main__":
    w, sr = synth(sys.argv[2], sys.argv[1])
    sf.write(sys.argv[3], w, sr)
    print(len(w) / sr)
