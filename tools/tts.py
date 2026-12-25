"""TTS wrapper. synth(text, voice, speed, steps) -> (wav float32 mono, sr).

Backend:
- ElevenLabs when the ELEVENLABS_API_KEY env var or ~/.elevenlabs_key exists (voice: Harry Kim - conversational).
- Otherwise Supertonic 3 (local fallback).
"""
import json, os, subprocess, sys, urllib.request
import numpy as np
import soundfile as sf

EL_VOICE = os.environ.get("EL_VOICE", "pb3lVZVjdFWbkhPKlelB")  # Harry Kim - conversational (대표님 지정, 2026-12-25)
OLD_VOICES = {"xRBTYoVpYsYZeuj3j8Tc"}  # 예전 목소리(ChiWoo C). 옛 spec 에 남아 있어도 새 목소리로 바꿔 읽음
EL_MODEL = os.environ.get("EL_MODEL", "eleven_multilingual_v2")


def el_key():
    k = os.environ.get("ELEVENLABS_API_KEY")
    if k:
        return k.strip()
    for p in (os.path.expanduser("~/.elevenlabs_key"), "/home/claude/.elevenlabs_key"):
        if os.path.exists(p):
            return open(p).read().strip()
    return None


def _decode(mp3):
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", "44100", "pipe:1"],
                         input=mp3, capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy(), 44100


def el_synth(text, voice=None, speed=1.0, model=None, prev=None, nxt=None):
    body = {"text": text, "model_id": model or EL_MODEL,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "style": 0.0,
                               "use_speaker_boost": True, "speed": max(0.7, min(1.2, speed))}}
    if prev:
        body["previous_text"] = prev
    if nxt:
        body["next_text"] = nxt
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice or EL_VOICE}?output_format=mp3_44100_128",
        data=json.dumps(body).encode(), method="POST",
        headers={"xi-api-key": el_key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return _decode(r.read())


def el_passage(texts, speed=1.1, seed=7, stability=0.8):
    """대본 전체를 한 번에 읽혀 문장별로 나눠 돌려준다(문장마다 말투가 달라지지 않게)."""
    import base64
    txt = "\n\n".join(texts)
    body = {"text": txt, "model_id": EL_MODEL, "seed": seed,
            "voice_settings": {"stability": stability, "similarity_boost": 0.8, "style": 0.0,
                               "use_speaker_boost": True, "speed": max(0.7, min(1.2, speed))}}
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}/with-timestamps?output_format=mp3_44100_128",
        data=json.dumps(body).encode(), method="POST",
        headers={"xi-api-key": el_key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        j = json.load(r)
    w, sr = _decode(base64.b64decode(j["audio_base64"]))
    al = j["alignment"]
    st, en = al["character_start_times_seconds"], al["character_end_times_seconds"]
    if len(st) != len(txt):
        raise RuntimeError(f"음성 정렬 길이가 대본과 다름 ({len(st)} != {len(txt)})")
    spans, p = [], 0
    for t in texts:
        spans.append((st[p], en[p + len(t) - 1]))
        p += len(t) + 2
    cuts = [0.0] + [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])] + [len(w) / sr]
    return [w[int(a * sr):int(b * sr)] for a, b in zip(cuts, cuts[1:])], sr


# ---------------- Supertonic fallback
ST = os.environ.get("ST3", "/home/claude/st3")
_tts = None


def st_synth(text, voice="F1", speed=1.12, steps=16):
    global _tts
    sys.path.insert(0, os.environ.get("ST_PY", "/home/claude/supertonic/py"))
    from helper import load_text_to_speech, load_voice_style
    if _tts is None:
        _tts = load_text_to_speech(f"{ST}/onnx")
    st = load_voice_style([f"{ST}/voice_styles/{voice}.json"])
    wav, dur = _tts(text, "ko", st, steps, speed=speed, silence_duration=0.15)
    return wav[0][: int(float(np.ravel(dur)[0]) * _tts.sample_rate)], _tts.sample_rate


def synth(text, voice=None, speed=1.0, steps=16, **kw):
    if el_key():
        v = voice if voice and len(voice) > 10 and voice not in OLD_VOICES else None
        return el_synth(text, v, speed, **kw)
    return st_synth(text, voice or "F1", speed, steps)


if __name__ == "__main__":
    w, sr = synth(sys.argv[1])
    sf.write(sys.argv[2], w, sr)
    print(len(w) / sr)
