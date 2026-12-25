"""Shorts renderer for 경제가읽힌다 (econ) and 짤방공방 (jjal).

Usage: python3 render.py spec.json out.mp4
Spec lines: {"say": TTS text (hangul readings), "cap": on-screen caption, "show": n}
Markup in any display text: {word} = accent colour.
"""
import json, os, re, subprocess, sys, math
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
W, H, FPS = 1080, 1920, 30
FD = "/usr/share/fonts/opentype/noto/"
_fc = {}


def F(size, w="Bold"):
    k = (size, w)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(f"{FD}NotoSansCJK-{w}.ttc", size, index=1)  # KR
    return _fc[k]


def parse(text):
    out = []
    for i, part in enumerate(re.split(r"[{}]", text)):
        if part:
            out.append((part, i % 2 == 1))
    return out


def tw(d, text, font):
    return d.textlength(re.sub(r"[{}]", "", text), font=font)


def wrap(d, text, font, maxw):
    lines, cur = [], ""
    for word in text.split(" "):
        cand = (cur + " " + word).strip()
        if tw(d, cand, font) <= maxw or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    # carry brace state across wrapped lines
    fixed, open_ = [], False
    for ln in lines:
        s = ("{" if open_ else "") + ln
        open_ = (s.count("{") > s.count("}"))
        fixed.append(s + ("}" if open_ else ""))
    return fixed


def rich(d, xy, text, font, fill, accent, anchor="l", stroke=0, sfill=None):
    x, y = xy
    total = tw(d, text, font)
    if anchor == "m":
        x -= total / 2
    for part, acc in parse(text):
        d.text((x, y), part, font=font, fill=accent if acc else fill,
               stroke_width=stroke, stroke_fill=sfill)
        x += d.textlength(part, font=font)


def rich_block(d, cx, y, text, font, fill, accent, maxw, lh, anchor="m", stroke=0, sfill=None):
    for ln in wrap(d, text, font, maxw):
        rich(d, (cx, y), ln, font, fill, accent, anchor, stroke, sfill)
        y += lh
    return y


# ---------------------------------------------------------------- audio
_wm = None


def _whisper():
    global _wm
    if _wm is None:
        from faster_whisper import WhisperModel
        _wm = WhisperModel(os.environ.get("WHISPER", "medium"), device="cpu", compute_type="int8")
    return _wm


def hear(w, sr):
    """Transcribe a line with Whisper (16 kHz)."""
    import librosa
    x = librosa.resample(w.astype(np.float32), orig_sr=sr, target_sr=16000)
    segs, _ = _whisper().transcribe(x, language="ko", beam_size=5)
    return "".join(s.text for s in segs).strip()


_D = "영일이삼사오육칠팔구"


def _int_ko(n):
    if n == 0:
        return "영"
    out, units, big = "", ["", "십", "백", "천"], ["", "만", "억", "조"]
    g = 0
    while n:
        n, chunk = divmod(n, 10000)
        if chunk:
            c, i = "", 0
            while chunk:
                chunk, d = divmod(chunk, 10)
                if d:
                    c = ("" if d == 1 and i else _D[d]) + units[i] + c
                i += 1
            out = c + big[g] + out
        g += 1
    return out


def num_ko(t):
    """Arabic numerals in an ASR transcript -> Sino-Korean readings."""
    t = t.replace(",", "")
    def rep(m):
        a, b = m.group(1), m.group(2)
        r = _int_ko(int(a))
        if b:
            r += "점" + "".join(_D[int(c)] for c in b)
        return r
    t = re.sub(r"(\d+)(?:\.(\d+))?", rep, t)
    return t.replace("%", "퍼센트")


def score(said, heard):
    import difflib
    heard = num_ko(heard)
    said = num_ko(said)
    def norm(t):
        return re.sub(r"[^가-힣a-zA-Z0-9]", "", t)
    return difflib.SequenceMatcher(None, norm(said), norm(heard)).ratio()


