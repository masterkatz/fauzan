"""'Life layer' effects for the cartoon explainers: blinks, tears, gas, chops...

Every effect is plain DOM + GSAP tweens placed at absolute times on the root
timeline (deterministic, seek-safe). Overlays live inside each scene's `.kb`
wrapper so they ride along with the Ken Burns move.

Config (per scene, keyed by scene number as a string):
  {"type": "blink",   "eyes": [[x, y], ...], "size": [w, h]?, "period": 3.0}
  {"type": "tears",   "at": [[x, y], ...], "every": 0.45, "sniff": true}
  {"type": "gas",     "at": [x, y], "dir": [dx, dy], "color": "#c8d45a", "every": 0.3}
  {"type": "steam",   "at": [x, y]}
  {"type": "spray",   "at": [x, y], "dir": [dx, dy]}
  {"type": "drops",   "at": [[x, y], ...], "color": "#7cc7ef"}
  {"type": "shards",  "at": [x, y]}
  {"type": "chop",    "at": [x, y], "every": 0.5}
  {"type": "sparkle", "at": [[x, y], ...]}
  {"type": "ping",    "at": [x, y], "color": "#e8443a"}
  {"type": "shake",   "amp": 4, "every": 0.16, "axis": "y"}
x / y are fractions of the source image (0..1).
"""
import math

import numpy as np
from PIL import Image

FRAME_W, FRAME_H = 1080, 1920


