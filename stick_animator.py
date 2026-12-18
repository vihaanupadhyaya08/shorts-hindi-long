"""
StickAnimator v3: Zero-Watermark, Shorts-Ready (9:16) & Landscape (16:9) Studio
=============================================================================
A story-adaptive 2D stick-figure animation engine for YouTube Shorts, Instagram
Reels, TikTok, and YouTube Landscape (Hindi & English).

What's new in v3 (Shorts Edition):
- Automatic layout adaptation for vertical 9:16 (720x1280 / 1080x1920) AND 16:9
- Shorts-safe framing: keeps characters, overlays, and speech bubbles inside
  YouTube Shorts / Reels safe zones (clear of bottom title/UI and right icons)
- Responsive illustrated backgrounds (`office`, `chai_tapri`, `studio`) that
  redraw cleanly for portrait or landscape with zero cropping or distortion
- Bold, readable Shorts-sized speech bubbles with HarfBuzz Devanagari shaping
- Zero watermarks by default (`title=""`)
- Works 100% locally and on GitHub Actions via OpenCV + Pillow + FFmpeg
"""

from __future__ import annotations

import math
import os
import subprocess
import wave
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Font Discovery (Linux/GitHub Actions, macOS, Windows)
# ---------------------------------------------------------------------------
FONT_CANDIDATES = {
    "hi": [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/remy-style-packs/Baloo-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/noto/NotoSansDevanagari-Bold.ttf",
        "C:\\Windows\\Fonts\\NirmalaB.ttf",
    ],
    "en": [
        "/usr/share/fonts/truetype/remy-style-packs/ComicNeue-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:\\Windows\\Fonts\\comicbd.ttf",
    ],
}


def find_font(lang: str = "en") -> str:
    for path in FONT_CANDIDATES.get(lang, FONT_CANDIDATES["en"]):
        if os.path.exists(path):
            return path
    for path in FONT_CANDIDATES["en"]:
        if os.path.exists(path):
            return path
    return ""


# ---------------------------------------------------------------------------
# Math & Easing
# ---------------------------------------------------------------------------
def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def apply_easing(t: float, mode: str = "ease_in_out") -> float:
    t = clamp(t, 0.0, 1.0)
    if mode == "linear":
        return t
    if mode == "ease_in_out":
        return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2
    if mode == "ease_out_back":
        c1 = 1.70158
        c3 = c1 + 1
        return 1 + c3 * pow(t - 1, 3) + c1 * pow(t - 1, 2)
    if mode == "ease_out":
        return 1 - pow(1 - t, 3)
    if mode == "ease_out_bounce":
        n1, d1 = 7.5625, 2.75
        if t < 1 / d1:
            return n1 * t * t
        elif t < 2 / d1:
            t -= 1.5 / d1
            return n1 * t * t + 0.75
        elif t < 2.5 / d1:
            t -= 2.25 / d1
            return n1 * t * t + 0.9375
        else:
            t -= 2.625 / d1
            return n1 * t * t + 0.984375
    return t


# ---------------------------------------------------------------------------
# Pose & Rigging
# ---------------------------------------------------------------------------
@dataclass
class Pose:
    x: float = 0.0
    y: float = 0.0
    facing: int = 1
    body_lean: float = 0.0
    squish_y: float = 1.0
    hip_drop: float = 0.0
    head_tilt: float = 0.0
    l_shoulder: float = -18.0
    l_elbow: float = 15.0
    r_shoulder: float = 22.0
    r_elbow: float = 20.0
    l_hip: float = -10.0
    l_knee: float = 5.0
    r_hip: float = 12.0
    r_knee: float = -5.0


POSE_PRESETS: Dict[str, Pose] = {
    "idle": Pose(l_shoulder=-15, l_elbow=12, r_shoulder=18, r_elbow=15, l_hip=-10, l_knee=4, r_hip=10, r_knee=-4),
    "talk_1": Pose(body_lean=4, head_tilt=-4, l_shoulder=-22, l_elbow=35, r_shoulder=62, r_elbow=48, l_hip=-12, l_knee=6, r_hip=12, r_knee=-5),
    "talk_2": Pose(body_lean=-2, head_tilt=5, l_shoulder=50, l_elbow=45, r_shoulder=28, r_elbow=30, l_hip=-10, l_knee=4, r_hip=14, r_knee=-6),
    "wave": Pose(body_lean=-3, head_tilt=-6, l_shoulder=-20, l_elbow=15, r_shoulder=135, r_elbow=35, l_hip=-10, l_knee=5, r_hip=12, r_knee=-4),
    "point": Pose(body_lean=10, head_tilt=3, l_shoulder=-25, l_elbow=20, r_shoulder=92, r_elbow=5, l_hip=-16, l_knee=8, r_hip=18, r_knee=-6),
    "shrug": Pose(body_lean=-4, squish_y=0.95, head_tilt=10, l_shoulder=-48, l_elbow=98, r_shoulder=52, r_elbow=98, l_hip=-14, l_knee=8, r_hip=14, r_knee=-8),
    "facepalm": Pose(body_lean=9, squish_y=0.95, head_tilt=19, l_shoulder=-18, l_elbow=15, r_shoulder=128, r_elbow=116, l_hip=-8, l_knee=4, r_hip=10, r_knee=-4),
    "shocked": Pose(body_lean=-12, squish_y=1.05, hip_drop=0.0, head_tilt=-8, l_shoulder=-70, l_elbow=48, r_shoulder=118, r_elbow=42, l_hip=-24, l_knee=22, r_hip=26, r_knee=-20),
    "celebrate": Pose(body_lean=0, squish_y=1.06, hip_drop=0.0, head_tilt=-10, l_shoulder=-148, l_elbow=20, r_shoulder=148, r_elbow=20, l_hip=-25, l_knee=25, r_hip=25, r_knee=-25),
    "think": Pose(body_lean=5, head_tilt=-12, l_shoulder=-25, l_elbow=85, r_shoulder=110, r_elbow=110, l_hip=-10, l_knee=5, r_hip=12, r_knee=-5),
    "sip_chai": Pose(body_lean=3, head_tilt=-6, l_shoulder=-18, l_elbow=20, r_shoulder=72, r_elbow=96, l_hip=-10, l_knee=4, r_hip=12, r_knee=-4),
    "proud": Pose(body_lean=-8, squish_y=1.04, head_tilt=-8, l_shoulder=-35, l_elbow=85, r_shoulder=35, r_elbow=85, l_hip=-14, l_knee=2, r_hip=14, r_knee=-2),
    "slump": Pose(body_lean=18, squish_y=0.89, hip_drop=12, head_tilt=22, l_shoulder=14, l_elbow=15, r_shoulder=20, r_elbow=15, l_hip=-10, l_knee=12, r_hip=10, r_knee=-8),
}


def get_pose(name: str, x: float, y: float, facing: int = 1) -> Pose:
    b = POSE_PRESETS.get(name, POSE_PRESETS["idle"])
    return Pose(
        x=x, y=y, facing=facing,
        body_lean=b.body_lean, squish_y=b.squish_y, hip_drop=b.hip_drop, head_tilt=b.head_tilt,
        l_shoulder=b.l_shoulder, l_elbow=b.l_elbow, r_shoulder=b.r_shoulder, r_elbow=b.r_elbow,
        l_hip=b.l_hip, l_knee=b.l_knee, r_hip=b.r_hip, r_knee=b.r_knee,
    )


def interpolate_pose(p1: Pose, p2: Pose, t: float) -> Pose:
    return Pose(
        x=lerp(p1.x, p2.x, t), y=lerp(p1.y, p2.y, t),
        facing=p2.facing if t >= 0.5 else p1.facing,
        body_lean=lerp(p1.body_lean, p2.body_lean, t),
        squish_y=lerp(p1.squish_y, p2.squish_y, t),
        hip_drop=lerp(p1.hip_drop, p2.hip_drop, t),
        head_tilt=lerp(p1.head_tilt, p2.head_tilt, t),
        l_shoulder=lerp(p1.l_shoulder, p2.l_shoulder, t),
        l_elbow=lerp(p1.l_elbow, p2.l_elbow, t),
        r_shoulder=lerp(p1.r_shoulder, p2.r_shoulder, t),
        r_elbow=lerp(p1.r_elbow, p2.r_elbow, t),
        l_hip=lerp(p1.l_hip, p2.l_hip, t),
        l_knee=lerp(p1.l_knee, p2.l_knee, t),
        r_hip=lerp(p1.r_hip, p2.r_hip, t),
        r_knee=lerp(p1.r_knee, p2.r_knee, t),
    )


# ---------------------------------------------------------------------------
# Audio Analyzer for Lip Sync
# ---------------------------------------------------------------------------
class AudioAnalyzer:
    def __init__(self, wav_path: Optional[str], fps: int = 30):
        self.fps = fps
        self.levels: np.ndarray = np.zeros(1, dtype=np.float32)
        self.duration: float = 0.0
        if wav_path and os.path.exists(wav_path):
            with wave.open(wav_path, "rb") as wf:
                sr = wf.getframerate()
                n_ch = wf.getnchannels()
                raw = wf.readframes(wf.getnframes())
                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                if n_ch > 1:
                    samples = samples.reshape(-1, n_ch).mean(axis=1)
            self.duration = len(samples) / sr
            spf = max(1, int(sr / fps))
            n_frames = max(1, int(math.ceil(self.duration * fps)))
            lvls = np.zeros(n_frames, dtype=np.float32)
            for i in range(n_frames):
                chunk = samples[i * spf : (i + 1) * spf]
                if len(chunk) > 0:
                    lvls[i] = math.sqrt(float(np.mean(chunk * chunk)))
            peak = float(np.percentile(lvls, 97)) if len(lvls) > 0 else 1.0
            if peak > 1e-5:
                lvls = np.clip(lvls / peak, 0.0, 1.0)
            for i in range(1, len(lvls)):
                lvls[i] = 0.45 * lvls[i - 1] + 0.55 * lvls[i]
            self.levels = lvls

    def get_level(self, frame_idx: int) -> float:
        if frame_idx < 0 or frame_idx >= len(self.levels):
            return 0.0
        val = float(self.levels[frame_idx])
        return val if val > 0.08 else 0.0


