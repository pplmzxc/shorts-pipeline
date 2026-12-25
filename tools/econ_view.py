"""경제가읽힌다 화면 엔진 v2 (2026-12-25).

render.py 가 channel "econ" 일 때 씁니다. 예전 spec.json 도 그대로 돌아갑니다.
새로 쓸 수 있는 것
- 첫 장면 `{"type":"hook","kicker","value","dir","sub","items":[..],"lines"}` : 첫 프레임부터 가장 큰 숫자가 보임
- card 에 `"chart": {"points":[..],"labels":["12/17","12/24"]}` (선) 또는 `{"bars":[{"label","value","text"},..]}` (막대, 0부터 시작)
- `{"type":"quote","quote","who","desc","src","lines"}` : 거장의 한마디
"""
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from render import (F, W, H, FPS, tw, wrap, rich, rich_block, ease, econ_bg, econ_header, econ_ticker,
                    NAVY, RED, UP, DOWN, GOLD, WHITE, MUTE)

SOFT = (200, 210, 235)
CAP_BOTTOM = 1580


def dircol(sc):
    return GOLD if sc.get("color") == "gold" else {"up": UP, "down": DOWN}.get(sc.get("dir"), WHITE)


def fit(d, text, sizes, maxw, w="Black"):
    for s in sizes:
        if tw(d, text, F(s, w)) <= maxw:
            return F(s, w)
    return F(sizes[-1], w)


def balance(d, text, font, maxw):
    """\n 이 있으면 그대로, 없으면 마지막 줄에 한 단어만 남지 않게 줄 길이를 고르게."""
    if "\n" in text:
        return [l for part in text.split("\n") for l in wrap(d, part, font, maxw)]
    best = wrap(d, text, font, maxw)
    if len(best) > 1:
        for m in range(int(maxw * .5), int(maxw), 20):
            c = wrap(d, text, font, m)
            if len(c) == len(best):
                return c
    return best


def center(d, xy, text, font, fill, accent=GOLD):
    """실제 글자 모양 기준으로 세로 가운데."""
    t, b = d.textbbox((0, 0), "가나다0", font=font)[1::2]
    rich(d, (xy[0], xy[1] - (t + b) / 2), text, font, fill, accent, "m")


class El:
    """화면 조각 하나. kind: none(처음부터) / punch / up / left / fade"""

    def __init__(self, im, x, y, t0=0.0, kind="fade", dur=0.3, until=None, group=None):
        self.im, self.x, self.y, self.t0, self.kind = im.convert("RGB"), x, y, t0, kind
        self.mask, self.dur, self.until, self.group = im.getchannel("A"), dur, until, group

    def draw(self, frame, t, dy=0):
        if t < self.t0 - 1e-6 or (self.until is not None and t >= self.until - 1e-6):
            return
        k = 1.0 if self.kind == "none" else ease((t - self.t0) / self.dur)
        im, m, x, y = self.im, self.mask, self.x, self.y + dy
        if k < 1:
            if self.kind == "punch":
                z = 1 + getattr(self, "zoom", 0.16) * (1 - k)
                im = im.resize((int(im.width * z), int(im.height * z)), Image.BILINEAR)
                m = m.resize(im.size, Image.BILINEAR)
                x -= (im.width - self.im.width) // 2
                y -= (im.height - self.im.height) // 2
            else:
                if self.kind == "up":
                    y += 50 * (1 - k)
                elif self.kind == "left":
                    x += 120 * (1 - k)
                m = m.point([int(v * k) for v in range(256)])
        frame.paste(im, (int(x), int(y)), m)


def patch(w, h):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


# ---------------------------------------------------------------- 숫자 올라가기
_num = re.compile(r"\d[\d,]*(?:\.\d+)?")


def counted(val, k):
    """값에 숫자가 하나만 있을 때만 움직인다(날짜·범위는 그대로)."""
    ms = _num.findall(val)
    if len(ms) != 1 or k >= 1:
        return val
    s = ms[0]
    dec = len(s.split(".")[1]) if "." in s else 0
    v = float(s.replace(",", ""))
    cur = v * (0.96 + 0.04 * k) if v >= 1000 else v * k
    return val.replace(s, f"{cur:,.{dec}f}" if ("," in s or v < 1000) else f"{cur:.{dec}f}")