def clean(w, sr):
    """Trim leading/trailing silence and add a short fade-out."""
    a = np.abs(w)
    idx = np.where(a > 0.008)[0]
    if len(idx):
        w = w[max(0, idx[0] - int(0.02 * sr)): min(len(w), idx[-1] + int(0.08 * sr))]
    n = int(0.04 * sr)
    if len(w) > n:
        w = w.copy()
        w[-n:] *= np.linspace(1, 0, n)
    return w


def build_audio(spec, workdir):
    from tts import synth
    voice = spec.get("voice", "F1")
    speed = spec.get("speed", 1.1)
    steps = spec.get("steps", 16)
    tries = spec.get("tries", 3)
    gap = spec.get("gap", 0.32)
    segs, sr = [], 44100
    timeline = []
    report = []
    t = 0.0
    says = [ln["say"] for sc in spec["scenes"] for ln in sc["lines"]]
    qi = -1
    for si, sc in enumerate(spec["scenes"]):
        for li, ln in enumerate(sc["lines"]):
            best = None
            qi += 1
            ctx = {}
            if spec["channel"] == "econ":  # 앞뒤 문장을 함께 알려줘 억양이 이어지게
                ctx = {"prev": " ".join(says[max(0, qi - 2):qi]) or None, "nxt": says[qi + 1] if qi + 1 < len(says) else None}
            for k in range(tries):
                w, sr = synth(ln["say"], voice, speed, steps, **ctx)
                w = clean(w, sr)
                heard = hear(w, sr) if spec.get("check", True) else ""
                sc_ = score(ln["say"], heard) if heard else 1.0
                if best is None or sc_ > best[0]:
                    best = (sc_, w, heard)
                if sc_ >= 0.93:
                    break
            sc_, w, heard = best
            report.append((round(sc_, 2), ln["say"], heard))
            segs.append(w)
            dur = len(w) / sr
            timeline.append((si, li, t, t + dur + gap))
            segs.append(np.zeros(int(gap * sr), dtype=np.float32))
            t += dur + gap
        pad = sc.get("pad", 0.2)
        if pad:
            segs.append(np.zeros(int(pad * sr), dtype=np.float32))
            s_, l_, a_, b_ = timeline[-1]
            timeline[-1] = (s_, l_, a_, b_ + pad)
            t += pad
    segs.append(np.zeros(int(0.8 * sr), dtype=np.float32))
    audio = np.concatenate(segs)
    peak = np.max(np.abs(audio)) or 1
    audio = audio / peak * 0.89
    path = os.path.join(workdir, "voice.wav")
    sf.write(path, audio, sr)
    with open(os.path.join(workdir, "asr_check.txt"), "w") as f:
        for r in report:
            f.write(f"{r[0]}\t{r[1]}\t{r[2]}\n")
    for r in report:
        flag = "  " if r[0] >= 0.85 else "!!"
        print(f"{flag} {r[0]:.2f} | {r[1]} | {r[2]}")
    return path, timeline, t


# ---------------------------------------------------------------- econ style
NAVY = (12, 20, 46)
RED = (226, 35, 58)
UP, DOWN = (255, 72, 88), (80, 150, 255)
GOLD = (255, 208, 64)
WHITE = (240, 243, 250)
MUTE = (150, 162, 190)


def econ_bg():
    big = Image.new("RGB", (W + 400, H), NAVY)
    d = ImageDraw.Draw(big)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W + 400, y)], fill=(int(10 + 10 * k), int(18 + 12 * k), int(44 + 22 * k)))
    for x in range(0, W + 400, 90):
        d.line([(x, 0), (x, H)], fill=(24, 36, 72), width=1)
    for y in range(0, H, 90):
        d.line([(0, y), (W + 400, y)], fill=(24, 36, 72), width=1)
    rng = np.random.default_rng(7)
    p = 1100
    pts = []
    for x in range(0, W + 400, 30):
        p += rng.normal(-1.5, 22)
        pts.append((x, p))
    for i, (x, y) in enumerate(pts):
        o, c = y, y + rng.normal(0, 30)
        col = (70, 40, 60) if c > o else (40, 60, 100)
        d.rectangle([x - 8, min(o, c), x + 8, max(o, c) + 2], fill=col)
    d.line(pts, fill=(60, 80, 140), width=3)
    return big.filter(ImageFilter.GaussianBlur(2))