# ---------------------------------------------------------------------------
# Character, Dialogue, Camera & Overlays
# ---------------------------------------------------------------------------
@dataclass
class CharacterKeyframe:
    time: float
    pose_name: str = "idle"
    x: Optional[float] = None
    y: Optional[float] = None
    facing: Optional[int] = None
    expression: str = "normal"
    easing: str = "ease_out_back"
    fx: Optional[str] = None
    prop: Optional[str] = None


@dataclass
class Character:
    name: str
    x: float = 220.0
    y: float = 960.0
    facing: int = 1
    scale: float = 1.0
    ink_color: Tuple[int, int, int] = (24, 24, 34)
    accent_color: Tuple[int, int, int] = (235, 115, 35)
    shirt_color: Optional[Tuple[int, int, int]] = None
    hair_style: str = "spiky"
    accessory: str = "none"
    head_image: Optional[str] = None
    line_width: int = 7
    keyframes: List[CharacterKeyframe] = field(default_factory=list)

    def add_keyframe(self, kf: CharacterKeyframe) -> None:
        self.keyframes.append(kf)
        self.keyframes.sort(key=lambda k: k.time)

    def sample(self, t: float) -> Tuple[Pose, str, Optional[str], Optional[str]]:
        if not self.keyframes:
            return get_pose("idle", self.x, self.y, self.facing), "normal", None, None

        resolved: List[Tuple[CharacterKeyframe, Pose]] = []
        cx, cy, cf = self.x, self.y, self.facing
        for kf in self.keyframes:
            if kf.x is not None:
                cx = kf.x
            if kf.y is not None:
                cy = kf.y
            if kf.facing is not None:
                cf = kf.facing
            resolved.append((kf, get_pose(kf.pose_name, cx, cy, cf)))

        if t <= resolved[0][0].time:
            k0, p0 = resolved[0]
            return p0, k0.expression, k0.fx, k0.prop

        for i in range(len(resolved) - 1):
            ka, pa = resolved[i]
            kb, pb = resolved[i + 1]
            if ka.time <= t <= kb.time:
                span = max(1e-4, kb.time - ka.time)
                trans_dur = min(span, 0.34)
                if t < kb.time - trans_dur:
                    return pa, ka.expression, ka.fx, ka.prop
                u = clamp((t - (kb.time - trans_dur)) / trans_dur, 0.0, 1.0)
                eu = apply_easing(u, kb.easing)
                return (
                    interpolate_pose(pa, pb, eu),
                    kb.expression if u > 0.38 else ka.expression,
                    kb.fx if u > 0.45 else ka.fx,
                    kb.prop if u > 0.45 else ka.prop,
                )

        kl, pl = resolved[-1]
        return pl, kl.expression, kl.fx, kl.prop


@dataclass
class DialogueLine:
    speaker: str
    text: str
    start_time: float
    end_time: float
    lang: str = "en"


@dataclass
class CameraKeyframe:
    time: float
    center_x: float = 360.0
    center_y: float = 640.0
    zoom: float = 1.0
    easing: str = "ease_in_out"


@dataclass
class StoryOverlay:
    start_time: float
    end_time: float
    kind: str  # 'code_bug', 'fixed_ok', 'chai_winner'
    x: int = 360
    y: int = 500


# ---------------------------------------------------------------------------
# Visual Drawing Helpers
# ---------------------------------------------------------------------------
def _make_vertical_gradient(w: int, h: int, top_bgr: Tuple[int, int, int], bot_bgr: Tuple[int, int, int]) -> np.ndarray:
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    top = np.array(top_bgr, dtype=np.float32)[None, None, :]
    bot = np.array(bot_bgr, dtype=np.float32)[None, None, :]
    return np.repeat((top * (1.0 - t) + bot * t).astype(np.uint8), w, axis=1)


def _add_radial_glow(canvas: np.ndarray, cx: int, cy: int, radius: int, color_bgr: Tuple[int, int, int], strength: float = 0.28) -> None:
    h, w = canvas.shape[:2]
    x1, x2 = max(0, cx - radius), min(w, cx + radius)
    y1, y2 = max(0, cy - radius), min(h, cy + radius)
    if x2 <= x1 or y2 <= y1:
        return
    yy, xx = np.ogrid[y1:y2, x1:x2]
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    mask = np.clip(1.0 - dist / radius, 0.0, 1.0) ** 2 * strength
    roi = canvas[y1:y2, x1:x2].astype(np.float32)
    col = np.array(color_bgr, dtype=np.float32)[None, None, :]
    canvas[y1:y2, x1:x2] = np.clip(roi * (1.0 - mask[..., None]) + col * mask[..., None], 0, 255).astype(np.uint8)


def _draw_rounded_rect_bgr(img: np.ndarray, pt1, pt2, color, radius: int = 12, thickness: int = -1):
    x1, y1 = int(pt1[0]), int(pt1[1])
    x2, y2 = int(pt2[0]), int(pt2[1])
    r = min(radius, abs(x2 - x1) // 2, abs(y2 - y1) // 2)
    if thickness < 0:
        cv2.rectangle(img, (x1 + r, y1), (x2 - r, y2), color, -1)
        cv2.rectangle(img, (x1, y1 + r), (x2, y2 - r), color, -1)
        for cx, cy in [(x1 + r, y1 + r), (x2 - r, y1 + r), (x1 + r, y2 - r), (x2 - r, y2 - r)]:
            cv2.circle(img, (cx, cy), r, color, -1, cv2.LINE_AA)
    else:
        cv2.line(img, (x1 + r, y1), (x2 - r, y1), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1 + r, y2), (x2 - r, y2), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1, y1 + r), (x1, y2 - r), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y1 + r), (x2, y2 - r), color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x1 + r, y1 + r), (r, r), 180, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x2 - r, y1 + r), (r, r), 270, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x1 + r, y2 - r), (r, r), 90, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x2 - r, y2 - r), (r, r), 0, 0, 90, color, thickness, cv2.LINE_AA)


# ---------------------------------------------------------------------------
# Automatic Story-to-Background Engine (Hindi & English)
# ---------------------------------------------------------------------------
THEME_KEYWORDS = {
    "space": ["space", "moon", "mars", "rocket", "alien", "earth", "astronaut", "planet", "orbit", "अंतरिक्ष", "चाँद", "चांद", "रॉकेट", "मंगल", "धरती", "ग्रह"],
    "train": ["train", "station", "metro", "ticket", "rail", "express", "coach", "platform", "ट्रेन", "स्टेशन", "मेट्रो", "टिकट", "रेल"],
    "chai_tapri": ["chai", "tea", "samosa", "cafe", "tapri", "ginger", "coffee", "चाय", "समोसा", "अदरक", "टपरी", "कैफे", "कॉफी"],
    "office": ["code", "bug", "server", "demo", "laptop", "boss", "office", "meeting", "commit", "push", "coding", "कोड", "ऑफिस", "बॉस", "मीटिंग", "लैपटॉप", "कंप्यूटर"],
    "school": ["school", "exam", "test", "teacher", "homework", "class", "college", "study", "स्कूल", "एग्जाम", "परीक्षा", "टीचर", "क्लास", "कॉलेज", "पढ़ाई"],
    "beach": ["beach", "goa", "ocean", "sea", "vacation", "sand", "island", "wave", "गोवा", "समुद्र", "बीच", "छुट्टी", "लहर"],
    "city_night": ["night", "midnight", "city", "street", "car", "traffic", "ghost", "रात", "शहर", "सड़क", "ट्रैफिक", "भूत"],
    "jungle": ["jungle", "forest", "lion", "tiger", "camp", "mountain", "trek", "tree", "जंगल", "शेर", "पहाड़", "पेड़", "कैंप"],
    "cricket": ["cricket", "match", "bat", "ball", "six", "stadium", "ipl", "wicket", "क्रिकेट", "मैच", "बल्ला", "छक्का", "स्टेडियम", "विकेट"],
}


def detect_story_theme(dialogues: List[DialogueLine], fallback_seed: str = "") -> str:
    """Automatically picks the best scene theme by reading Hindi & English dialogue."""
    text = " ".join(d.text.lower() for d in dialogues)
    scores = {}
    for theme, kws in THEME_KEYWORDS.items():
        score = sum(1 for kw in kws if kw in text)
        if score > 0:
            scores[theme] = score
    if scores:
        return max(scores, key=scores.get)
    return "procedural_" + str(abs(hash(text + fallback_seed)) % 1000)