class Value(El):
    def __init__(self, text, font, col, cy, t0, dur=0.7, still=False, group=None):
        self.text, self.font, self.col, self.cy = text, font, col, cy
        self.t0, self.dur, self.still, self.group, self.done = t0, dur, still, group, None

    def draw(self, frame, t, dy=0):
        if t < self.t0 - 1e-6:
            return
        k = 1.0 if self.still else ease((t - self.t0) / self.dur)
        center(ImageDraw.Draw(frame), (W / 2, self.cy + dy), counted(self.text, k), self.font, self.col)


# ---------------------------------------------------------------- 차트
class Chart(El):
    def __init__(self, ch, box, col, t0, dur=1.0, group=None):
        self.ch, self.box, self.col, self.t0, self.dur, self.group = ch, box, col, t0, dur, group
        self.done = None

    def draw(self, frame, t, dy=0):
        if t < self.t0:
            return
        k = ease((t - self.t0) / self.dur)
        if k >= 1 and self.done is not None:
            im = self.done
        else:
            im = self.paint(k)
            if k >= 1:
                self.done = im
        frame.paste(im, (int(self.box[0]), int(self.box[1] + dy)), im)

    def paint(self, k):
        w, h = self.box[2] - self.box[0], self.box[3] - self.box[1]
        S = 2
        im, d = patch(w * S, h * S)
        lab = F(30 * S, "Medium")
        if "bars" in self.ch:
            bars = self.ch["bars"]
            mx = max(b["value"] for b in bars) or 1
            slot = w * S / len(bars)
            bw = min(slot * 0.5, 190 * S)
            base, top = h * S - 48 * S, 56 * S
            for i, b in enumerate(bars):
                hot = i == self.ch.get("hot", len(bars) - 1)
                cx = slot * (i + 0.5)
                bh = max(6, (base - top) * b["value"] / mx * k)
                col = (self.col if self.col != WHITE else GOLD) if hot else (74, 92, 140)
                d.rounded_rectangle([cx - bw / 2, base - bh, cx + bw / 2, base], 12 * S, fill=col)
                d.text((cx, base - bh - 8 * S), b.get("text", ""), font=F(40 * S, "Black"),
                       fill=WHITE if hot else SOFT, anchor="ms")
                d.text((cx, h * S - 6 * S), b["label"], font=lab, fill=WHITE if hot else MUTE, anchor="ms")
        else:
            p = self.ch["points"]
            lo, hi = min(p), max(p)
            rng = (hi - lo) or 1
            x0, x1, y0, y1 = 40 * S, w * S - 40 * S, 30 * S, h * S - 62 * S
            pts = [(x0 + (x1 - x0) * i / (len(p) - 1), y1 - (y1 - y0) * (v - lo) / rng) for i, v in enumerate(p)]
            n = (len(pts) - 1) * k
            i = int(n)
            vis = pts[: i + 1]
            if i < len(pts) - 1:
                a, b, f = pts[i], pts[i + 1], n - i
                vis = vis + [(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)]
            col = self.col if self.col != WHITE else GOLD
            if len(vis) > 1:
                d.polygon(vis + [(vis[-1][0], y1 + 14 * S), (vis[0][0], y1 + 14 * S)], fill=col + (46,))
                d.line(vis, fill=col, width=7 * S, joint="curve")
            ex, ey = vis[-1]
            d.ellipse([ex - 13 * S, ey - 13 * S, ex + 13 * S, ey + 13 * S], fill=WHITE)
            d.ellipse([ex - 8 * S, ey - 8 * S, ex + 8 * S, ey + 8 * S], fill=col)
            lb = self.ch.get("labels", [])
            if lb:
                d.text((x0, h * S - 6 * S), lb[0], font=lab, fill=MUTE, anchor="ls")
                d.text((x1, h * S - 6 * S), lb[-1], font=lab, fill=WHITE, anchor="rs")
        return im.resize((w, h), Image.LANCZOS)


# ---------------------------------------------------------------- 장면 만들기
def teaser(items, y, t0, still=False):
    out = []
    for i, it in enumerate(items):
        im, d = patch(W - 120, 92)
        d.rounded_rectangle([0, 0, W - 121, 91], 20, fill=(20, 32, 70, 235))
        d.ellipse([22, 20, 74, 72], fill=RED)
        d.text((48, 46), str(i + 1), font=F(34, "Black"), fill=WHITE, anchor="mm")
        f = fit(d, it, (44, 40, 36), W - 250, "Bold")
        t, b = d.textbbox((0, 0), "가나다0", font=f)[1::2]
        rich(d, (98, 46 - (t + b) / 2), it, f, WHITE, GOLD)
        out.append(El(im, 60, y + i * 106, t0 + 0.12 * i, "none" if still else "left"))
    return out


