#!/usr/bin/env python3
"""Shared builder for the cartoon-explainer videos.

Usage : python3 shared/explainer_build.py <project_dir>
Reads : <project>/config.json, <project>/assets/words.json (ElevenLabs Scribe),
        <project>/assets/scenes/sNN.png, <project>/assets/bgm.mp3 (optional)
Writes: <project>/index.html, <project>/assets/sfx.wav
"""
import json
import re
import sys
import wave
from html import escape
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fx import FX_CSS, build_scene_fx  # noqa: E402

ROOT = Path(sys.argv[1]).resolve()
CFG = json.loads((ROOT / "config.json").read_text())
WORDS = json.loads((ROOT / "assets/words.json").read_text())["words"]
WORDS = [w for w in WORDS if w.get("type", "word") == "word"]
TOTAL = float(CFG["total"])

# start of each scene = start time of its first spoken word (minus a hair)
SCENE_FIRST_WORD = CFG["scene_first_words"]
scene_starts = [0.0] + [round(WORDS[i]["start"] - 0.1, 2) for i in SCENE_FIRST_WORD[1:]]
SCENES = []
for n, st in enumerate(scene_starts):
    en = scene_starts[n + 1] if n + 1 < len(scene_starts) else TOTAL
    SCENES.append({"img": f"assets/scenes/s{n + 1:02d}.png", "start": st, "end": en})

# stickers: [text, time, style, scene index, sfx]
STICKERS = [tuple(s) for s in CFG["stickers"]]
KEYWORDS = set(CFG["keywords"])
FOLLOW_AT = float(CFG["follow_at"])
SHAKE = CFG.get("shake")  # [scene_number, time]
HAS_BGM = (ROOT / "assets/bgm.mp3").exists()

# ---------------------------------------------------------------- life layer (fx)
FX = CFG.get("fx", {})
for i, sc in enumerate(SCENES):
    sid = f"sc{i + 1:02d}"
    h, j, s_ = build_scene_fx(sid, i + 1, sc["start"], sc["end"], ROOT / sc["img"], FX.get(str(i + 1), []))
    sc["fx_html"], sc["fx_js"], sc["fx_sfx"] = h, j, s_


def norm(t):
    return re.sub(r"[^\w-]", "", t.lower())


# ---------------------------------------------------------------- caption chunks
chunks, cur = [], []
for i, w in enumerate(WORDS):
    cur.append(w)
    ends_phrase = bool(re.search(r"[,.?!]$", w["text"]))
    if ends_phrase or len(cur) == 3:
        chunks.append(cur)
        cur = []
if cur:
    chunks.append(cur)

caps = []
for i, ch in enumerate(chunks):
    st = ch[0]["start"]
    nxt = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else None
    last_end = ch[-1]["end"]
    en = nxt if (nxt is not None and nxt - last_end < 0.6) else last_end + 0.3
    en = min(en, TOTAL)
    caps.append({"start": round(st, 3), "end": round(en, 3), "words": ch})

# ---------------------------------------------------------------- SFX synthesis
SR = 44100
rng = np.random.default_rng(7)  # seeded: deterministic build


def env_exp(n, k):
    return np.exp(-k * np.arange(n) / SR)


def whoosh(d=0.42):
    n = int(SR * d)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    # smooth noise (moving average) whose window shrinks -> rising pitch feel
    out = np.zeros(n)
    acc = 0.0
    for j in range(n):
        a = 0.02 + 0.25 * (j / n)
        acc += a * (noise[j] - acc)
        out[j] = acc
    shape = np.sin(np.pi * t / d) ** 2
    return out * shape * 1.6


def pop(d=0.12):
    n = int(SR * d)
    t = np.arange(n) / SR
    f = 380 + 1500 * t / d
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * env_exp(n, 38) * 0.7


def ding(d=0.8):
    n = int(SR * d)
    t = np.arange(n) / SR
    s = 0.6 * np.sin(2 * np.pi * 1318.5 * t) + 0.4 * np.sin(2 * np.pi * 1975.5 * t)
    return s * env_exp(n, 6) * 0.45


def buzz(d=0.38):
    n = int(SR * d)
    t = np.arange(n) / SR
    s = np.sign(np.sin(2 * np.pi * 140 * t)) * 0.5 + np.sign(np.sin(2 * np.pi * 147 * t)) * 0.5
    a = np.minimum(1, t / 0.01) * np.minimum(1, (d - t) / 0.08)
    return s * a * 0.22