def load_cover_image(image_path: str, w: int, h: int) -> np.ndarray:
    """Loads any custom PNG/JPG backdrop and center-crops it to exact (w, h)."""
    img = cv2.imread(image_path)
    if img is None:
        raise FileNotFoundError(f"Could not read background_image: {image_path}")
    ih, iw = img.shape[:2]
    scale = max(w / iw, h / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
    x1 = (nw - w) // 2
    y1 = (nh - h) // 2
    return resized[y1 : y1 + h, x1 : x1 + w].copy()


def build_static_background(w: int, h: int, theme: str) -> np.ndarray:
    is_portrait = h > w
    floor_y = int(h * (0.74 if is_portrait else 0.77))
    wainscot_y = int(floor_y - h * 0.14)

    if theme == "office":
        bg = _make_vertical_gradient(w, h, (235, 220, 206), (248, 240, 232))
        cv2.rectangle(bg, (0, wainscot_y), (w, floor_y), (220, 210, 198), -1)
        cv2.line(bg, (0, wainscot_y), (w, wainscot_y), (182, 172, 162), 3)
        cv2.rectangle(bg, (0, floor_y), (w, h), (132, 162, 196), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (85, 102, 128), 4)
        for px in range(-80, w + 120, max(90, w // 7)):
            cv2.line(bg, (px, floor_y), (int((px - w / 2) * 1.45 + w / 2), h), (112, 140, 172), 2)

        if is_portrait:
            wx1, wy1, wx2, wy2 = int(w * 0.10), int(h * 0.25), int(w * 0.90), int(h * 0.48)
        else:
            wx1, wy1, wx2, wy2 = int(w * 0.63), int(h * 0.11), int(w * 0.91), int(h * 0.47)

        sky = _make_vertical_gradient(wx2 - wx1, wy2 - wy1, (200, 145, 105), (145, 185, 250))
        bg[wy1:wy2, wx1:wx2] = sky
        sun_cx = int(wx1 + (wx2 - wx1) * 0.72)
        sun_cy = int(wy1 + (wy2 - wy1) * 0.56)
        cv2.circle(bg, (sun_cx, sun_cy), int((wx2 - wx1) * 0.10), (205, 242, 255), -1, cv2.LINE_AA)

        win_w = wx2 - wx1
        n_b = 7
        bw = win_w // n_b
        heights = [0.36, 0.56, 0.44, 0.64, 0.42, 0.54, 0.38]
        for i in range(n_b):
            bx1 = wx1 + i * bw
            bx2 = wx2 if i == n_b - 1 else bx1 + bw + 1
            by1 = wy2 - int((wy2 - wy1) * heights[i])
            cv2.rectangle(bg, (bx1, by1), (bx2, wy2), (105, 85, 95), -1)
            for ly in range(by1 + 14, wy2 - 12, 24):
                for lx in range(bx1 + 10, bx2 - 12, 18):
                    cv2.rectangle(bg, (lx, ly), (lx + 8, ly + 11), (180, 235, 255), -1)

        cv2.rectangle(bg, (wx1, wy1), (wx2, wy2), (62, 65, 78), 8)
        cv2.line(bg, ((wx1 + wx2) // 2, wy1), ((wx1 + wx2) // 2, wy2), (62, 65, 78), 5)
        cv2.line(bg, (wx1, (wy1 + wy2) // 2), (wx2, (wy1 + wy2) // 2), (62, 65, 78), 5)

        desk_cx = int(w * 0.50) if is_portrait else int(w * 0.19)
        desk_w = int(w * 0.44) if is_portrait else int(w * 0.22)
        dx1, dx2 = desk_cx - desk_w // 2, desk_cx + desk_w // 2
        dy = floor_y - int(h * 0.085)
        _draw_rounded_rect_bgr(bg, (dx1, dy), (dx2, dy + 20), (110, 145, 185), 6, -1)
        _draw_rounded_rect_bgr(bg, (dx1, dy), (dx2, dy + 20), (40, 40, 52), 6, 3)
        cv2.line(bg, (dx1 + 22, dy + 20), (dx1 + 22, floor_y), (40, 40, 52), 6)
        cv2.line(bg, (dx2 - 22, dy + 20), (dx2 - 22, floor_y), (40, 40, 52), 6)

        mw, mh = int(desk_w * 0.52), int(desk_w * 0.30)
        mx1, mx2 = desk_cx - mw // 2, desk_cx + mw // 2
        my1, my2 = dy - mh - 24, dy - 24
        cv2.rectangle(bg, (desk_cx - 8, my2), (desk_cx + 8, dy), (55, 58, 68), -1)
        _draw_rounded_rect_bgr(bg, (mx1, my1), (mx2, my2), (38, 42, 54), 8, -1)
        _draw_rounded_rect_bgr(bg, (mx1, my1), (mx2, my2), (24, 24, 34), 8, 3)
        for idx, (frac, col) in enumerate([
            (0.55, (110, 225, 140)), (0.78, (235, 190, 95)),
            (0.45, (235, 125, 115)), (0.68, (110, 200, 245)),
        ]):
            ry = my1 + 14 + idx * max(12, mh // 5)
            cv2.line(bg, (mx1 + 14, ry), (mx1 + 14 + int((mw - 28) * frac), ry), col, 4, cv2.LINE_AA)

        _add_radial_glow(bg, desk_cx, (my1 + my2) // 2, int(w * 0.22), (130, 205, 255), 0.20)
        _add_radial_glow(bg, sun_cx, sun_cy, int(w * 0.32), (195, 228, 255), 0.22)
        return bg

    elif theme in ("chai_corner", "chai_tapri"):
        bg = _make_vertical_gradient(w, h, (205, 228, 252), (178, 212, 246))
        cv2.rectangle(bg, (0, wainscot_y), (w, floor_y), (140, 178, 222), -1)
        cv2.line(bg, (0, wainscot_y), (w, wainscot_y), (90, 120, 160), 4)
        cv2.rectangle(bg, (0, floor_y), (w, h), (168, 192, 214), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (95, 112, 132), 4)
        for tx in range(-60, w + 100, max(85, w // 7)):
            cv2.line(bg, (tx, floor_y), (int((tx - w / 2) * 1.4 + w / 2), h), (145, 170, 192), 2)

        if is_portrait:
            bx1, by1, bx2, by2 = int(w * 0.14), int(h * 0.26), int(w * 0.86), int(h * 0.41)
        else:
            bx1, by1, bx2, by2 = int(w * 0.37), int(h * 0.15), int(w * 0.63), int(h * 0.36)

        _draw_rounded_rect_bgr(bg, (bx1, by1), (bx2, by2), (48, 56, 52), 14, -1)
        _draw_rounded_rect_bgr(bg, (bx1, by1), (bx2, by2), (95, 125, 165), 14, 6)
        cv2.line(bg, (bx1 + 40, by1), (bx1 + 40, max(0, by1 - 55)), (50, 50, 60), 3)
        cv2.line(bg, (bx2 - 40, by1), (bx2 - 40, max(0, by1 - 55)), (50, 50, 60), 3)

        pil = Image.fromarray(cv2.cvtColor(bg, cv2.COLOR_BGR2RGB))
        dr = ImageDraw.Draw(pil)
        hf = find_font("hi")
        ef = find_font("en")
        f_title = ImageFont.truetype(hf, int((bx2 - bx1) * 0.088)) if hf else ImageFont.load_default()
        f_sub = ImageFont.truetype(hf, int((bx2 - bx1) * 0.060)) if hf else ImageFont.load_default()
        f_en = ImageFont.truetype(ef, int((bx2 - bx1) * 0.048)) if ef else f_sub
        bcx = (bx1 + bx2) // 2
        t1 = "अदरक चाय कॉर्नर"
        t2 = "गरमा गरम चाय  |  समोसा"
        t3 = "Fresh Masala Chai"
        for text_s, fnt, color, yf in [
            (t1, f_title, (255, 232, 165), 0.16),
            (t2, f_sub, (235, 240, 235), 0.48),
            (t3, f_en, (185, 225, 195), 0.74),
        ]:
            bb = dr.textbbox((0, 0), text_s, font=fnt)
            tw = bb[2] - bb[0]
            dr.text((bcx - tw // 2, by1 + int((by2 - by1) * yf)), text_s, font=fnt, fill=color)
        bg = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)

        pts = []
        y_base = int(h * 0.045) if is_portrait else 22
        sag_h = int(h * 0.04) if is_portrait else 56
        for x in range(0, w + 1, 20):
            pts.append((x, y_base + int(math.sin(x / w * math.pi) * sag_h)))
        cv2.polylines(bg, [np.array(pts, np.int32)], False, (65, 68, 76), 3, cv2.LINE_AA)
        step = max(85, w // 7)
        for lx in range(step // 2, w - step // 3, step):
            ly = y_base + int(math.sin(lx / w * math.pi) * sag_h)
            _add_radial_glow(bg, lx, ly + 12, 58, (140, 225, 255), 0.30)
            cv2.circle(bg, (lx, ly + 10), 9, (185, 240, 255), -1, cv2.LINE_AA)
            cv2.circle(bg, (lx, ly + 10), 9, (75, 115, 145), 2, cv2.LINE_AA)

        tcx = int(w * 0.50) if is_portrait else int(w * 0.83)
        tw_tbl = int(w * 0.34) if is_portrait else int(w * 0.19)
        tx1, tx2 = tcx - tw_tbl // 2, tcx + tw_tbl // 2
        ty = floor_y - int(h * 0.085)
        _draw_rounded_rect_bgr(bg, (tx1, ty), (tx2, ty + 20), (95, 130, 178), 6, -1)
        _draw_rounded_rect_bgr(bg, (tx1, ty), (tx2, ty + 20), (40, 42, 52), 6, 3)
        cv2.rectangle(bg, (tx1 + 18, ty + 20), (tx2 - 18, floor_y), (115, 148, 192), -1)
        cv2.rectangle(bg, (tx1 + 18, ty + 20), (tx2 - 18, floor_y), (40, 42, 52), 3)
        cv2.circle(bg, (tcx, ty - 22), 24, (195, 205, 218), -1, cv2.LINE_AA)
        cv2.circle(bg, (tcx, ty - 22), 24, (45, 48, 56), 3, cv2.LINE_AA)
        cv2.ellipse(bg, (tcx, ty - 44), (14, 8), 0, 180, 360, (195, 205, 218), -1, cv2.LINE_AA)
        cv2.line(bg, (tcx - 23, ty - 26), (tcx - 42, ty - 40), (45, 48, 56), 5, cv2.LINE_AA)
        cv2.ellipse(bg, (tcx + 25, ty - 24), (12, 16), 0, -90, 90, (45, 48, 56), 4, cv2.LINE_AA)
        return bg

    elif theme == "space":
        bg = _make_vertical_gradient(w, h, (38, 18, 14), (82, 38, 28))
        rng = np.random.default_rng(42)
        for _ in range(95):
            sx = int(rng.integers(10, w - 10))
            sy = int(rng.integers(10, floor_y - 20))
            sr = int(rng.choice([1, 2, 2, 3]))
            col = (240, 245, 255) if sr >= 2 else (185, 195, 225)
            cv2.circle(bg, (sx, sy), sr, col, -1, cv2.LINE_AA)
        px, py = int(w * 0.72), int(h * 0.28)
        cv2.ellipse(bg, (px, py), (int(w * 0.17), int(w * 0.045)), -18, 0, 360, (145, 185, 225), 5, cv2.LINE_AA)
        cv2.circle(bg, (px, py), int(w * 0.085), (120, 175, 235), -1, cv2.LINE_AA)
        cv2.ellipse(bg, (px, py), (int(w * 0.17), int(w * 0.045)), -18, 18, 162, (165, 205, 245), 6, cv2.LINE_AA)
        _add_radial_glow(bg, px, py, int(w * 0.22), (120, 175, 255), 0.18)
        ex, ey = int(w * 0.22), int(h * 0.44)
        cv2.circle(bg, (ex, ey), int(w * 0.11), (225, 145, 65), -1, cv2.LINE_AA)
        cv2.circle(bg, (ex, ey), int(w * 0.11), (255, 210, 145), 3, cv2.LINE_AA)
        _add_radial_glow(bg, ex, ey, int(w * 0.18), (235, 165, 95), 0.22)
        cv2.rectangle(bg, (0, floor_y), (w, h), (155, 160, 172), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (210, 215, 228), 4)
        for cx, cy, rx, ry in [
            (int(w * 0.20), floor_y + 55, 48, 14),
            (int(w * 0.65), floor_y + 95, 68, 18),
            (int(w * 0.85), floor_y + 42, 34, 11),
        ]:
            cv2.ellipse(bg, (cx, cy), (rx, ry), 0, 0, 360, (125, 130, 142), -1, cv2.LINE_AA)
            cv2.ellipse(bg, (cx, cy), (rx, ry), 0, 0, 360, (185, 190, 202), 2, cv2.LINE_AA)
        return bg

    elif theme == "train":
        bg = _make_vertical_gradient(w, h, (215, 224, 232), (188, 200, 214))
        cv2.rectangle(bg, (0, int(h * 0.22)), (w, int(h * 0.24)), (135, 145, 160), -1)
        cv2.line(bg, (0, int(h * 0.24)), (w, int(h * 0.24)), (60, 65, 75), 4)
        wx1, wy1, wx2, wy2 = int(w * 0.08), int(h * 0.28), int(w * 0.92), int(h * 0.50)
        sky = _make_vertical_gradient(wx2 - wx1, wy2 - wy1, (195, 160, 120), (145, 200, 248))
        bg[wy1:wy2, wx1:wx2] = sky
        cv2.ellipse(bg, (int(w * 0.28), wy2 + 12), (int(w * 0.28), 68), 0, 180, 360, (95, 135, 105), -1, cv2.LINE_AA)
        cv2.ellipse(bg, (int(w * 0.72), wy2 + 16), (int(w * 0.34), 80), 0, 180, 360, (75, 118, 92), -1, cv2.LINE_AA)
        _draw_rounded_rect_bgr(bg, (wx1, wy1), (wx2, wy2), (55, 58, 68), 18, 9)
        cv2.rectangle(bg, (0, int(h * 0.52)), (w, floor_y), (142, 162, 186), -1)
        cv2.line(bg, (0, int(h * 0.52)), (w, int(h * 0.52)), (75, 85, 102), 4)
        cv2.rectangle(bg, (0, floor_y), (w, h), (95, 102, 115), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (55, 60, 72), 4)
        _add_radial_glow(bg, w // 2, int(h * 0.20), int(w * 0.45), (210, 240, 255), 0.18)
        return bg

    elif theme == "school":
        bg = _make_vertical_gradient(w, h, (226, 238, 248), (242, 246, 252))
        bx1, by1, bx2, by2 = int(w * 0.10), int(h * 0.25), int(w * 0.90), int(h * 0.48)
        _draw_rounded_rect_bgr(bg, (bx1, by1), (bx2, by2), (62, 108, 68), 10, -1)
        _draw_rounded_rect_bgr(bg, (bx1, by1), (bx2, by2), (92, 128, 178), 10, 9)
        cv2.putText(bg, "2 + 2 = ?", (bx1 + int((bx2 - bx1) * 0.24), by1 + int((by2 - by1) * 0.56)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.5, (238, 244, 235), 4, cv2.LINE_AA)
        cv2.rectangle(bg, (0, floor_y), (w, h), (195, 208, 222), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (110, 125, 145), 4)
        return bg

    elif theme == "beach":
        bg = _make_vertical_gradient(w, h, (245, 205, 120), (220, 242, 255))
        cv2.circle(bg, (int(w * 0.72), int(h * 0.26)), int(w * 0.10), (145, 235, 255), -1, cv2.LINE_AA)
        _add_radial_glow(bg, int(w * 0.72), int(h * 0.26), int(w * 0.24), (165, 240, 255), 0.25)
        sea_y = int(floor_y - h * 0.14)
        cv2.rectangle(bg, (0, sea_y), (w, floor_y), (210, 165, 55), -1)
        for wx in range(20, w, 95):
            cv2.line(bg, (wx, sea_y + 25), (wx + 55, sea_y + 25), (255, 245, 215), 4, cv2.LINE_AA)
        cv2.rectangle(bg, (0, floor_y), (w, h), (145, 215, 248), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (115, 185, 225), 4)
        return bg

    elif theme == "city_night":
        bg = _make_vertical_gradient(w, h, (42, 26, 22), (88, 52, 46))
        rng = np.random.default_rng(7)
        for _ in range(45):
            cv2.circle(bg, (int(rng.integers(10, w - 10)), int(rng.integers(10, int(h * 0.35)))), 2, (235, 240, 255), -1)
        cv2.circle(bg, (int(w * 0.22), int(h * 0.22)), int(w * 0.065), (225, 242, 255), -1, cv2.LINE_AA)
        n_b = 7
        bw = w // n_b
        bhs = [0.22, 0.34, 0.26, 0.40, 0.28, 0.36, 0.24]
        for i in range(n_b):
            bx1, bx2 = i * bw, w if i == n_b - 1 else (i + 1) * bw + 2
            by1 = floor_y - int(h * bhs[i])
            cv2.rectangle(bg, (bx1, by1), (bx2, floor_y), (38, 32, 42), -1)
            for ly in range(by1 + 18, floor_y - 24, 28):
                for lx in range(bx1 + 14, bx2 - 14, 22):
                    if rng.random() > 0.35:
                        cv2.rectangle(bg, (lx, ly), (lx + 9, ly + 13), (125, 215, 255), -1)
        cv2.rectangle(bg, (0, floor_y), (w, h), (62, 64, 72), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (155, 162, 178), 4)
        for dx in range(20, w, 90):
            cv2.rectangle(bg, (dx, floor_y + 52), (dx + 46, floor_y + 60), (130, 215, 245), -1)
        return bg

    elif theme == "jungle":
        bg = _make_vertical_gradient(w, h, (165, 225, 195), (125, 195, 145))
        for tx, r, col in [(int(w * 0.16), 95, (72, 132, 72)), (int(w * 0.50), 125, (62, 118, 65)), (int(w * 0.84), 100, (72, 132, 72))]:
            cv2.rectangle(bg, (tx - 16, floor_y - 260), (tx + 16, floor_y), (58, 82, 115), -1)
            cv2.circle(bg, (tx, floor_y - 275), r, col, -1, cv2.LINE_AA)
        cv2.rectangle(bg, (0, floor_y), (w, h), (78, 152, 92), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (48, 108, 58), 4)
        return bg

    elif theme == "cricket":
        bg = _make_vertical_gradient(w, h, (235, 185, 115), (215, 238, 255))
        cv2.ellipse(bg, (w // 2, floor_y + 40), (int(w * 0.65), int(h * 0.28)), 0, 180, 360, (115, 118, 132), -1)
        for lx in (int(w * 0.16), int(w * 0.84)):
            cv2.line(bg, (lx, floor_y - 200), (lx, floor_y - 420), (85, 90, 100), 8)
            _add_radial_glow(bg, lx, floor_y - 425, 95, (215, 248, 255), 0.38)
            cv2.rectangle(bg, (lx - 26, floor_y - 438), (lx + 26, floor_y - 410), (240, 250, 255), -1)
        cv2.rectangle(bg, (0, floor_y), (w, h), (72, 165, 82), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (235, 245, 235), 4)
        for sx in (w // 2 - 14, w // 2, w // 2 + 14):
            cv2.line(bg, (sx, floor_y - 68), (sx, floor_y), (145, 205, 245), 5, cv2.LINE_AA)
        return bg

    elif theme.startswith("procedural_"):
        seed = int(theme.split("_")[1])
        rng = np.random.default_rng(seed)
        top_c = tuple(int(v) for v in rng.integers(190, 248, size=3))
        bot_c = tuple(int(v) for v in rng.integers(215, 255, size=3))
        bg = _make_vertical_gradient(w, h, top_c, bot_c)
        for _ in range(4):
            cx = int(rng.integers(60, w - 60))
            cy = int(rng.integers(int(h * 0.22), floor_y - 90))
            rad = int(rng.integers(45, 115))
            tint = tuple(int(clamp(v - 18, 0, 255)) for v in bot_c)
            cv2.circle(bg, (cx, cy), rad, tint, -1, cv2.LINE_AA)
        floor_c = tuple(int(clamp(v - 28, 0, 255)) for v in top_c)
        cv2.rectangle(bg, (0, floor_y), (w, h), floor_c, -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), tuple(int(clamp(v - 68, 0, 255)) for v in top_c), 4)
        return bg

    else:
        bg = _make_vertical_gradient(w, h, (242, 246, 252), (252, 252, 255))
        cv2.rectangle(bg, (0, floor_y), (w, h), (226, 232, 242), -1)
        cv2.line(bg, (0, floor_y), (w, floor_y), (175, 185, 200), 3)
        return bg


def draw_story_overlay(canvas: np.ndarray, ov: StoryOverlay, t: float) -> None:
    if not (ov.start_time <= t <= ov.end_time):
        return
    pop = apply_easing(clamp((t - ov.start_time) / 0.22, 0.0, 1.0), "ease_out_back")
    bob = int(math.sin(t * 5.0) * 6)
    cx, cy = ov.x, ov.y + bob
    w, h = int(210 * pop), int(84 * pop)
    if w < 24 or h < 24:
        return
    _draw_rounded_rect_bgr(canvas, (cx - w // 2 + 4, cy - h // 2 + 5), (cx + w // 2 + 4, cy + h // 2 + 5), (165, 172, 186), 16, -1)
    _draw_rounded_rect_bgr(canvas, (cx - w // 2, cy - h // 2), (cx + w // 2, cy + h // 2), (255, 255, 255), 16, -1)
    _draw_rounded_rect_bgr(canvas, (cx - w // 2, cy - h // 2), (cx + w // 2, cy + h // 2), (35, 38, 48), 16, 4)

    if ov.kind == "code_bug":
        cv2.putText(canvas, "missing ';'", (cx - int(w * 0.40), cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.85 * pop, (45, 55, 225), 3, cv2.LINE_AA)
    elif ov.kind == "fixed_ok":
        cv2.putText(canvas, "FIXED!", (cx - int(w * 0.28), cy + 11), cv2.FONT_HERSHEY_SIMPLEX, 1.05 * pop, (55, 165, 65), 3, cv2.LINE_AA)
    elif ov.kind == "chai_winner":
        cv2.putText(canvas, "CHAI > CODE", (cx - int(w * 0.41), cy + 9), cv2.FONT_HERSHEY_SIMPLEX, 0.78 * pop, (35, 95, 220), 3, cv2.LINE_AA)


# ---------------------------------------------------------------------------
# Stick Figure Renderer
# ---------------------------------------------------------------------------
def _rot_pt(ox: float, oy: float, length: float, angle_deg: float, facing: int) -> Tuple[float, float]:
    rad = math.radians(angle_deg * facing)
    return ox + math.sin(rad) * length, oy + math.cos(rad) * length


def draw_stick_figure(
    canvas: np.ndarray,
    char: Character,
    pose: Pose,
    expr: str,
    mouth_open: float,
    t: float,
    fx: Optional[str],
    prop: Optional[str],
) -> Tuple[int, int]:
    s = char.scale
    lw = max(3, int(char.line_width * s))
    ink = char.ink_color
    acc = char.accent_color
    f = pose.facing
    breath = math.sin(t * 3.2 + (0.0 if f > 0 else 1.7)) * 2.5 * s
    talk_bob = math.sin(t * 17.0) * (2.8 * mouth_open * s) if mouth_open > 0.1 else 0.0

    thigh_len = 58 * s
    shin_len = 55 * s
    torso_len = 88 * s * pose.squish_y
    upper_arm = 48 * s
    forearm = 45 * s
    head_r = int(35 * s)

    hip_x = pose.x
    hip_y = pose.y - (thigh_len + shin_len) * 0.92 + pose.hip_drop + breath * 0.4

    l_knee = _rot_pt(hip_x, hip_y, thigh_len, pose.l_hip, f)
    l_foot = _rot_pt(l_knee[0], l_knee[1], shin_len, pose.l_hip + pose.l_knee, f)
    r_knee = _rot_pt(hip_x, hip_y, thigh_len, pose.r_hip, f)
    r_foot = _rot_pt(r_knee[0], r_knee[1], shin_len, pose.r_hip + pose.r_knee, f)

    lean_rad = math.radians(pose.body_lean * f)
    sh_x = hip_x + math.sin(lean_rad) * torso_len
    sh_y = hip_y - math.cos(lean_rad) * torso_len

    # Auto-ground lowest sneaker sole directly onto pose.y (eliminates floating/sinking)
    sole_pad = int(4 * s) + 2
    if pose.hip_drop >= -2.0:
        ground_shift = pose.y - (max(l_foot[1], r_foot[1]) + sole_pad)
        hip_y += ground_shift
        sh_y += ground_shift
        l_knee = (l_knee[0], l_knee[1] + ground_shift)
        l_foot = (l_foot[0], l_foot[1] + ground_shift)
        r_knee = (r_knee[0], r_knee[1] + ground_shift)
        r_foot = (r_foot[0], r_foot[1] + ground_shift)

    head_rad = math.radians((pose.body_lean + pose.head_tilt) * f)
    head_cx = int(sh_x + math.sin(head_rad) * (head_r + 12 * s))
    head_cy = int(sh_y - math.cos(head_rad) * (head_r + 12 * s) + talk_bob)

    l_elb = _rot_pt(sh_x, sh_y, upper_arm, pose.l_shoulder, f)
    l_hand = _rot_pt(l_elb[0], l_elb[1], forearm, pose.l_shoulder + pose.l_elbow, f)
    r_elb = _rot_pt(sh_x, sh_y, upper_arm, pose.r_shoulder, f)
    r_hand = _rot_pt(r_elb[0], r_elb[1], forearm, pose.r_shoulder + pose.r_elbow, f)

    shadow_w = int(46 * s * (1.0 - clamp(-pose.hip_drop / 85.0, 0.0, 0.45)))
    bg_sample = canvas[min(canvas.shape[0]-2, max(0, int(pose.y)+8)), min(canvas.shape[1]-2, max(0, int(pose.x)))]
    shadow_color = tuple(int(max(18, c * 0.62)) for c in bg_sample)
    cv2.ellipse(canvas, (int(pose.x), int(pose.y + 2)), (shadow_w, int(8 * s)), 0, 0, 360, shadow_color, -1, cv2.LINE_AA)

    cv2.line(canvas, (int(sh_x), int(sh_y)), (int(l_elb[0]), int(l_elb[1])), ink, lw, cv2.LINE_AA)
    cv2.line(canvas, (int(l_elb[0]), int(l_elb[1])), (int(l_hand[0]), int(l_hand[1])), ink, lw, cv2.LINE_AA)
    cv2.circle(canvas, (int(l_hand[0]), int(l_hand[1])), int(5.5 * s), (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(canvas, (int(l_hand[0]), int(l_hand[1])), int(5.5 * s), ink, 2, cv2.LINE_AA)

    for knee, foot in [(l_knee, l_foot), (r_knee, r_foot)]:
        cv2.line(canvas, (int(hip_x), int(hip_y)), (int(knee[0]), int(knee[1])), ink, lw, cv2.LINE_AA)
        cv2.line(canvas, (int(knee[0]), int(knee[1])), (int(foot[0]), int(foot[1])), ink, lw, cv2.LINE_AA)
        sx1, sx2, sy = int(foot[0] - 4 * f * s), int(foot[0] + 19 * f * s), int(foot[1])
        cv2.line(canvas, (sx1, sy), (sx2, sy), acc, lw + 5, cv2.LINE_AA)
        cv2.line(canvas, (sx1, sy + int(4 * s)), (sx2, sy + int(4 * s)), (250, 250, 250), 3, cv2.LINE_AA)

    if char.shirt_color is not None:
        pts = np.array([
            [int(sh_x - 13 * s), int(sh_y)],
            [int(sh_x + 13 * s), int(sh_y)],
            [int(hip_x + 15 * s), int(hip_y)],
            [int(hip_x - 15 * s), int(hip_y)],
        ], np.int32)
        cv2.fillPoly(canvas, [pts], char.shirt_color, cv2.LINE_AA)
        cv2.polylines(canvas, [pts], True, ink, max(3, lw - 3), cv2.LINE_AA)
    else:
        cv2.line(canvas, (int(hip_x), int(hip_y)), (int(sh_x), int(sh_y)), ink, lw + 1, cv2.LINE_AA)

    if char.accessory == "tie":
        mid_x = int(lerp(sh_x, hip_x, 0.55) + 4 * f * s)
        mid_y = int(lerp(sh_y, hip_y, 0.55))
        pts = np.array([
            [int(sh_x), int(sh_y + 4 * s)],
            [mid_x - int(6 * s), mid_y],
            [int(lerp(sh_x, hip_x, 0.72) + 4 * f * s), int(lerp(sh_y, hip_y, 0.72))],
            [mid_x + int(6 * s), mid_y],
        ], np.int32)
        cv2.fillPoly(canvas, [pts], acc, cv2.LINE_AA)
        cv2.polylines(canvas, [pts], True, ink, 2, cv2.LINE_AA)
    else:
        cv2.circle(canvas, (int(sh_x), int(sh_y + 3 * s)), int(7 * s), acc, -1, cv2.LINE_AA)

    used_ai_head = False
    if char.head_image and os.path.exists(char.head_image):
        hi_img = cv2.imread(char.head_image)
        if hi_img is not None:
            pulse = 1.0 + (0.09 * mouth_open if mouth_open > 0.12 else 0.0)
            r_dyn = int(head_r * pulse)
            diam = r_dyn * 2
            hi_res = cv2.resize(hi_img, (diam, diam), interpolation=cv2.INTER_AREA)
            if mouth_open > 0.12:
                ang = math.sin(t * 14.0) * 4.5 * mouth_open
                M = cv2.getRotationMatrix2D((r_dyn, r_dyn), ang, 1.0)
                hi_res = cv2.warpAffine(hi_res, M, (diam, diam), borderValue=(255, 255, 255))
            mask = np.zeros((diam, diam), dtype=np.uint8)
            cv2.circle(mask, (r_dyn, r_dyn), r_dyn - 1, 255, -1, cv2.LINE_AA)
            y1, y2 = head_cy - r_dyn, head_cy + r_dyn
            x1, x2 = head_cx - r_dyn, head_cx + r_dyn
            if 0 <= x1 and x2 <= canvas.shape[1] and 0 <= y1 and y2 <= canvas.shape[0]:
                roi = canvas[y1:y2, x1:x2]
                roi[mask > 0] = hi_res[mask > 0]
                cv2.circle(canvas, (head_cx, head_cy), r_dyn, ink, lw, cv2.LINE_AA)
                used_ai_head = True
    if not used_ai_head:
        cv2.circle(canvas, (head_cx, head_cy), head_r, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.ellipse(canvas, (head_cx - int(3 * f * s), head_cy + int(5 * s)), (head_r - 3, head_r - 4), 0, 15, 165, (238, 240, 248), -1, cv2.LINE_AA)
        cv2.circle(canvas, (head_cx, head_cy), head_r, ink, lw, cv2.LINE_AA)

    if not used_ai_head and char.hair_style == "spiky":
        pts = np.array([
            [head_cx - int(19 * s), head_cy - head_r + int(6 * s)],
            [head_cx - int(24 * s), head_cy - head_r - int(18 * s)],
            [head_cx - int(8 * s), head_cy - head_r - int(4 * s)],
            [head_cx + int(2 * s), head_cy - head_r - int(24 * s)],
            [head_cx + int(11 * s), head_cy - head_r - int(5 * s)],
            [head_cx + int(24 * s), head_cy - head_r - int(17 * s)],
            [head_cx + int(19 * s), head_cy - head_r + int(5 * s)],
        ], np.int32)
        cv2.polylines(canvas, [pts], False, ink, max(3, lw - 1), cv2.LINE_AA)
    elif not used_ai_head and char.hair_style == "cap":
        cv2.ellipse(canvas, (head_cx, head_cy - int(head_r * 0.48)), (head_r + int(2 * s), int(head_r * 0.62)), 0, 180, 360, acc, -1, cv2.LINE_AA)
        cv2.ellipse(canvas, (head_cx, head_cy - int(head_r * 0.48)), (head_r + int(2 * s), int(head_r * 0.62)), 0, 180, 360, ink, max(3, lw - 2), cv2.LINE_AA)
        cv2.line(canvas, (head_cx - int(10 * f * s), head_cy - int(head_r * 0.45)), (head_cx + int((head_r + 18) * f * s), head_cy - int(head_r * 0.45)), ink, lw, cv2.LINE_AA)
    elif not used_ai_head and char.hair_style == "side_part":
        cv2.ellipse(canvas, (head_cx - int(4 * f * s), head_cy - head_r + int(2 * s)), (int(22 * s), int(11 * s)), -12 * f, 180, 360, ink, -1, cv2.LINE_AA)

    fx_off = int(9 * f * s)
    eye_y = head_cy - int(5 * s)
    e1_x, e2_x = head_cx + fx_off - int(9 * s), head_cx + fx_off + int(9 * s)
    is_blinking = (t % 3.4) > 3.28

    if expr in ("happy", "excited", "proud"):
        cv2.ellipse(canvas, (e1_x - int(3 * s), eye_y + int(11 * s)), (int(5 * s), int(3 * s)), 0, 0, 360, (195, 195, 255), -1, cv2.LINE_AA)
        cv2.ellipse(canvas, (e2_x + int(3 * s), eye_y + int(11 * s)), (int(5 * s), int(3 * s)), 0, 0, 360, (195, 195, 255), -1, cv2.LINE_AA)

    if used_ai_head:
        pass
    elif is_blinking and expr not in ("shocked", "excited"):
        for ex in (e1_x, e2_x):
            cv2.line(canvas, (ex - int(5 * s), eye_y), (ex + int(5 * s), eye_y), ink, 3, cv2.LINE_AA)
    elif expr == "shocked":
        for ex in (e1_x, e2_x):
            cv2.circle(canvas, (ex, eye_y), int(7.5 * s), (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(canvas, (ex, eye_y), int(7.5 * s), ink, 3, cv2.LINE_AA)
            cv2.circle(canvas, (ex, eye_y), int(2.2 * s), ink, -1, cv2.LINE_AA)
    elif expr in ("happy", "excited"):
        for ex in (e1_x, e2_x):
            cv2.ellipse(canvas, (ex, eye_y + int(2 * s)), (int(6 * s), int(5 * s)), 0, 180, 360, ink, 3, cv2.LINE_AA)
    elif expr == "tired":
        for ex in (e1_x, e2_x):
            cv2.line(canvas, (ex - int(6 * s), eye_y), (ex + int(6 * s), eye_y), ink, 3, cv2.LINE_AA)
            cv2.ellipse(canvas, (ex, eye_y + int(2 * s)), (int(5 * s), int(3 * s)), 0, 0, 180, ink, 2, cv2.LINE_AA)
    elif expr == "skeptical":
        for ex in (e1_x, e2_x):
            cv2.circle(canvas, (ex, eye_y), int(3.8 * s), ink, -1, cv2.LINE_AA)
        cv2.line(canvas, (e1_x - int(6 * s), eye_y - int(8 * s)), (e1_x + int(6 * s), eye_y - int(8 * s)), ink, 3, cv2.LINE_AA)
        cv2.line(canvas, (e2_x - int(6 * s), eye_y - int(12 * s)), (e2_x + int(6 * s), eye_y - int(9 * s)), ink, 3, cv2.LINE_AA)
    else:
        for ex in (e1_x, e2_x):
            cv2.circle(canvas, (ex, eye_y), int(4 * s), ink, -1, cv2.LINE_AA)

    if not used_ai_head and char.accessory == "glasses":
        for ex in (e1_x, e2_x):
            cv2.circle(canvas, (ex, eye_y), int(9 * s), ink, 2, cv2.LINE_AA)
        cv2.line(canvas, (e1_x + int(9 * s), eye_y), (e2_x - int(9 * s), eye_y), ink, 2, cv2.LINE_AA)

    mx, my = head_cx + fx_off, head_cy + int(14 * s)
    if used_ai_head:
        pass
    elif mouth_open > 0.12:
        mh, mw = int(lerp(4, 13, mouth_open) * s), int(lerp(7, 12, mouth_open) * s)
        cv2.ellipse(canvas, (mx, my), (mw, mh), 0, 0, 360, (55, 42, 58), -1, cv2.LINE_AA)
        cv2.ellipse(canvas, (mx, my), (mw, mh), 0, 0, 360, ink, 2, cv2.LINE_AA)
        if mh > 6:
            cv2.ellipse(canvas, (mx, my + int(mh * 0.45)), (int(mw * 0.55), int(mh * 0.36)), 0, 0, 360, (115, 115, 235), -1, cv2.LINE_AA)
    elif not used_ai_head and expr in ("happy", "excited", "proud"):
        cv2.ellipse(canvas, (mx, my - int(2 * s)), (int(9 * s), int(6 * s)), 0, 15, 165, ink, 3, cv2.LINE_AA)
    elif not used_ai_head and expr == "shocked":
        cv2.circle(canvas, (mx, my), int(6 * s), ink, 3, cv2.LINE_AA)
    elif not used_ai_head and expr in ("tired", "angry"):
        cv2.ellipse(canvas, (mx, my + int(5 * s)), (int(8 * s), int(5 * s)), 0, 195, 345, ink, 3, cv2.LINE_AA)
    elif not used_ai_head:
        cv2.line(canvas, (mx - int(7 * s), my), (mx + int(7 * s), my), ink, 3, cv2.LINE_AA)

    cv2.line(canvas, (int(sh_x), int(sh_y)), (int(r_elb[0]), int(r_elb[1])), ink, lw, cv2.LINE_AA)
    cv2.line(canvas, (int(r_elb[0]), int(r_elb[1])), (int(r_hand[0]), int(r_hand[1])), ink, lw, cv2.LINE_AA)
    cv2.circle(canvas, (int(r_hand[0]), int(r_hand[1])), int(5.5 * s), (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(canvas, (int(r_hand[0]), int(r_hand[1])), int(5.5 * s), ink, 2, cv2.LINE_AA)

    if prop in ("chai_cup", "coffee_mug"):
        hx, hy = int(r_hand[0]), int(r_hand[1])
        cw, ch = int(17 * s), int(22 * s)
        cv2.rectangle(canvas, (hx - cw // 2, hy - ch), (hx + cw // 2, hy), (245, 240, 228), -1, cv2.LINE_AA)
        cv2.rectangle(canvas, (hx - cw // 2, hy - ch), (hx + cw // 2, hy), ink, 2, cv2.LINE_AA)
        cv2.rectangle(canvas, (hx - cw // 2 + 2, hy - ch + 2), (hx + cw // 2 - 2, hy - ch + 7), (75, 118, 178), -1)
        for k in range(3):
            phase = (t * 2.5 + k * 0.75) % 1.0
            sx = hx - int(5 * s) + k * int(5 * s) + int(math.sin(t * 6 + k) * 3)
            sy = hy - ch - int(6 + phase * 24 * s)
            cv2.circle(canvas, (sx, sy), max(2, int((1 - phase) * 4.5 * s)), (225, 230, 238), -1, cv2.LINE_AA)

    if fx:
        fx_x = head_cx + int(36 * f * s)
        fx_y = head_cy - head_r - int(14 * s)
        pop = 1.0 + 0.14 * math.sin(t * 10.0)
        if fx == "exclamation":
            cv2.rectangle(canvas, (fx_x - 4, fx_y - int(26 * pop)), (fx_x + 4, fx_y - 6), (40, 55, 235), -1, cv2.LINE_AA)
            cv2.circle(canvas, (fx_x, fx_y + 4), 5, (40, 55, 235), -1, cv2.LINE_AA)
        elif fx == "sweat":
            pts = np.array([[fx_x, fx_y - int(14 * s)], [fx_x - int(7 * s), fx_y + int(4 * s)], [fx_x + int(7 * s), fx_y + int(4 * s)]], np.int32)
            cv2.fillPoly(canvas, [pts], (245, 195, 95), cv2.LINE_AA)
            cv2.circle(canvas, (fx_x, fx_y + int(4 * s)), int(7 * s), (245, 195, 95), -1, cv2.LINE_AA)
        elif fx == "lightbulb":
            cv2.circle(canvas, (fx_x, fx_y - int(12 * s)), int(13 * s), (85, 228, 255), -1, cv2.LINE_AA)
            cv2.circle(canvas, (fx_x, fx_y - int(12 * s)), int(13 * s), ink, 2, cv2.LINE_AA)
            for ang in range(0, 360, 45):
                r1, r2 = int(17 * s), int(25 * s)
                cv2.line(
                    canvas,
                    (fx_x + int(math.cos(math.radians(ang)) * r1), fx_y - int(12 * s) + int(math.sin(math.radians(ang)) * r1)),
                    (fx_x + int(math.cos(math.radians(ang)) * r2), fx_y - int(12 * s) + int(math.sin(math.radians(ang)) * r2)),
                    (60, 200, 255), 3, cv2.LINE_AA,
                )
        elif fx == "sparkles":
            for dx, dy, sz in [(-14, -18, 9), (15, -8, 7), (0, -30, 8)]:
                px, py = fx_x + dx, fx_y + dy
                sz = int(sz * pop)
                cv2.line(canvas, (px - sz, py), (px + sz, py), (60, 205, 255), 3, cv2.LINE_AA)
                cv2.line(canvas, (px, py - sz), (px, py + sz), (60, 205, 255), 3, cv2.LINE_AA)

    return head_cx, head_cy - head_r - int(18 * s)


# ---------------------------------------------------------------------------
# Speech Bubbles (Shorts-Optimized Upper Safe Zone!)
# ---------------------------------------------------------------------------
def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_speech_bubble(
    frame_rgb: np.ndarray,
    text: str,
    anchor_x: int,
    anchor_y: int,
    lang: str = "en",
    accent_rgb: Tuple[int, int, int] = (40, 110, 230),
    pop_scale: float = 1.0,
) -> np.ndarray:
    h, w = frame_rgb.shape[:2]
    is_portrait = h > w

    pil_img = Image.fromarray(frame_rgb)
    draw = ImageDraw.Draw(pil_img)

    font_path = find_font(lang)
    base_fs = int(w * 0.052) if is_portrait else 28
    font_size = max(18, int(base_fs * clamp(pop_scale, 0.55, 1.08)))
    font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()

    max_wrap = int(w * 0.76) if is_portrait else 430
    lines = _wrap_text(draw, text, font, max_wrap)
    lhs, max_lw = [], 0
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        max_lw = max(max_lw, bb[2] - bb[0])
        lhs.append(bb[3] - bb[1])

    pad_x, pad_y, gap = 28, 22, 12
    bw = max_lw + pad_x * 2
    bh = sum(lhs) + gap * max(0, len(lines) - 1) + pad_y * 2

    if is_portrait:
        bx = int(clamp((w - bw) // 2, 28, w - bw - 28))
        by = int(h * 0.115)
        draw.rounded_rectangle([bx + 6, by + 7, bx + bw + 6, by + bh + 7], radius=26, fill=(140, 148, 165))
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=26, fill=(255, 255, 255), outline=(28, 30, 38), width=5)
        draw.rounded_rectangle([bx + 20, by + 5, bx + bw - 20, by + 12], radius=4, fill=accent_rgb)
        tx = int(clamp(anchor_x, bx + 48, bx + bw - 48))
        tail = [(tx - 16, by + bh - 2), (tx + 16, by + bh - 2), (int(clamp(anchor_x, bx + 20, bx + bw - 20)), by + bh + 34)]
        draw.polygon(tail, fill=(255, 255, 255))
        draw.line([tail[0], tail[2], tail[1]], fill=(28, 30, 38), width=5)
    else:
        bx = int(clamp(anchor_x - bw // 2, 24, w - bw - 24))
        by = int(clamp(anchor_y - bh - 34, 18, h - bh - 80))
        draw.rounded_rectangle([bx + 5, by + 6, bx + bw + 5, by + bh + 6], radius=22, fill=(140, 148, 165))
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=22, fill=(255, 255, 255), outline=(28, 30, 38), width=4)
        draw.rounded_rectangle([bx + 16, by + 4, bx + bw - 16, by + 9], radius=3, fill=accent_rgb)
        tx = int(clamp(anchor_x, bx + 30, bx + bw - 30))
        tail = [(tx - 12, by + bh - 2), (tx + 12, by + bh - 2), (int(clamp(anchor_x, bx - 25, bx + bw + 25)), by + bh + 22)]
        draw.polygon(tail, fill=(255, 255, 255))
        draw.line([tail[0], tail[2], tail[1]], fill=(28, 30, 38), width=4)

    ty = by + pad_y
    for i, ln in enumerate(lines):
        draw.text((bx + pad_x, ty), ln, font=font, fill=(22, 24, 30))
        ty += lhs[i] + gap

    return np.array(pil_img)


# ---------------------------------------------------------------------------
# Main Scene Engine (Defaults to 9:16 Shorts: 720x1280, zero watermarks)
# ---------------------------------------------------------------------------
class AnimationScene:
    def __init__(
        self,
        width: int = 720,
        height: int = 1280,
        fps: int = 30,
        background: str = "auto",
        background_image: Optional[str] = None,
        title: str = "",
        title_lang: str = "en",
    ):
        self.width = width
        self.height = height
        self.fps = fps
        self.background = background
        self.background_image = background_image
        self.title = title
        self.title_lang = title_lang
        self.characters: Dict[str, Character] = {}
        self.dialogues: List[DialogueLine] = []
        self.camera_keyframes: List[CameraKeyframe] = []
        self.overlays: List[StoryOverlay] = []

    def add_character(self, char: Character) -> None:
        self.characters[char.name] = char

    def add_dialogue(self, line: DialogueLine) -> None:
        self.dialogues.append(line)

    def add_camera_keyframe(self, kf: CameraKeyframe) -> None:
        self.camera_keyframes.append(kf)
        self.camera_keyframes.sort(key=lambda k: k.time)

    def add_overlay(self, overlay: StoryOverlay) -> None:
        self.overlays.append(overlay)

    def _sample_camera(self, t: float) -> Tuple[float, float, float]:
        if not self.camera_keyframes:
            return self.width / 2, self.height / 2, 1.0
        if t <= self.camera_keyframes[0].time:
            k = self.camera_keyframes[0]
            return k.center_x, k.center_y, k.zoom
        for i in range(len(self.camera_keyframes) - 1):
            a, b = self.camera_keyframes[i], self.camera_keyframes[i + 1]
            if a.time <= t <= b.time:
                u = apply_easing((t - a.time) / max(1e-4, b.time - a.time), b.easing)
                return lerp(a.center_x, b.center_x, u), lerp(a.center_y, b.center_y, u), lerp(a.zoom, b.zoom, u)
        k = self.camera_keyframes[-1]
        return k.center_x, k.center_y, k.zoom

    def _apply_camera(self, frame: np.ndarray, cx: float, cy: float, zoom: float) -> np.ndarray:
        if abs(zoom - 1.0) < 1e-3 and abs(cx - self.width / 2) < 1.0 and abs(cy - self.height / 2) < 1.0:
            return frame
        cw, ch = self.width / zoom, self.height / zoom
        x1 = int(clamp(cx - cw / 2, 0, self.width - cw))
        y1 = int(clamp(cy - ch / 2, 0, self.height - ch))
        return cv2.resize(frame[y1 : int(y1 + ch), x1 : int(x1 + cw)], (self.width, self.height), interpolation=cv2.INTER_LINEAR)

    def render(self, output_mp4: str, audio_wav: Optional[str] = None, duration: Optional[float] = None, karaoke_captions: bool = False) -> str:
        analyzer = AudioAnalyzer(audio_wav, self.fps)
        total_dur = duration if duration is not None else max(
            analyzer.duration,
            max((d.end_time for d in self.dialogues), default=5.0),
        )
        n_frames = max(1, int(math.ceil(total_dur * self.fps)))
        if self.background_image and os.path.exists(self.background_image):
            base_bg = load_cover_image(self.background_image, self.width, self.height)
            resolved_theme = "custom_image"
        elif self.background == "auto":
            resolved_theme = detect_story_theme(self.dialogues, fallback_seed=self.title)
            base_bg = build_static_background(self.width, self.height, resolved_theme)
        else:
            resolved_theme = self.background
            base_bg = build_static_background(self.width, self.height, resolved_theme)
        is_portrait = self.height > self.width
        floor_y = int(self.height * (0.74 if is_portrait else 0.77))

        os.makedirs(os.path.dirname(os.path.abspath(output_mp4)), exist_ok=True)
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{self.width}x{self.height}", "-pix_fmt", "rgb24",
            "-r", str(self.fps), "-i", "-",
        ]
        if audio_wav and os.path.exists(audio_wav):
            cmd += ["-i", audio_wav, "-c:a", "aac", "-b:a", "192k", "-shortest"]
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "18", output_mp4]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        for fi in range(n_frames):
            t = fi / self.fps
            frame_bgr = base_bg.copy()

            if resolved_theme == "train":
                wx1, wy1, wx2, wy2 = int(self.width * 0.08), int(self.height * 0.28), int(self.width * 0.92), int(self.height * 0.50)
                win_w = wx2 - wx1
                for p_i in range(3):
                    px = wx2 - int(((t * 340 + p_i * (win_w / 2.2)) % (win_w + 40)))
                    if wx1 + 6 < px < wx2 - 6:
                        cv2.line(frame_bgr, (px, wy1 + 6), (px, wy2 - 6), (72, 74, 82), 5, cv2.LINE_AA)
                        cv2.line(frame_bgr, (px - 10, wy1 + 20), (px + 10, wy1 + 20), (72, 74, 82), 3, cv2.LINE_AA)

            if resolved_theme in ("chai_corner", "chai_tapri"):
                tcx = int(self.width * 0.50) if is_portrait else int(self.width * 0.83)
                ty = floor_y - int(self.height * 0.085)
                for k in range(3):
                    ph = (t * 0.9 + k * 0.33) % 1.0
                    sx = tcx - 42 + int(math.sin(t * 3 + k * 2) * 8)
                    sy = ty - 46 - int(ph * 60)
                    cv2.circle(frame_bgr, (sx, sy), max(2, int((1 - ph) * 9)), (238, 242, 248), -1, cv2.LINE_AA)

            for ov in self.overlays:
                draw_story_overlay(frame_bgr, ov, t)

            active_line = next((d for d in self.dialogues if d.start_time <= t <= d.end_time), None)
            audio_lvl = analyzer.get_level(fi)
            anchors: Dict[str, Tuple[int, int]] = {}

            for name, char in self.characters.items():
                pose, expr, fx, prop = char.sample(t)
                mouth = audio_lvl if (active_line and active_line.speaker == name) else 0.0
                anchors[name] = draw_stick_figure(frame_bgr, char, pose, expr, mouth, t, fx, prop)

            cx, cy, zoom = self._sample_camera(t)
            frame_bgr = self._apply_camera(frame_bgr, cx, cy, zoom)
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

            if active_line and active_line.speaker in anchors:
                hx, hy = anchors[active_line.speaker]
                cw, ch = self.width / zoom, self.height / zoom
                x1 = clamp(cx - cw / 2, 0, self.width - cw)
                y1 = clamp(cy - ch / 2, 0, self.height - ch)
                sx, sy = int((hx - x1) * zoom), int((hy - y1) * zoom)
                sp = self.characters[active_line.speaker]
                acc_rgb = (sp.accent_color[2], sp.accent_color[1], sp.accent_color[0])
                pop_s = apply_easing(clamp((t - active_line.start_time) / 0.16, 0.0, 1.0), "ease_out_back")
                frame_rgb = draw_speech_bubble(frame_rgb, active_line.text, sx, sy, lang=active_line.lang, accent_rgb=acc_rgb, pop_scale=pop_s)
                if karaoke_captions:
                    prog = clamp((t - active_line.start_time) / max(0.05, active_line.end_time - active_line.start_time), 0.0, 1.0)
                    frame_rgb = draw_karaoke_caption(frame_rgb, active_line.text, prog, lang=active_line.lang)

            if self.title:
                pil_img = Image.fromarray(frame_rgb)
                d = ImageDraw.Draw(pil_img)
                fp = find_font(self.title_lang)
                fnt = ImageFont.truetype(fp, 20) if fp else ImageFont.load_default()
                bb = d.textbbox((0, 0), self.title, font=fnt)
                d.rounded_rectangle([20, 18, 20 + bb[2] - bb[0] + 28, 18 + bb[3] - bb[1] + 16], radius=12, fill=(30, 34, 44))
                d.text((34, 24), self.title, font=fnt, fill=(255, 255, 255))
                frame_rgb = np.array(pil_img)

            proc.stdin.write(frame_rgb.tobytes())

        proc.stdin.close()
        proc.wait()
        stderr = proc.stderr.read()
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg failed: {stderr.decode('utf-8', errors='ignore')}")
        return output_mp4


# ---------------------------------------------------------------------------
# Auto-Choreographer (Hindi & English) — Zero Manual Keyframes Needed!
# ---------------------------------------------------------------------------
def _classify_beat(text: str):
    low = text.lower()
    if any(k in low for k in ("chai", "tea", "coffee", "चाय", "कॉफी", "अदरक")):
        return ("sip_chai", "happy", "sparkles", "idle", "skeptical", None, "chai_cup", 1.06)
    if any(k in low for k in ("broke", "server", "fire", "stop", "wrong", "job", "fired", "died", "crash", "गई", "खत्म", "खतरा", "डर", "गलत", "पागल", "रुक")):
        return ("shocked", "shocked", "exclamation", "shocked", "shocked", "sweat", None, 1.18)
    if any(k in low for k in ("idea", "fix", "fixed", "plan", "genius", "solved", "आइडिया", "जुगाड़", "मिल गया", "तैयार", "समाधान")):
        return ("talk_1", "excited", "lightbulb", "think", "happy", None, None, 1.10)
    if any(k in low for k in ("win", "yay", "nice", "awesome", "great", "party", "vacation", "goa", "six", "वाह", "बढ़िया", "मस्त", "मज़ा", "छुट्टी", "जीत", "गोवा")):
        return ("celebrate", "excited", "sparkles", "proud", "happy", None, None, 1.12)
    if any(k in low for k in ("sigh", "ugh", "tired", "sorry", "forgot", "oops", "bhul", "अरे", "थक", "भूल", "माफ़", "टेंशन", "दुखी")):
        return ("slump", "tired", "sweat", "facepalm", "tired", "sweat", None, 1.14)
    if any(k in low for k in ("laugh", "haha", "joke", "meme", "हँस", "मज़ाक", "मेमे")):
        return ("proud", "happy", "sparkles", "shrug", "skeptical", None, None, 1.08)
    if "?" in text:
        return ("talk_2", "skeptical", None, "think", "normal", None, None, 1.06)
    if "!" in text:
        return ("point", "excited", "exclamation", "shocked", "normal", None, None, 1.14)
    return ("talk_1", "normal", None, "idle", "normal", None, None, 1.0)


def auto_choreograph(scene: "AnimationScene") -> "AnimationScene":
    if not scene.dialogues or not scene.characters:
        return scene

    names = list(scene.characters.keys())
    cx_mid = scene.width / 2
    cy_mid = scene.height / 2

    for idx, line in enumerate(scene.dialogues):
        sp_pose, sp_expr, sp_fx, li_pose, li_expr, li_fx, prop, zoom = _classify_beat(line.text)
        if sp_pose == "talk_1" and idx % 2 == 1:
            sp_pose = "talk_2"

        t = line.start_time
        sp_char = scene.characters.get(line.speaker)
        if sp_char:
            sp_char.add_keyframe(CharacterKeyframe(
                time=t, pose_name=sp_pose, expression=sp_expr,
                fx=sp_fx, prop=prop, easing="ease_out_back",
            ))

        for other_name in names:
            if other_name != line.speaker:
                scene.characters[other_name].add_keyframe(CharacterKeyframe(
                    time=t, pose_name=li_pose, expression=li_expr,
                    fx=li_fx, easing="ease_in_out",
                ))

        if sp_char and zoom > 1.02:
            focus_x = lerp(cx_mid, sp_char.x, 0.35)
            focus_y = lerp(cy_mid, scene.height * 0.56, 0.25)
        else:
            focus_x, focus_y = cx_mid, cy_mid
        scene.add_camera_keyframe(CameraKeyframe(
            time=t, center_x=focus_x, center_y=focus_y,
            zoom=zoom, easing="ease_out_back" if zoom >= 1.12 else "ease_in_out",
        ))

    return scene


# ---------------------------------------------------------------------------
# Automatic Story Cast Generator (Unique Characters Every Story!)
# ---------------------------------------------------------------------------
_ACCENT_PALETTES_BGR = [
    (235, 115, 35),
    (55, 115, 240),
    (165, 145, 35),
    (185, 85, 215),
    (75, 175, 95),
    (65, 185, 245),
    (215, 95, 125),
]

_SHIRT_PALETTES_BGR = [
    (225, 165, 105),
    (110, 145, 235),
    (185, 185, 115),
    (210, 145, 215),
    (135, 195, 145),
    (125, 200, 240),
    (205, 155, 165),
]


def generate_story_cast(
    speaker_names: List[str],
    width: int = 720,
    height: int = 1280,
    seed: Optional[int] = None,
) -> List[Character]:
    rng = np.random.default_rng(seed)
    is_portrait = height > width
    floor_y = int(height * (0.74 if is_portrait else 0.77))
    n = max(1, len(speaker_names))

    if n == 1:
        xs = [width * 0.50]
    elif n == 2:
        xs = [width * 0.26, width * 0.74]
    else:
        xs = [width * (0.18 + i * (0.64 / (n - 1))) for i in range(n)]

    hair_pool = ["spiky", "cap", "side_part", "none"]
    acc_pool = ["glasses", "tie", "none"]
    idx_order = rng.permutation(len(_ACCENT_PALETTES_BGR))
    hair_order = rng.permutation(len(hair_pool))

    cast: List[Character] = []
    for i, name in enumerate(speaker_names):
        c_idx = int(idx_order[i % len(idx_order)])
        h_style = hair_pool[int(hair_order[i % len(hair_pool)])]
        accessory = acc_pool[int(rng.integers(0, len(acc_pool)))]
        facing = 1 if i < n / 2 else -1
        scale = float(rng.uniform(1.08, 1.18)) if is_portrait else float(rng.uniform(1.06, 1.16))
        cast.append(Character(
            name=name,
            x=float(xs[i]),
            y=float(floor_y),
            facing=facing,
            scale=scale,
            accent_color=_ACCENT_PALETTES_BGR[c_idx],
            shirt_color=_SHIRT_PALETTES_BGR[c_idx],
            hair_style=h_style,
            accessory=accessory,
            line_width=7,
        ))
    return cast


# ---------------------------------------------------------------------------
# Word-by-Word Karaoke Captions (Shorts Retention!) + Auto Thumbnail Export
# ---------------------------------------------------------------------------
def draw_karaoke_caption(
    frame_rgb: np.ndarray,
    text: str,
    progress: float,
    lang: str = "en",
    highlight_rgb: Tuple[int, int, int] = (255, 225, 65),
) -> np.ndarray:
    h, w = frame_rgb.shape[:2]
    words = text.split()
    if not words:
        return frame_rgb
    active_idx = min(len(words) - 1, max(0, int(progress * len(words))))

    pil_img = Image.fromarray(frame_rgb)
    draw = ImageDraw.Draw(pil_img)
    fp = find_font(lang)
    fs = int(w * 0.056) if h > w else 30
    font = ImageFont.truetype(fp, fs) if fp else ImageFont.load_default()

    win_size = 4
    start_w = (active_idx // win_size) * win_size
    chunk = words[start_w : start_w + win_size]
    rel_active = active_idx - start_w

    widths = [draw.textbbox((0, 0), wd, font=font)[2] for wd in chunk]
    space_w = int(fs * 0.34)
    total_w = sum(widths) + space_w * max(0, len(chunk) - 1)
    cx = (w - total_w) // 2
    cy = int(h * (0.855 if h > w else 0.875))

    pad_x, pad_y = 22, 12
    draw.rounded_rectangle([cx - pad_x, cy - pad_y, cx + total_w + pad_x, cy + fs + pad_y + 4], radius=18, fill=(20, 22, 30))

    cur_x = cx
    for i, wd in enumerate(chunk):
        col = highlight_rgb if i == rel_active else (255, 255, 255)
        draw.text((cur_x, cy), wd, font=font, fill=col)
        cur_x += widths[i] + space_w
    return np.array(pil_img)


def save_auto_thumbnail(mp4_path: str, out_png: str, hook_text: str = "", lang: str = "en") -> str:
    cap = cv2.VideoCapture(mp4_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, min(max(0, total - 1), int(total * 0.08)))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        return ""
    if hook_text:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil = Image.fromarray(rgb)
        d = ImageDraw.Draw(pil)
        fp = find_font(lang)
        fnt = ImageFont.truetype(fp, int(frame.shape[1] * 0.072)) if fp else ImageFont.load_default()
        bb = d.textbbox((0, 0), hook_text, font=fnt)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        x = (frame.shape[1] - tw) // 2
        y = int(frame.shape[0] * 0.03)
        d.rounded_rectangle([x - 18, y - 8, x + tw + 18, y + th + 14], radius=16, fill=(225, 48, 48))
        d.text((x, y), hook_text, font=fnt, fill=(255, 255, 255))
        frame = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    cv2.imwrite(out_png, frame)
    return out_png
