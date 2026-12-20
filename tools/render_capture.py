"""짤방공방 capture-style renderer: original captures + captions + BGM, no voice.

Usage: python3 render_capture.py spec.json out.mp4
spec = {
  "title": ["흰 줄", "노란 큰 줄"],
  "music": "bgm.mp3",            # path relative to spec dir, or absolute (생략하면 무음)
  "music_start": 0,                # 곡 시작 위치(초)
  "source": "출처 한 줄",
  "scenes": [
    {"img": "0.img", "dur": 9, "blur": [[x1,y1,x2,y2], ...],      # boxes in original image px
     "crop": [x1,y1,x2,y2] (optional),
     "caps": ["자막1", "자막 {강조}", ...]},                          # split evenly over dur
    {"end": "마지막 질문 {강조}", "sub": "작은 줄", "dur": 3}
  ]
}
"""
import json, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render import F, rich, wrap, tw, W, H, FPS, JBLACK, JYEL, WHITE, jjal_logo, ease  # noqa: E402

AREA_TOP, AREA_BOT = 600, 1400   # 아래 1450px~ 는 유튜브 채널명·구독·버튼이 덮는 영역이라 비워 둠
CAP_TOP = 392                     # 자막 박스는 제목 바로 아래(가려지지 않는 영역)
CARD_W = W - 80


def load_img(sc, base):
    p = sc["img"] if os.path.isabs(sc["img"]) else os.path.join(base, sc["img"])
    im = Image.open(p).convert("RGB")
    for b in sc.get("blur", []):
        x1, y1, x2, y2 = [int(v) for v in b]
        reg = im.crop((x1, y1, x2, y2)).filter(ImageFilter.GaussianBlur(18))
        im.paste(reg, (x1, y1))
    if sc.get("crop"):
        im = im.crop(tuple(sc["crop"]))
    s = (CARD_W - 20) / im.width
    return im.resize((CARD_W - 20, int(im.height * s)), Image.LANCZOS)


def chrome(spec):
    base = Image.new("RGB", (W, H), JBLACK)
    d = ImageDraw.Draw(base)
    jjal_logo(d)
    t1, t2 = spec["title"]
    rich(d, (W / 2, 190), t1, F(56, "Bold"), WHITE, JYEL, "m")
    f2 = F(92 if tw(d, t2, F(92, "Black")) < W - 80 else 76, "Black")
    rich(d, (W / 2, 270), "{" + t2 + "}", f2, WHITE, JYEL, "m", stroke=3, sfill=(0, 0, 0))
    if spec.get("source"):
        d.text((W / 2, AREA_BOT + 22), spec["source"], font=F(28, "Regular"), fill=(150, 150, 155), anchor="ma")
    return base


def caption(frame, text):
    """자막 박스: 제목 바로 아래. 글자는 박스 안 정확히 위아래 가운데."""
    d = ImageDraw.Draw(frame)
    cf = F(54, "Black")
    lines = wrap(d, text, cf, W - 180)[:2]
    lh = 72
    pad = 24
    top = CAP_TOP
    bottom = top + pad * 2 + lh * len(lines)
    d.rounded_rectangle([60, top, W - 60, bottom], 26, fill=(0, 0, 0), outline=JYEL, width=4)
    # 실제 글자 모양(한글 기준)의 위·아래 끝으로 세로 가운데를 맞춤 (폰트 위쪽 여백 보정)
    gt, gb = d.textbbox((0, 0), "가나다", font=cf)[1::2]
    for i, ln in enumerate(lines):
        mid = top + pad + lh * i + lh / 2
        rich(d, (W / 2, mid - (gt + gb) / 2), ln, cf, WHITE, JYEL, "m", stroke=2, sfill=(0, 0, 0))


def render(spec, out, base_dir):
    bg = chrome(spec)
    scenes, t = [], 0.0
    for sc in spec["scenes"]:
        img = None if "end" in sc else load_img(sc, base_dir)
        scenes.append((t, t + sc["dur"], sc, img))
        t += sc["dur"]
    total = t
    music = spec.get("music")
    if music and not os.path.isabs(music):
        music = os.path.join(base_dir, music)
    ms = float(spec.get("music_start", 0))  # 곡의 몇 초부터 쓸지 (전주 건너뛰기)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if music:
        cmd += ["-i", music, "-filter_complex",
                f"[1:a]atrim={ms}:{ms + total},asetpts=N/SR/TB,afade=t=in:d=0.3,afade=t=out:st={max(0, total - 1.5)}:d=1.5,"
                f"loudnorm=I={spec.get('music_lufs', -21)}:TP=-3:LRA=11[a]", "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", "44100"]
    else:
        # 무음 트랙: 대표님이 유튜브 앱 '사운드 추가'로 인기곡을 붙일 수 있게 비워 둠
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "128k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-t", f"{total}",
            "-movflags", "+faststart", out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(int(total * FPS)):
        tt = fi / FPS
        a, b, sc, img = next(s for s in scenes if s[0] <= tt < s[1] or s is scenes[-1])
        frame = bg.copy()
        d = ImageDraw.Draw(frame)
        local = tt - a
        dur = b - a
        if img is None:
            yy = 700
            for para in sc["end"].split("\n"):
                for ln in wrap(d, para, F(96, "Black"), W - 140):
                    rich(d, (W / 2, yy), ln, F(96, "Black"), WHITE, JYEL, "m")
                    yy += 128
            if sc.get("sub"):
                rich(d, (W / 2, yy + 40), sc["sub"], F(48, "Bold"), (210, 210, 215), JYEL, "m")
        else:
            area_h = AREA_BOT - AREA_TOP
            card_h = min(area_h, img.height + 20)
            top = AREA_TOP + (area_h - card_h) // 2
            d.rounded_rectangle([40, top, W - 40, top + card_h], 24, fill=(255, 255, 255), outline=JYEL, width=5)
            view_h = card_h - 20
            hold = min(0.8, dur * 0.15)
            p = ease((local - hold) / max(0.1, dur - 2 * hold)) if img.height > view_h else 0
            off = int((img.height - view_h) * p) if img.height > view_h else 0
            piece = img.crop((0, off, img.width, off + min(view_h, img.height)))
            if img.height <= view_h:  # 스크롤이 없는 장면은 천천히 줌인
                z = 1 + 0.05 * ease(local / max(0.1, dur))
                zw, zh = int(piece.width * z), int(piece.height * z)
                big = piece.resize((zw, zh), Image.BILINEAR)
                lx, ly = (zw - piece.width) // 2, (zh - piece.height) // 2
                piece = big.crop((lx, ly, lx + piece.width, ly + piece.height))
            frame.paste(piece, (50, top + 10))
            caps = sc.get("caps", [])
            if caps:
                ci = min(len(caps) - 1, int(local / (dur / len(caps))))
                caption(frame, caps[ci])
        k = ease(local / 0.25)
        if k < 1:
            frame = Image.blend(bg, frame, k)
        ImageDraw.Draw(frame).rectangle([0, 0, int(W * tt / total), 8], fill=JYEL)
        ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    ff.wait()
    return total


if __name__ == "__main__":
    sp = sys.argv[1]
    spec = json.load(open(sp))
    print(sys.argv[2], round(render(spec, sys.argv[2], os.path.dirname(os.path.abspath(sp))), 1), "s")