def econ_header(d, spec):
    d.rectangle([60, 150, 186, 200], fill=RED)
    d.text((123, 175), "NEWS", font=F(36, "Black"), fill=WHITE, anchor="mm")
    d.text((204, 175), spec.get("header", "경제 뉴스 1분"), font=F(40, "Bold"), fill=WHITE, anchor="lm")
    d.text((W - 60, 175), spec["date"], font=F(34, "Medium"), fill=MUTE, anchor="rm")
    d.rectangle([60, 222, W - 60, 226], fill=RED)


def econ_scene(spec, sc, li):
    """Static overlay (RGBA) for scene sc at line li."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    econ_header(d, spec)
    shown = sc["lines"][li].get("show", li + 1)
    if sc["type"] == "intro":
        d.text((W / 2, 420), sc.get("kicker", "오늘의 경제 뉴스"), font=F(60, "Bold"), fill=WHITE, anchor="mm")
        rich(d, (W / 2, 470), "{" + sc.get("big", "1분 요약") + "}", F(150, "Black"), WHITE, RED, "m")
        y = 720
        for i, it in enumerate(sc["items"][:shown] if sc.get("reveal") else sc["items"]):
            d.ellipse([90, y + 8, 150, y + 68], fill=RED)
            d.text((120, y + 38), str(i + 1), font=F(38, "Black"), fill=WHITE, anchor="mm")
            rich_block(d, 180, y + 4, it, F(50, "Bold"), WHITE, GOLD, W - 260, 66, "l")
            y += 130
        if sc.get("note"):
            d.rounded_rectangle([140, y + 20, W - 140, y + 90], 30, fill=(150, 20, 40))
            d.text((W / 2, y + 55), sc["note"], font=F(34, "Medium"), fill=WHITE, anchor="mm")
    elif sc["type"] == "card":
        d.ellipse([60, 270, 140, 350], fill=RED)
        d.text((100, 310), str(sc["num"]), font=F(52, "Black"), fill=WHITE, anchor="mm")
        rich(d, (165, 272), sc["title"], F(64, "Black"), WHITE, GOLD)
        d.text((W - 60, 368), sc.get("src", ""), font=F(30, "Regular"), fill=MUTE, anchor="ra")
        # value card
        d.rounded_rectangle([70, 430, W - 70, 860], 36, fill=(16, 28, 64), outline=(90, 120, 200), width=4)
        d.text((W / 2, 500), sc["label"], font=F(46, "Medium"), fill=(200, 210, 235), anchor="mm")
        col = UP if sc.get("dir") == "up" else DOWN if sc.get("dir") == "down" else WHITE
        val = sc["value"]
        vf = F(150 if len(val) <= 7 else 124 if len(val) <= 9 else 100, "Black")
        d.text((W / 2, 640), val, font=vf, fill=col, anchor="mm")
        if sc.get("delta"):
            d.text((W / 2, 770), sc["delta"], font=F(60, "Black"), fill=col, anchor="mm")
        if sc.get("sub"):
            d.text((W / 2, 822), sc["sub"], font=F(36, "Medium"), fill=(200, 210, 235), anchor="mm")
        y = 920
        bl = sc.get("bullets", [])
        for i, b in enumerate(bl[: max(0, shown - 1)] if sc.get("reveal", True) else bl):
            d.rounded_rectangle([70, y, W - 70, y + 118], 22, fill=(20, 32, 70))
            d.rectangle([70, y, 82, y + 118], fill=RED)
            yy = y + (59 - 30 if tw(d, b, F(44, "Bold")) < W - 220 else 59 - 62)
            rich_block(d, 110, yy, b, F(44, "Bold"), WHITE, GOLD, W - 220, 60, "l")
            y += 138
        if sc.get("wallet") and shown >= len(sc["lines"]):
            wl = wrap(d, sc["wallet"], F(36, "Medium"), W - 220)
            d.rounded_rectangle([70, y, W - 70, y + 80 + 48 * len(wl)], 22, fill=(70, 52, 10))
            d.text((110, y + 16), "내 지갑엔?", font=F(34, "Black"), fill=GOLD)
            rich_block(d, 110, y + 62, sc["wallet"], F(36, "Medium"), WHITE, GOLD, W - 220, 48, "l")
    elif sc["type"] == "outro":
        d.text((W / 2, 640), sc.get("kicker", "오늘 영상은"), font=F(64, "Bold"), fill=WHITE, anchor="mm")
        rich(d, (W / 2, 690), "{" + sc.get("big", "발표된 수치") + "}", F(120, "Black"), WHITE, GOLD, "m")
        d.rounded_rectangle([300, 870, W - 300, 940], 35, fill=RED)
        d.text((W / 2, 905), sc.get("note", "투자 권유 아님"), font=F(38, "Bold"), fill=WHITE, anchor="mm")
        if sc.get("sub"):
            d.text((W / 2, 1010), sc["sub"], font=F(42, "Medium"), fill=(200, 210, 235), anchor="mm")
    # caption
    cap = sc["lines"][li]["cap"]
    cf = F(54, "Bold")
    lines = wrap(d, cap, cf, W - 180)
    bh = 40 + 72 * len(lines)
    top = 1600 - bh
    d.rounded_rectangle([50, top, W - 50, 1600], 24, fill=(0, 0, 0, 175))
    y = top + 18
    for ln in lines:
        rich(d, (W / 2, y), ln, cf, WHITE, GOLD, "m")
        y += 72
    return im


def econ_ticker(spec):
    unit_txt = spec.get("ticker", "") + "  ·"
    f = F(36, "Bold")
    bb = ImageDraw.Draw(Image.new("RGB", (10, 10))).textbbox((0, 0), unit_txt, font=f)
    uw = bb[2] + 50
    unit = Image.new("RGB", (uw, 70), RED)
    ImageDraw.Draw(unit).text((25, 35), unit_txt, font=f, fill=WHITE, anchor="lm")
    reps = W // uw + 2
    strip = Image.new("RGB", (uw * reps, 70), RED)
    for i in range(reps):
        strip.paste(unit, (i * uw, 0))
    strip.unit = uw
    return strip


# ---------------------------------------------------------------- jjal style
JBLACK = (14, 14, 16)
JYEL = (255, 214, 0)


def jjal_logo(d):
    d.ellipse([48, 96, 108, 156], fill=JYEL)
    d.text((78, 126), "ㅋ", font=F(40, "Black"), fill=JBLACK, anchor="mm")
    d.text((122, 126), "짤방공방", font=F(40, "Black"), fill=JYEL, anchor="lm")


def post_card(sc, shown):
    """Recreated community-post card (re-typed text, no original screenshot)."""
    p = sc["post"]
    cw = W - 120
    im = Image.new("RGBA", (cw, 1600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = 44
    y = pad
    d.text((pad, y), p.get("board", "커뮤니티"), font=F(38, "Black"), fill=(60, 90, 200))
    d.text((cw - pad, y + 4), p.get("meta", ""), font=F(32, "Regular"), fill=(140, 140, 150), anchor="ra")
    y += 56
    if p.get("title"):
        y = rich_block(d, pad, y, p["title"], F(46, "Black"), (20, 20, 24), (20, 20, 24), cw - 2 * pad, 62, "l") + 8
        d.line([(pad, y), (cw - pad, y)], fill=(225, 225, 230), width=2)
        y += 24
    body = p["body"][: max(1, shown)] if sc.get("reveal", True) else p["body"]
    for b in body:
        hl = b.startswith("!")
        b = b.lstrip("!")
        lines = wrap(d, b, F(52, "Bold"), cw - 2 * pad - 30)
        h = 74 * len(lines)
        if hl:
            d.rounded_rectangle([pad - 14, y - 10, cw - pad + 14, y + h + 6], 14, outline=(230, 190, 0), width=6, fill=(255, 250, 220))
        for ln in lines:
            rich(d, (pad, y), ln, F(52, "Bold"), (30, 30, 34), (200, 40, 40))
            y += 74
        y += 30
    if p.get("footer"):
        d.text((pad, y + 4), p["footer"], font=F(30, "Regular"), fill=(140, 140, 150))
        y += 50
    bh = y + pad - 20
    card = Image.new("RGBA", (cw, bh), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([0, 0, cw - 1, bh - 1], 28, fill=(250, 250, 252), outline=JYEL, width=6)
    card.alpha_composite(im.crop((0, 0, cw, bh)))
    return card


def jjal_scene(spec, sc, li):
    im = Image.new("RGBA", (W, H), JBLACK + (255,))
    d = ImageDraw.Draw(im)
    jjal_logo(d)
    t1, t2 = spec["title"]
    rich(d, (W / 2, 190), t1, F(56, "Bold"), WHITE, JYEL, "m")
    t2f = F(92 if tw(d, t2, F(92, "Black")) < W - 80 else 76, "Black")
    rich(d, (W / 2, 270), "{" + t2 + "}", t2f, WHITE, JYEL, "m", stroke=3, sfill=(0, 0, 0))
    shown = sc["lines"][li].get("show", li + 1)
    top = 440
    if sc["type"] == "post":
        card = post_card(sc, shown)
        if card.height > 1050:
            card = card.resize((int(card.width * 1050 / card.height), 1050))
        top = 430
        im.alpha_composite(card, ((W - card.width) // 2, top))
        bottom = top + card.height
    elif sc["type"] == "big":
        yy = 620
        for para in sc["text"].split("\n"):
            yy = rich_block(d, W / 2, yy, para, F(88, "Black"), WHITE, JYEL, W - 160, 120, "m")
        if sc.get("sub"):
            rich_block(d, W / 2, 1000, sc["sub"], F(44, "Medium"), (200, 200, 205), JYEL, W - 200, 62, "m")
        bottom = 1150
    elif sc["type"] == "dict":
        d.rounded_rectangle([60, top, W - 60, top + 640], 28, fill=(28, 28, 32), outline=JYEL, width=4)
        y = top + 50
        for head, desc in sc["entries"][: max(1, shown)]:
            rich(d, (110, y), head, F(64, "Black"), JYEL, WHITE)
            y = rich_block(d, 110, y + 92, desc, F(42, "Medium"), WHITE, JYEL, W - 240, 58, "l") + 46
        bottom = top + 640
    if sc.get("source"):
        d.text((W / 2, bottom + 26), sc["source"], font=F(30, "Regular"), fill=(150, 150, 155), anchor="ma")
    cap = sc["lines"][li]["cap"]
    cf = F(56, "Black")
    lines = wrap(d, cap, cf, W - 160)
    y = 1640 - 76 * len(lines)
    d.rounded_rectangle([50, y - 26, W - 50, 1640 + 10], 26, fill=(0, 0, 0), outline=(70, 70, 76), width=3)
    for ln in lines:
        rich(d, (W / 2, y), ln, cf, WHITE, JYEL, "m")
        y += 76
    return im


# ---------------------------------------------------------------- compose
def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def mix_audio(spec, wav, total, workdir):
    """목소리를 -15 LUFS 로 맞추고, spec["music"] 이 있으면 작게 깐다."""
    out = os.path.join(workdir, "mix.wav")
    voice = "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=44100,aformat=channel_layouts=stereo"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", wav]
    if spec.get("music"):
        ms = float(spec.get("music_start", 0))
        cmd += ["-i", spec["music"], "-filter_complex",
                f"[0:a]{voice},apad=whole_dur={total}[v];"
                f"[1:a]atrim={ms}:{ms + total},asetpts=PTS-STARTPTS,loudnorm=I={spec.get('music_lufs', -34)}:TP=-9:LRA=11,"
                f"aresample=44100,aformat=channel_layouts=stereo,afade=t=in:d=0.3,afade=t=out:st={max(0, total - 1)}:d=1[m];"
                "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89:level=false[a]", "-map", "[a]"]
    else:
        cmd += ["-af", f"{voice},apad=whole_dur={total}"]
    subprocess.run(cmd + ["-t", f"{total:.3f}", out], check=True)
    return out


def render_econ(spec, out, workdir, wav, timeline, total):
    from econ_view import frames
    with open(os.path.join(workdir, "timeline.json"), "w") as f:
        json.dump({"timeline": timeline, "total": total}, f)
    snd = mix_audio(spec, wav, total, workdir)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", snd,
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out],
                          stdin=subprocess.PIPE)
    for fr in frames(spec, timeline, total):
        ff.stdin.write(fr.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg 인코딩 실패")
    return out, total


def render(spec, out):
    workdir = os.path.splitext(out)[0] + "_work"
    os.makedirs(workdir, exist_ok=True)
    tj = os.path.join(workdir, "timeline.json")
    if os.environ.get("REUSE_VOICE") and os.path.exists(tj):  # 화면·음악만 고칠 때 목소리를 다시 만들지 않음
        j = json.load(open(tj))
        wav, timeline, total = os.path.join(workdir, "voice.wav"), [tuple(x) for x in j["timeline"]], j["total"]
    else:
        wav, timeline, total = build_audio(spec, workdir)
        total += 0.4
    ch = spec["channel"]
    if ch == "econ":
        return render_econ(spec, out, workdir, wav, timeline, total)
    cache = {}
    scene_start = {}
    for si, li, a, b in timeline:
        scene_start.setdefault(si, a)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out],
                          stdin=subprocess.PIPE)
    n = int(total * FPS)
    ti = 0
    for fi in range(n):
        t = fi / FPS
        while ti < len(timeline) - 1 and t >= timeline[ti][3]:
            ti += 1
        si, li, a, b = timeline[ti]
        key = (si, li)
        if key not in cache:
            cache.clear()
            sc = spec["scenes"][si]
            cache[key] = econ_scene(spec, sc, li) if ch == "econ" else jjal_scene(spec, sc, li)
        ov = cache[key]
        k = ease((t - scene_start[si]) / 0.35)
        if ch == "econ":
            off = int(300 * t / total)
            frame = bg.crop((off, 0, off + W, H)).convert("RGBA")
            if k < 1:
                shifted = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                shifted.alpha_composite(ov, (0, int(60 * (1 - k))))
                a_ = shifted.split()[3].point(lambda v: int(v * k))
                shifted.putalpha(a_)
                frame.alpha_composite(shifted)
            else:
                frame.alpha_composite(ov)
            # progress + ticker
            fr = ImageDraw.Draw(frame)
            fr.rectangle([0, 0, int(W * t / total), 10], fill=RED)
            so = int(t * 160) % strip.unit
            frame.paste(strip.crop((so, 0, so + W, 70)), (0, 1700))
        else:
            frame = ov.copy()
            if k < 1:
                frame = Image.blend(Image.new("RGBA", (W, H), JBLACK + (255,)), ov, k)
            fr = ImageDraw.Draw(frame)
            fr.rectangle([0, 0, int(W * t / total), 8], fill=JYEL)
        ff.stdin.write(frame.convert("RGB").tobytes())
    ff.stdin.close()
    ff.wait()
    return out, total


if __name__ == "__main__":
    spec = json.load(open(sys.argv[1]))
    o, t = render(spec, sys.argv[2])
    print(o, round(t, 1), "s")