def _f(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


class SceneMap:
    """Maps source-image fractions to frame pixels for object-fit: cover."""

    def __init__(self, img_path):
        im = Image.open(img_path).convert("RGB")
        self.arr = np.asarray(im).astype(np.int16)
        self.h, self.w = self.arr.shape[:2]
        self.scale = max(FRAME_W / self.w, FRAME_H / self.h)
        self.dw, self.dh = self.w * self.scale, self.h * self.scale
        self.ox, self.oy = (self.dw - FRAME_W) / 2, (self.dh - FRAME_H) / 2

    def px(self, fx, fy):
        return fx * self.dw - self.ox, fy * self.dh - self.oy

    def find_eye(self, fx, fy):
        """Darkest roundish blob near (fx, fy); returns bbox in source px."""
        cx, cy = int(fx * self.w), int(fy * self.h)
        rx, ry = int(0.04 * self.w), int(0.025 * self.h)
        x0, y0 = max(0, cx - rx), max(0, cy - ry)
        win = self.arr[y0:cy + ry, x0:cx + rx].mean(axis=2)
        mask = win < 80
        seen = np.zeros_like(mask)
        best = None
        H, W = mask.shape
        for sy in range(H):
            for sx in range(W):
                if not mask[sy, sx] or seen[sy, sx]:
                    continue
                stack, pts = [(sy, sx)], []
                seen[sy, sx] = True
                while stack:
                    y, x = stack.pop()
                    pts.append((y, x))
                    for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                        if 0 <= ny < H and 0 <= nx < W and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
                if len(pts) < 8:
                    continue
                ys, xs = zip(*pts)
                bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
                if bw > rx * 1.6 or bh > ry * 1.6 or max(bw, bh) / min(bw, bh) > 3:
                    continue  # outline / hair / brow stroke, not a pupil
                my, mx = sum(ys) / len(ys), sum(xs) / len(xs)
                d = math.hypot(mx + x0 - cx, my + y0 - cy)
                if best is None or d < best[0]:
                    best = (d, min(xs) + x0, min(ys) + y0, max(xs) + x0, max(ys) + y0)
        if best is None:
            return None
        return best[1:]

    def skin_above(self, bx0, by0, bx1, by1):
        h = by1 - by0 + 1
        band = self.arr[max(0, by0 - int(h * 1.6)):max(1, by0 - int(h * 0.5)), bx0:bx1 + 1]
        band = band.reshape(-1, 3)
        band = band[band.mean(axis=1) > 90]
        if len(band) == 0:
            return "#d9a06a"
        r, g, b = np.median(band, axis=0).astype(int)
        return f"#{r:02x}{g:02x}{b:02x}"


class FxBuilder:
    def __init__(self, sid, scene_no, start, end, img_path):
        self.sid, self.n, self.start, self.end = sid, scene_no, start, end
        self.m = SceneMap(img_path)
        self.html, self.js, self.sfx = [], [], []
        self.k = 0
        self.rng = np.random.default_rng(1000 + scene_no)

    def _id(self, tag):
        self.k += 1
        return f"{self.sid}-{tag}{self.k}"

    def _div(self, did, cls, x, y, w, h, extra=""):
        self.html.append(
            f'<div id="{did}" class="fx {cls}" style="left:{x - w / 2:.1f}px;top:{y - h / 2:.1f}px;'
            f'width:{w:.1f}px;height:{h:.1f}px;{extra}"></div>'
        )

    def times(self, first, every, tail=0.25):
        t, out = self.start + first, []
        while t < self.end - tail:
            out.append(round(t, 3))
            t += every
        return out

    # ------------------------------------------------------------- effects
    def blink(self, eyes, size=None, period=3.0, lash="#3a2418", skin=None):
        for i, (fx, fy) in enumerate(eyes):
            if size:
                sw, sh = size
                bx0, by0 = (fx - sw / 2) * self.m.w, (fy - sh / 2) * self.m.h
                bx1, by1 = (fx + sw / 2) * self.m.w, (fy + sh / 2) * self.m.h
                pad = 1.08
            else:
                bb = self.m.find_eye(fx, fy)
                if bb is None:
                    print(f"  ! S{self.n:02d}: no eye found near {fx},{fy}; skipped")
                    continue
                bx0, by0, bx1, by1 = bb
                pad = 1.9
            lid_color = skin or self.m.skin_above(int(bx0), int(by0), int(bx1), int(by1))
            cx, cy = self.m.px((bx0 + bx1) / 2 / self.m.w, (by0 + by1) / 2 / self.m.h)
            w = (bx1 - bx0 + 1) * self.m.scale * pad
            h = (by1 - by0 + 1) * self.m.scale * pad
            w, h = max(w, 26), max(h, 22)
            lid = self._id("lid")
            lw = max(3, round(h * 0.12))
            self._div(lid, "lid", cx, cy, w, h,
                      f"background:{lid_color};border-bottom:{lw}px solid {lash};")
            self.js.append(f'tl.set("#{lid}", {{scaleY: 0}}, 0);')
            phase = 0.55  # all eyes of one face close together
            for t in self.times(phase, period, tail=0.3):
                self.js.append(f'tl.fromTo("#{lid}", {{scaleY: 0}}, {{scaleY: 1, duration: 0.06, ease: "none", immediateRender: false}}, {_f(t)});')
                self.js.append(f'tl.to("#{lid}", {{scaleY: 0, duration: 0.09, ease: "none"}}, {_f(t + 0.1)});')

    def _particles(self, origins, cls, size, dir_, dist, dur, every, spread, ease,
                   s0=0.6, s1=1.4, peak=0.9, rot=0, first=0.15, extra=""):
        ts = self.times(first, every, tail=0.1)
        if not ts:
            return []
        pool = max(1, math.ceil(dur / every) + 1)
        ids = []
        for p in range(pool):
            ox, oy = origins[p % len(origins)]
            x, y = self.m.px(ox, oy)
            did = self._id("p")
            self._div(did, cls, x, y, size, size, f"opacity:0;{extra}")
            ids.append(did)
        dx, dy = dir_
        L = math.hypot(dx, dy) or 1
        dx, dy = dx / L, dy / L
        for j, t in enumerate(ts):
            did = ids[j % pool]
            jitter = (self.rng.random() - 0.5) * spread
            ex = dx * dist + (-dy) * jitter
            ey = dy * dist + dx * jitter
            r = (self.rng.random() - 0.5) * rot
            d = dur * (0.85 + 0.3 * self.rng.random())
            d = min(d, max(0.2, self.end - t - 0.02))
            self.js.append(
                f'tl.fromTo("#{did}", {{x: 0, y: 0, scale: {s0}, rotation: 0, opacity: 0}}, '
                f'{{x: {ex:.0f}, y: {ey:.0f}, scale: {s1}, rotation: {r:.0f}, duration: {_f(d)}, ease: "{ease}", immediateRender: false}}, {_f(t)});'
            )
            self.js.append(
                f'tl.fromTo("#{did}", {{opacity: 0}}, {{opacity: {peak}, duration: {_f(d * 0.25)}, ease: "none", immediateRender: false}}, {_f(t)});'
            )
            self.js.append(
                f'tl.to("#{did}", {{opacity: 0, duration: {_f(d * 0.4)}, ease: "none"}}, {_f(t + d * 0.6)});'
            )
        return ts

    def tears(self, at, every=0.45, sniff=True):
        self._particles(at, "tear", 26, (0, 1), 150, 0.75, every, 14, "power2.in",
                        s0=0.7, s1=1.0, peak=0.95)
        if sniff:
            for t in self.times(0.9, 1.7, tail=0.4):
                self.sfx.append(("sniff", t))

    def gas(self, at, dir=(0, -1), color="#c8d45a", every=0.3):
        self._particles([at], "puff", 90, dir, 380, 1.8, every, 160, "sine.out",
                        s0=0.4, s1=2.0, peak=0.72,
                        extra=f"background:radial-gradient(circle, {color} 0%, {color}cc 35%, {color}00 70%);")
        self.sfx.append(("hiss", self.start + 0.1))

    def steam(self, at):
        self._particles(at if isinstance(at[0], list) else [at], "puff", 70, (0, -1), 260, 1.6, 0.35, 80,
                        "sine.out", s0=0.4, s1=1.8, peak=0.5,
                        extra="background:radial-gradient(circle, #ffffff 0%, #ffffffbb 35%, #ffffff00 70%);")
        self.sfx.append(("hiss", self.start + 0.2))

    def spray(self, at, dir=(1, 0)):
        self._particles([at], "drop", 18, dir, 330, 0.5, 0.08, 70, "power1.out", s0=1, s1=0.6, peak=1)
        self.sfx.append(("spray", self.start + 0.15))

    def drops(self, at, color="#7cc7ef"):
        ts = self._particles(at, "tear", 22, (0, 1), 220, 0.8, 0.5, 10, "power2.in", s0=0.8, s1=1,
                             peak=0.95, extra=f"background:{color};")
        for t in ts[:6:2]:
            self.sfx.append(("plip", t + 0.6))

    def shards(self, at):
        self._particles([at], "shard", 26, (0.5, -1), 300, 0.7, 0.12, 380, "power2.out",
                        s0=1, s1=0.5, peak=1, rot=540)
        for t in self.times(0.15, 0.6, tail=0.4):
            self.sfx.append(("crackle", t))

    def chop(self, at, every=0.5):
        x, y = self.m.px(*at)
        img = f"#{self.sid}-img"
        lines = []
        for j in range(3):
            lid = self._id("slash")
            ang = -35 + j * 22
            self.html.append(
                f'<div id="{lid}" class="fx slash" style="left:{x - 60 + j * 34:.0f}px;top:{y - 90 + j * 10:.0f}px;'
                f'transform-origin:50% 100%;rotate:{ang}deg;opacity:0;"></div>'
            )
            lines.append(lid)
        for t in self.times(0.3, every, tail=0.2):
            self.js.append(f'tl.fromTo("{img}", {{y: 0}}, {{y: 7, duration: 0.04, yoyo: true, repeat: 1, ease: "power1.out", immediateRender: false}}, {_f(t)});')
            for lid in lines:
                self.js.append(f'tl.fromTo("#{lid}", {{opacity: 1, scaleY: 0.4}}, {{opacity: 0, scaleY: 1.2, duration: 0.22, ease: "power2.out", immediateRender: false}}, {_f(t)});')
            self.sfx.append(("chop", t))

    def sparkle(self, at):
        for i, pt in enumerate(at):
            x, y = self.m.px(*pt)
            sid = self._id("spk")
            self._div(sid, "spark", x, y, 54, 54, "opacity:0;")
            for t in self.times(0.25 + i * 0.37, 1.3, tail=0.3):
                self.js.append(f'tl.fromTo("#{sid}", {{scale: 0, rotation: 0, opacity: 1}}, {{scale: 1.1, rotation: 90, opacity: 1, duration: 0.28, ease: "back.out(2)", immediateRender: false}}, {_f(t)});')
                self.js.append(f'tl.to("#{sid}", {{scale: 0, opacity: 0, duration: 0.25, ease: "power1.in"}}, {_f(t + 0.32)});')
        self.sfx.append(("twinkle", self.start + 0.3))

    def ping(self, at, color="#e8443a"):
        x, y = self.m.px(*at)
        rid = self._id("ring")
        self._div(rid, "ring", x, y, 170, 170, f"border-color:{color};opacity:0;")
        for t in self.times(0.3, 1.0, tail=0.3):
            self.js.append(f'tl.fromTo("#{rid}", {{scale: 0.35, opacity: 1}}, {{scale: 1.5, opacity: 0, duration: 0.8, ease: "power2.out", immediateRender: false}}, {_f(t)});')
        self.sfx.append(("boop", self.start + 0.3))

    def shake(self, amp=4, every=0.16, axis="y"):
        img = f"#{self.sid}-img"
        for t in self.times(0.1, every, tail=0.15):
            self.js.append(f'tl.fromTo("{img}", {{{axis}: 0}}, {{{axis}: {amp}, duration: {_f(every / 2)}, yoyo: true, repeat: 1, ease: "sine.inOut", immediateRender: false}}, {_f(t)});')


FX_CSS = """
      .fx { position: absolute; pointer-events: none; }
      .lid { border-radius: 50% 50% 46% 46%; transform-origin: 50% 0%; }
      .tear { background: #7cc7ef; border: 3px solid #2a5d7a;
              border-radius: 50% 50% 50% 50% / 62% 62% 38% 38%; }
      .drop { background: #8fd3f7; border-radius: 50%; }
      .puff { border-radius: 50%; }
      .shard { background: #c9814f; border: 3px solid #3a2418;
               clip-path: polygon(10% 0, 100% 30%, 70% 100%, 0 70%); }
      .slash { width: 10px; height: 110px; border-radius: 6px;
               background: linear-gradient(#ffffff00, #ffffff 40%, #ffffff); }
      .spark { background: #fff6b0;
               clip-path: polygon(50% 0, 61% 39%, 100% 50%, 61% 61%, 50% 100%, 39% 61%, 0 50%, 39% 39%); }
      .ring { border: 10px solid #e8443a; border-radius: 50%; box-sizing: border-box; }
"""


def build_scene_fx(sid, scene_no, start, end, img_path, effects):
    b = FxBuilder(sid, scene_no, start, end, img_path)
    for e in effects:
        e = dict(e)
        kind = e.pop("type")
        getattr(b, kind)(**e)
    return b.html, b.js, b.sfx