def build(sc, times):
    """times: [(시작, 끝)] 문장별. 돌려주는 값: (조각들, 묶음 이동 함수)"""
    els, a0 = [], times[0][0]
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    col, shift = dircol(sc), None
    first = a0 < 0.01
    ty = sc["type"]
    if ty == "hook" or ty == "intro":
        if ty == "intro":  # 예전 형식
            sc = {"kicker": sc.get("kicker", "오늘의 경제 뉴스"), "value": sc.get("big", "1분 요약"),
                  "sub": sc.get("note", ""), "items": sc["items"], "lines": sc["lines"]}
            col = GOLD
        kf = F(86, "Black")
        ks = balance(probe, sc["kicker"], kf, W - 140)[:2]
        im, d = patch(W, 112 * len(ks) + 20)
        for i, ln in enumerate(ks):
            rich(d, (W / 2, i * 112), ln, kf, WHITE, GOLD, "m")
        y = 300 if len(ks) == 2 else 350
        els.append(El(im, 0, y, a0, "none" if first else "up"))
        y += im.height
        vf = fit(probe, sc["value"], (250, 220, 190, 160, 130, 110), W - 170)
        im, d = patch(W, 320)
        center(d, (W / 2, 160), sc["value"], vf, col)
        glow = im.filter(ImageFilter.GaussianBlur(26))
        glow.putalpha(glow.getchannel("A").point(lambda v: int(v * .55)))
        glow.alpha_composite(im)
        els.append(El(glow, 0, y, a0, "punch", 0.28))
        els[-1].zoom = 0.07
        y += 330
        if sc.get("sub"):
            sf = F(48, "Bold")
            ls = wrap(probe, sc["sub"], sf, W - 220)[:2]
            im, d = patch(W - 120, 40 + 64 * len(ls))
            d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 24, fill=(150, 20, 40, 240))
            for i, ln in enumerate(ls):
                center(d, (im.width / 2, 20 + 64 * i + 32), ln, sf, WHITE)
            els.append(El(im, 60, y, a0, "none" if first else "up"))
            y += im.height + 40
        if sc.get("chart"):
            els.append(Chart(sc["chart"], (60, y, W - 60, y + 330), col, a0 + 0.1))
            y += 370
        if sc.get("items"):
            els += teaser(sc["items"], max(y, 1050), a0 + 0.8)
    elif ty == "card":
        im, d = patch(W, 140)
        nx = 60
        if sc.get("num"):
            d.ellipse([60, 14, 140, 94], fill=RED)
            d.text((100, 54), str(sc["num"]), font=F(52, "Black"), fill=WHITE, anchor="mm")
            nx = 165
        tf = fit(probe, sc["title"], (68, 62, 56, 50), W - nx - 50)
        t, b = d.textbbox((0, 0), "가나다0", font=tf)[1::2]
        rich(d, (nx, 54 - (t + b) / 2), sc["title"], tf, WHITE, GOLD)
        d.text((W - 60, 104), sc.get("src", ""), font=F(28, "Regular"), fill=MUTE, anchor="ra")
        els.append(El(im, 0, 256, a0, "left"))
        # 값 카드
        chart = sc.get("chart")
        rows = [(sc["label"], 46, "Medium", SOFT, 74)]
        y = 26
        top = 424
        ly = {"label": y + 36}
        y += 74
        ly["value"] = y + 96
        y += 192
        if sc.get("delta"):
            ly["delta"] = y + 44
            y += 86
        if sc.get("sub"):
            ly["sub"] = y + 26
            y += 58
        cy0 = y + 4
        if chart:
            y += 262
        y += 26
        im, d = patch(W - 140, y)
        d.rounded_rectangle([2, 2, im.width - 3, y - 3], 36, fill=(16, 28, 64, 255), outline=(90, 120, 200), width=4)
        cx = im.width / 2
        center(d, (cx, ly["label"]), sc["label"], fit(probe, sc["label"], (46, 42, 38), W - 220, "Medium"), SOFT)
        if "delta" in ly:
            center(d, (cx, ly["delta"]), sc["delta"], fit(probe, sc["delta"], (60, 54, 48, 42), W - 220), col)
        if "sub" in ly:
            center(d, (cx, ly["sub"]), sc["sub"], fit(probe, sc["sub"], (36, 32), W - 200, "Medium"), SOFT)
        els.append(El(im, 70, top, a0 + 0.05, "up", group="card"))
        vf = fit(probe, sc["value"], (168, 150, 132, 112, 96, 80), W - 220)
        els.append(Value(sc["value"], vf, col, top + ly["value"], a0 + 0.12, group="card"))
        if chart:
            els.append(Chart(chart, (100, top + cy0, W - 100, top + cy0 + 252), col, a0 + 0.35, group="card"))
        # 근거 줄: 말하는 순서대로 등장
        bl = sc.get("bullets", [])
        if chart and sc.get("wallet") and len(bl) > 2:
            print(f"!! '{sc['title']}': 차트+지갑 줄이 있으면 근거는 2개까지. 3번째부터 뺌")
            bl = bl[:2]
        n = len(sc["lines"])
        when = []
        for i in range(len(bl)):
            li = next((j for j in range(n) if sc["lines"][j].get("show", j + 1) - 1 > i), n - 1) \
                if sc.get("reveal", True) else 0
            when.append(times[li][0] + 0.35 * sum(1 for w in when if abs(w - times[li][0]) < 1.2))
        yb = top + y + 26
        hb = 104 if chart else 116
        bf_sizes = (44, 40, 37, 34)
        for i, b_ in enumerate(bl):
            f = fit(probe, b_, bf_sizes, W - 220, "Bold")
            im, d = patch(W - 140, hb)
            d.rounded_rectangle([0, 0, im.width - 1, hb - 1], 20, fill=(22, 36, 80, 255))
            d.rectangle([0, 14, 11, hb - 15], fill=RED)
            ls = wrap(d, b_, f, W - 215)[:2]
            t, b = d.textbbox((0, 0), "가나다0", font=f)[1::2]
            lh = 44
            for j, ln in enumerate(ls):
                my = hb / 2 + (j - (len(ls) - 1) / 2) * lh
                rich(d, (38, my - (t + b) / 2), ln, f, WHITE, GOLD)
            els.append(El(im, 70, yb, when[i], "left"))
            yb += hb + 14
        if sc.get("wallet"):
            wf = F(38, "Bold")
            ls = wrap(probe, sc["wallet"], wf, W - 220)[:2]
            im, d = patch(W - 140, 70 + 52 * len(ls))
            d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 20, fill=(84, 62, 10, 255))
            d.text((38, 12), sc.get("wallet_label", "내 지갑엔?"), font=F(32, "Black"), fill=GOLD)
            for j, ln in enumerate(ls):
                rich(d, (38, 52 + 52 * j - 4), ln, wf, WHITE, GOLD)
            tw_ = times[-1][0] + (0.9 if len(times) > 1 else 0.6)
            els.append(El(im, 70, yb, tw_, "up"))
            yb += im.height
        sc["_bottom"] = yb
        # 근거가 나오기 전에는 값 카드를 화면 가운데로 내려 빈 화면을 줄인다
        t_b = min(when) if when else 1e9
        D = max(0, min(230, (1430 - top - y) // 2))
        if t_b - a0 > 0.8:
            shift = lambda t: D * (1 - ease((t - t_b + 0.15) / 0.45))
    elif ty == "quote":
        im, d = patch(W, 200)
        d.text((W / 2, 0), "“", font=F(300, "Black"), fill=GOLD, anchor="ma")
        els.append(El(im, 0, 330, a0, "punch"))
        qf = next((F(s, "Black") for s in (88, 80, 72, 64) if len(wrap(probe, sc["quote"], F(s, "Black"), W - 160)) <= 5),
                  F(58, "Black"))
        ls = balance(probe, sc["quote"], qf, W - 160)
        lh = int(qf.size * 1.42)
        im, d = patch(W, lh * len(ls) + 20)
        for i, ln in enumerate(ls):
            rich(d, (W / 2, i * lh), ln, qf, WHITE, GOLD, "m")
        els.append(El(im, 0, 560, a0 + 0.1, "up"))
        y = 560 + im.height + 40
        im, d = patch(W, 200)
        d.rectangle([W / 2 - 40, 0, W / 2 + 40, 6], fill=RED)
        center(d, (W / 2, 56), sc["who"], F(56, "Black"), WHITE)
        if sc.get("desc"):
            center(d, (W / 2, 118), sc["desc"], F(38, "Medium"), SOFT)
        if sc.get("src"):
            center(d, (W / 2, 168), sc["src"], F(28, "Regular"), MUTE)
        els.append(El(im, 0, y, a0 + 0.35, "fade"))
    elif ty == "outro":
        bf = fit(probe, sc.get("big", "내일 또 만나요"), (120, 104, 90, 78), W - 120)
        im, d = patch(W, 480)
        center(d, (W / 2, 50), sc.get("kicker", "오늘 영상은"), F(64, "Bold"), WHITE)
        center(d, (W / 2, 180), "{" + sc.get("big", "발표된 수치") + "}", bf, WHITE)
        d.rounded_rectangle([300, 290, W - 300, 364], 35, fill=RED)
        center(d, (W / 2, 327), sc.get("note", "투자 권유 아님"), F(38, "Bold"), WHITE)
        if sc.get("sub"):
            center(d, (W / 2, 430), sc["sub"], F(44, "Medium"), SOFT)
        els.append(El(im, 0, 600, a0, "up"))
    # 자막
    for ln, (a, b) in zip(sc["lines"], times):
        cf = F(56, "Black")
        ls = wrap(probe, ln["cap"], cf, W - 170)
        if len(ls) > 1:
            cf = F(52, "Black")
            ls = wrap(probe, ln["cap"], cf, W - 170)
        h = 36 + 74 * len(ls)
        im, d = patch(W - 100, h)
        d.rounded_rectangle([0, 0, im.width - 1, h - 1], 24, fill=(0, 0, 0, 215))
        for i, l_ in enumerate(ls):
            center(d, (im.width / 2, 18 + 74 * i + 37), l_, cf, WHITE)
        els.append(El(im, 50, CAP_BOTTOM - h, a, "none" if a < 0.01 else "up", 0.14, until=b))
    return els, shift


def tinted(bg, sc):
    """방향에 따라 은은한 빨강/파랑 빛."""
    c = {"up": (120, 20, 44), "down": (20, 60, 150)}.get(sc.get("dir"))
    if not c:
        return bg
    m = Image.new("L", (bg.width // 8, H // 8), 0)
    ImageDraw.Draw(m).ellipse([m.width // 2 - 95, 40, m.width // 2 + 95, 150], fill=120)
    m = m.filter(ImageFilter.GaussianBlur(26)).resize(bg.size, Image.BILINEAR)
    out = bg.copy()
    out.paste(Image.new("RGB", bg.size, c), (0, 0), m)
    return out


def frames(spec, timeline, total, only=None):
    """완성 프레임(RGB)을 차례로 내보낸다. only=[초..] 이면 그 시점만."""
    base, strip = econ_bg(), econ_ticker(spec)
    head, d = patch(W, 240)
    econ_header(d, spec)
    hm = head.getchannel("A")
    hr = head.convert("RGB")
    by = {}
    for si, li, a, b in timeline:
        by.setdefault(si, []).append((a, b))
    starts = [by[i][0][0] for i in sorted(by)]
    cur = -1
    ts = only if only is not None else (i / FPS for i in range(int(total * FPS)))
    for t in ts:
        si = max(i for i, s in enumerate(starts) if t >= s - 1e-6)
        if si != cur:
            cur = si
            sc = spec["scenes"][si]
            last = by[si][:-1] + [(by[si][-1][0], starts[si + 1] if si + 1 < len(starts) else 1e9)]
            els, shift = build(sc, last)
            bg = tinted(base, sc)
            if sc.get("_bottom", 0) > CAP_BOTTOM - 100:
                print(f"!! 장면 {si}: 내용이 자막 자리까지 내려옴({sc['_bottom']}). bullets/wallet 을 줄이세요")
        off = int(300 * t / total)
        fr = bg.crop((off, 0, off + W, H))
        fr.paste(hr, (0, 0), hm)
        dy = shift(t) if shift else 0
        for e in els:
            e.draw(fr, t, dy if e.group == "card" else 0)
        ImageDraw.Draw(fr).rectangle([0, 0, int(W * t / total), 10], fill=RED)
        so = int(t * 160) % strip.unit
        fr.paste(strip.crop((so, 0, so + W, 70)), (0, 1700))
        yield fr