def noise_band(n, a):
    """one-pole smoothed noise; a in (0,1], smaller = darker"""
    x = rng.standard_normal(n)
    out = np.empty(n)
    acc = 0.0
    for j in range(n):
        acc += a * (x[j] - acc)
        out[j] = acc
    return out


def chop(d=0.16):
    n = int(SR * d)
    t = np.arange(n) / SR
    thump = np.sin(2 * np.pi * (180 - 400 * t) * t) * env_exp(n, 30)
    click = rng.standard_normal(n) * env_exp(n, 160) * 0.6
    return (thump * 0.8 + click) * 0.6


def sniff(d=0.32):
    n = int(SR * d)
    t = np.arange(n) / SR
    s = noise_band(n, 0.35) - noise_band(n, 0.05)
    return s * np.sin(np.pi * t / d) ** 1.5 * 0.9


def hiss(d=1.1):
    n = int(SR * d)
    t = np.arange(n) / SR
    s = rng.standard_normal(n) - noise_band(n, 0.2)
    return s * np.sin(np.pi * t / d) ** 2 * 0.12


def spray(d=0.6):
    return hiss(d) * 1.4


def twinkle():
    out = np.zeros(int(SR * 0.5))
    for k, fr in enumerate((2093, 2637, 3136)):
        n = int(SR * 0.25)
        t = np.arange(n) / SR
        i = int(SR * 0.07 * k)
        out[i:i + n] += np.sin(2 * np.pi * fr * t) * env_exp(n, 18) * 0.18
    return out


def boop(d=0.18):
    n = int(SR * d)
    t = np.arange(n) / SR
    ph = 2 * np.pi * np.cumsum(660 - 900 * t) / SR
    return np.sin(ph) * env_exp(n, 14) * 0.35


def plip(d=0.08):
    n = int(SR * d)
    t = np.arange(n) / SR
    ph = 2 * np.pi * np.cumsum(1500 - 9000 * t) / SR
    return np.sin(ph) * env_exp(n, 45) * 0.3


def crackle(d=0.25):
    n = int(SR * d)
    out = np.zeros(n)
    for k in range(5):
        i = int(rng.random() * (n - 800))
        out[i:i + 800] += rng.standard_normal(800) * env_exp(800, 400) * 0.35
    return out


FX_SOUNDS = {"chop": chop, "sniff": sniff, "hiss": hiss, "spray": spray, "twinkle": twinkle,
             "boop": boop, "plip": plip, "crackle": crackle}

track = np.zeros(int(SR * TOTAL) + SR)


def place(sig, at):
    i = int(at * SR)
    track[i:i + len(sig)] += sig[: len(track) - i]


for sc in SCENES[1:]:
    place(whoosh(), max(0, sc["start"] - 0.18))
place(pop(), 0.15)
for text, at, style, si, sfx in STICKERS:
    place({"pop": pop, "ding": ding, "buzz": buzz}[sfx](), at)
place(pop(), FOLLOW_AT)  # follow button
for sc in SCENES:
    for kind, at in sc["fx_sfx"]:
        place(FX_SOUNDS[kind](), at)
peak = np.max(np.abs(track)) or 1
track = (track / peak * 0.85 * 32767).astype(np.int16)
with wave.open(str(ROOT / "assets/sfx.wav"), "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(SR)
    wf.writeframes(track.tobytes())

# ---------------------------------------------------------------- HTML
def f(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


scene_html, cap_html, stk_html = [], [], []
js = []

for i, sc in enumerate(SCENES):
    dur = sc["end"] - sc["start"]
    sid = f"sc{i + 1:02d}"
    scene_html.append(
        f'      <section id="{sid}" class="clip scene" data-start="{f(sc["start"])}" '
        f'data-duration="{f(dur)}" data-track-index="1">\n'
        f'        <div id="{sid}-kb" class="kb"><img id="{sid}-img" src="{sc["img"]}" alt="" />'
        + "".join(sc["fx_html"]) + "</div>\n"
        f"      </section>"
    )
    js.extend(sc["fx_js"])
    drift = 28 if i % 2 == 0 else -28
    js.append(
        f'tl.fromTo("#{sid}-kb", {{scale: 1.14, x: 0}}, {{scale: 1.02, duration: 0.38, ease: "power3.out"}}, {f(sc["start"])});'
    )
    js.append(
        f'tl.to("#{sid}-kb", {{scale: 1.09, x: {drift}, duration: {f(max(0.1, dur - 0.38))}, ease: "none"}}, {f(sc["start"] + 0.38)});'
    )

# shake on SALAH!
if SHAKE:
    sk = f"#sc{SHAKE[0]:02d}-kb"
    js.append(f'tl.fromTo("{sk}", {{rotation: 0}}, {{rotation: 1.6, duration: 0.05, yoyo: true, repeat: 7, ease: "none"}}, {f(SHAKE[1])});')
    js.append(f'tl.set("{sk}", {{rotation: 0}}, {f(SHAKE[1] + 0.46)});')

for i, c in enumerate(caps):
    cid = f"cap{i:03d}"
    words = []
    for j, w in enumerate(c["words"]):
        cls = "w kw" if norm(w["text"]) in KEYWORDS else "w"
        words.append(f'<span id="{cid}-w{j}" class="{cls}">{escape(w["text"])}</span>')
    cap_html.append(
        f'      <div id="{cid}" class="clip cap" data-start="{f(c["start"])}" '
        f'data-duration="{f(c["end"] - c["start"])}" data-track-index="3">'
        f'<div id="{cid}-in" class="cap-in">{" ".join(words)}</div></div>'
    )
    js.append(
        f'tl.fromTo("#{cid}-in", {{scale: 0.7, y: 24, opacity: 0}}, {{scale: 1, y: 0, opacity: 1, duration: 0.16, ease: "back.out(2.4)"}}, {f(c["start"])});'
    )
    for j, w in enumerate(c["words"]):
        js.append(
            f'tl.fromTo("#{cid}-w{j}", {{scale: 1}}, {{scale: 1.14, duration: 0.09, yoyo: true, repeat: 1, ease: "power1.out"}}, {f(w["start"])});'
        )

for i, (text, at, style, si, sfx) in enumerate(STICKERS):
    kid = f"stk{i:02d}"
    end = SCENES[si]["end"]
    rot = -4 if i % 2 == 0 else 3
    stk_html.append(
        f'      <div id="{kid}" class="clip stk" data-start="{f(at)}" data-duration="{f(end - at)}" data-track-index="4">'
        f'<div id="{kid}-in" class="stk-in {style}">{escape(text)}</div></div>'
    )
    js.append(
        f'tl.fromTo("#{kid}-in", {{scale: 0, rotation: {rot * 3}}}, {{scale: 1, rotation: {rot}, duration: 0.32, ease: "back.out(2.2)"}}, {f(at)});'
    )

# hook banner + follow button
js.append('tl.fromTo("#hook-in", {scale: 0, rotation: -10}, {scale: 1, rotation: -3, duration: 0.4, ease: "back.out(2)"}, 0.15);')
js.append('tl.to("#hook-in", {scale: 1.05, duration: 0.5, yoyo: true, repeat: 5, ease: "sine.inOut"}, 0.6);')
js.append('tl.fromTo("#follow-in", {scale: 0, y: 60}, {scale: 1, y: 0, duration: 0.4, ease: "back.out(2.5)"}, ' + f(FOLLOW_AT) + ');')
js.append('tl.to("#follow-in", {scale: 1.08, duration: 0.35, yoyo: true, repeat: 3, ease: "sine.inOut"}, ' + f(FOLLOW_AT + 0.5) + ');')
js.append('tl.fromTo("#mascot-wave", {opacity: 0}, {opacity: 0, duration: 0.01}, 0);')

BGM_TAG = (
    f'\n      <audio id="bgm" src="assets/bgm.mp3" data-start="0" data-duration="{f(TOTAL)}" '
    f'data-track-index="12" data-volume="{CFG.get("bgm_volume", 0.16)}"></audio>'
    if HAS_BGM else ""
)

html = f"""<!doctype html>
<html lang="ms" data-resolution="portrait">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1080, height=1920" />
    <title>{escape(CFG['title'])}</title>
    <script src="assets/vendor/gsap.min.js"></script>
    <style>
      @font-face {{
        font-family: "Baloo 2";
        src: url("assets/fonts/baloo-2-latin-800-normal.woff2") format("woff2");
        font-weight: 800;
        font-style: normal;
      }}
      :root {{
        --ground: #f6efdc;
        --ink: #ffffff;
        --stroke: #1d1a17;
        --key: #ffd21f;
        --font-display: "Baloo 2", sans-serif;
      }}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{
        margin: 0; width: 1080px; height: 1920px; overflow: hidden;
        background: var(--ground);
      }}
      #root {{
        position: relative; width: 100%; height: 100%; overflow: hidden;
        font-family: var(--font-display); font-weight: 800;
      }}
      .scene {{ position: absolute; inset: 0; overflow: hidden; background: var(--ground); }}
      .kb {{ position: absolute; inset: 0; transform-origin: 50% 45%; }}
      .kb img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
{FX_CSS}
      .cap {{
        position: absolute; left: 60px; right: 60px; top: 1150px; height: 300px;
        display: flex; align-items: center; justify-content: center;
      }}
      .cap-in {{
        display: block; text-align: center; font-size: 104px; line-height: 1.02;
        color: var(--ink); letter-spacing: -0.01em;
        -webkit-text-stroke: 16px var(--stroke); paint-order: stroke fill;
        text-shadow: 0 8px 0 rgba(0,0,0,0.35);
      }}
      .w {{ display: inline-block; margin: 0 0.13em; }}
      .w.kw {{ color: var(--key); }}
      .stk {{
        position: absolute; left: 0; right: 0; top: 150px; height: 220px;
        display: flex; align-items: center; justify-content: center;
      }}
      .stk-in {{
        display: block; padding: 18px 40px 10px; border-radius: 26px;
        font-size: 76px; line-height: 1.05; color: #fff; text-align: center;
        border: 8px solid var(--stroke); box-shadow: 0 10px 0 var(--stroke);
        max-width: 960px;
      }}
      .stk-in.red {{ background: #e8443a; }}
      .stk-in.yellow {{ background: var(--key); color: var(--stroke); }}
      .stk-in.green {{ background: #2fb36b; }}
      .stk-in.blue {{ background: #3a8ee8; }}
      #hook {{
        position: absolute; left: 0; right: 0; top: 120px; height: 300px;
        display: flex; align-items: center; justify-content: center;
      }}
      #hook-in {{
        display: block; background: var(--key); color: var(--stroke);
        border: 9px solid var(--stroke); box-shadow: 0 12px 0 var(--stroke);
        border-radius: 30px; padding: 22px 46px 12px; text-align: center;
        font-size: 92px; line-height: 1.0;
      }}
      #hook-in .red {{ color: #e8443a; display: block; }}
      #follow {{
        position: absolute; left: 0; right: 0; top: 1480px; height: 200px;
        display: flex; align-items: center; justify-content: center;
      }}
      #follow-in {{
        display: block; background: #fe2c55; color: #fff; font-size: 84px;
        padding: 16px 56px 6px; border-radius: 999px;
        border: 8px solid var(--stroke); box-shadow: 0 10px 0 var(--stroke);
      }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{f(TOTAL)}"
      data-width="1080" data-height="1920">
{chr(10).join(scene_html)}
      <div id="hook" class="clip" data-start="0" data-duration="{f(SCENES[0]['end'])}" data-track-index="4">
        <div id="hook-in">{escape(CFG["hook"][0])}<span class="red">{escape(CFG["hook"][1])}</span></div>
      </div>
{chr(10).join(stk_html)}
      <div id="follow" class="clip" data-start="{f(FOLLOW_AT)}" data-duration="{f(TOTAL - FOLLOW_AT)}" data-track-index="5">
        <div id="follow-in">+ FOLLOW</div>
      </div>
{chr(10).join(cap_html)}
      <audio id="vo" src="assets/vo.mp3" data-start="0" data-duration="{f(TOTAL)}" data-track-index="10" data-volume="1"></audio>
      <audio id="sfx" src="assets/sfx.wav" data-start="0" data-duration="{f(TOTAL)}" data-track-index="11" data-volume="0.55"></audio>{BGM_TAG}
    </div>
    <script>
      const tl = gsap.timeline({{ paused: true }});
      {(chr(10) + '      ').join(j for j in js if 'mascot-wave' not in j)}
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""
(ROOT / "index.html").write_text(html)
print(f"scenes={len(SCENES)} captions={len(caps)} stickers={len(STICKERS)}")
for i, sc in enumerate(SCENES):
    print(f"  S{i + 1:02d} {sc['start']:6.2f} -> {sc['end']:6.2f}")
