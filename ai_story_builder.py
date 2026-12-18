"""
Fully Automated AI Stickman Shorts Studio — 100% Gemini Live Edition
- Zero pre-built scripts
- Zero watermarked AI background downloads
- Automatically scans `backgrounds/` folder for any custom PNG/JPG/WEBP files
- Forces Gemini to ONLY write stories that match an available background
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import edge_tts

from sound_fx import mix_audio_with_sfx_and_bgm
from stick_animator import (
    AnimationScene,
    CameraKeyframe,
    Character,
    CharacterKeyframe,
    DialogueLine,
    auto_choreograph,
    generate_story_cast,
    lerp,
    save_auto_thumbnail,
)

VOICE_POOL = {
    "en": ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AriaNeural"],
    "hi": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi-IN-AaravNeural"],
}

# Built-in clean vector scenes inside stick_animator.py
BUILTIN_BACKGROUNDS: Dict[str, str] = {
    "office": "modern office with sunset window, desk, and coding monitor",
    "chai_tapri": "Indian roadside chai stall with chalkboard menu, lights, and kettle",
    "space": "outer space moon surface with stars, ringed planet, and Earth",
    "train": "moving express train coach interior with sunset window",
    "school": "bright classroom with green chalkboard",
    "beach": "sunny tropical beach with ocean waves and sand",
    "city_night": "city street at night with glowing buildings and moon",
    "jungle": "green forest/jungle clearing with tall trees",
    "cricket": "cricket stadium pitch with floodlights and stumps",
}

CUSTOM_BG_DIR = Path("backgrounds")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

VALID_POSES = {
    "idle", "talk_1", "talk_2", "wave", "point", "shrug",
    "facepalm", "shocked", "celebrate", "think", "sip_chai", "proud", "slump",
}
VALID_EXPRS = {"normal", "happy", "excited", "shocked", "tired", "angry", "skeptical", "proud"}
VALID_FX = {"exclamation", "sweat", "lightbulb", "sparkles", None}
VALID_HAIR = {"spiky", "cap", "side_part", "none"}
VALID_ACC = {"glasses", "tie", "none"}

GEMINI_MODELS = (
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
)
GEMINI_HOST = "generativelanguage.googleapis.com"


def discover_backgrounds(bg_dir: Path = CUSTOM_BG_DIR) -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    Returns:
      - available_desc: {bg_key: description} for ALL built-in + custom file backgrounds
      - custom_files:   {bg_key: absolute_file_path} for custom files in backgrounds/
    """
    available_desc = dict(BUILTIN_BACKGROUNDS)
    custom_files: Dict[str, str] = {}
    if bg_dir.exists() and bg_dir.is_dir():
        for p in sorted(bg_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                key = p.stem.lower().replace(" ", "_")
                custom_files[key] = str(p.resolve())
                available_desc[key] = f"custom illustrated background image ({p.stem.replace('_', ' ').replace('-', ' ')})"
    return available_desc, custom_files


def rgb_to_bgr(rgb: Any, default: Tuple[int, int, int]) -> Tuple[int, int, int]:
    if isinstance(rgb, list) and len(rgb) == 3:
        return (int(rgb[2]), int(rgb[1]), int(rgb[0]))
    return default


def _parse_json_object(raw: str) -> Dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    s, e = cleaned.find("{"), cleaned.rfind("}") + 1
    if s == -1 or e <= s:
        raise ValueError(f"No JSON object found in Gemini output: {raw[:200]}")
    return json.loads(cleaned[s:e])


def generate_full_package_with_ai(
    story_prompt: str,
    lang: str,
    available_bgs: Dict[str, str],
) -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing. Add it to GitHub Secrets before running.")

    bg_keys = sorted(available_bgs.keys())
    bg_menu = "\n".join(f'  - "{k}": {available_bgs[k]}' for k in bg_keys)

    if lang == "hi":
        lang_guide = (
            "Write natural, super-relatable spoken Hinglish-flavored Hindi in Devanagari script "
            "(the way funny Indian friends actually talk—crisp punchy sentences, desi timing, no stiff textbook Hindi)."
        )
    else:
        lang_guide = (
            "Write sharp, snappy, conversational English comedy dialogue "
            "(dry sarcasm, fast banter, zero cringe clichés, zero textbook tone)."
        )

    premise_line = (
        f"Story premise: '{story_prompt}'. Pick the single best matching background from the list below."
        if story_prompt.strip()
        else (
            f"Choose ONE background from the list below, then invent a completely original, hilarious, "
            f"viral-worthy comedy story that takes place EXACTLY inside that setting. "
            f"Random creativity seed: {random.randint(100000, 999999)}."
        )
    )

    prompt = (
        f"You are a top viral YouTube Shorts 2D stick-figure comedy writer & director.\n"
        f"{premise_line}\n"
        f"{lang_guide}\n\n"
        f"ALLOWED BACKGROUNDS (you MUST pick ONE exact key for \"background\"):\n"
        f"{bg_menu}\n\n"
        f"CHARACTER CHEMISTRY:\n"
        f"- Character A: overconfident, impulsive, makes terribly funny excuses.\n"
        f"- Character B: brutally honest, sarcastic, constantly regretting being friends with A.\n\n"
        f"COMEDY STRUCTURE (EXACTLY 10 lines, ~30-40 seconds spoken):\n"
        f"- Line 1: Immediate shocking hook (drop straight into the disaster, NO greetings).\n"
        f"- Lines 2-4: Fast escalation where A justifies what they did.\n"
        f"- Lines 5-7: Absurd unexpected twist that makes things 10x worse.\n"
        f"- Lines 8-9: B completely loses it / deadpan disbelief.\n"
        f"- Line 10: Killer laugh-out-loud punchline.\n\n"
        f"Return ONLY valid JSON with these exact keys:\n"
        f'- "background": MUST be exactly one of {bg_keys}\n'
        f'- "title": viral curiosity-gap YouTube Short title (<60 chars)\n'
        f'- "description": punchy 2-sentence YouTube description\n'
        f'- "hashtags": list of 5 relevant hashtags\n'
        f'- "thumbnail_hook": 2-4 word loud dramatic hook text\n'
        f'- "characters": 2 objects with "id" ("A"|"B"), "name", '
        f'"shirt_rgb" [R,G,B], "accent_rgb" [R,G,B], "hair_style" ({sorted(VALID_HAIR)}), "accessory" ({sorted(VALID_ACC)})\n'
        f'- "lines": 10 objects with "speaker" ("A"|"B"), "text" (6-16 words max, snappy!), '
        f'"pose" ({sorted(VALID_POSES)}), "expression" ({sorted(VALID_EXPRS)}), '
        f'"fx" ("exclamation"|"sweat"|"lightbulb"|"sparkles"|null), '
        f'"prop" ("chai_cup"|null), "zoom" (1.0 to 1.24)'
    )

    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        },
    }).encode("utf-8")

    errors: List[str] = []
    for attempt in range(1, 3):
        for model in GEMINI_MODELS:
            url = "https" + f"://{GEMINI_HOST}/v1beta/models/{model}:generateContent"
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw = data["candidates"][0]["content"]["parts"][0]["text"]
                obj = _parse_json_object(raw)
                if "characters" in obj and isinstance(obj.get("lines"), list) and len(obj["lines"]) >= 6:
                    chosen_bg = str(obj.get("background", "")).strip().lower()
                    if chosen_bg not in available_bgs:
                        chosen_bg = random.choice(bg_keys)
                    obj["background"] = chosen_bg
                    print(f"SUCCESS: {model} (attempt {attempt}) | bg='{chosen_bg}' | Title: {obj.get('title', '')}")
                    return obj
                errors.append(f"{model} (attempt {attempt}): incomplete JSON")
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="ignore")[:220]
                errors.append(f"{model} (attempt {attempt}): HTTP {exc.code} — {err_body}")
            except Exception as exc:
                errors.append(f"{model} (attempt {attempt}): {exc}")
        if attempt < 2:
            time.sleep(8)

    raise RuntimeError("All Gemini models failed (no fallback script used):\n" + "\n".join(errors))


async def synthesize_timed_audio(items: List[Dict[str, Any]], lang: str, output_wav: str) -> List[DialogueLine]:
    pool = VOICE_POOL.get(lang, VOICE_POOL["en"])
    speakers = sorted({it["speaker"] for it in items})
    voice_for = {spk: pool[i % len(pool)] for i, spk in enumerate(speakers)}
    os.makedirs("temp_ai_audio", exist_ok=True)
    wav_parts, timed, cursor = [], [], 0.0

    for i, it in enumerate(items):
        spk, text = it["speaker"], it["text"]
        mp3_p, wav_p = f"temp_ai_audio/line_{i:02d}.mp3", f"temp_ai_audio/line_{i:02d}.wav"
        await edge_tts.Communicate(text=text, voice=voice_for[spk], rate="+7%").save(mp3_p)
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_p, "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", wav_p],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        dur = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", wav_p],
            text=True,
        ).strip())
        timed.append(DialogueLine(speaker=spk, text=text, start_time=cursor, end_time=cursor + dur, lang=lang))
        cursor += dur
        wav_parts.append(wav_p)

    list_file = "temp_ai_audio/list.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for p in wav_parts:
            f.write(f"file '{os.path.abspath(p)}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", output_wav],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return timed


def collect_sfx_events(scene: AnimationScene) -> List[Tuple[float, str]]:
    events: List[Tuple[float, str]] = []
    for dl in scene.dialogues:
        events.append((dl.start_time, "pop"))
        low = dl.text.lower()
        if any(k in low for k in ("broke", "stop", "wrong", "job", "panic", "गलत", "रुक", "गई", "डर", "दुश्मन", "बवाल")):
            events.append((dl.start_time + 0.05, "shock"))
        elif any(k in low for k in ("idea", "genius", "fix", "shortcut", "जुगाड़", "आइडिया", "वाह", "संभाल")):
            events.append((dl.start_time + 0.12, "ding"))
    for ck in scene.camera_keyframes:
        if ck.zoom >= 1.12:
            events.append((ck.time, "whoosh"))
    return events


def save_metadata(pkg: Dict[str, Any], out_mp4: str) -> None:
    stem = os.path.splitext(out_mp4)[0]
    tags = " ".join(pkg.get("hashtags", []))
    meta_json = stem + "_metadata.json"
    meta_txt = stem + "_title_description.txt"
    with open(meta_json, "w", encoding="utf-8") as f:
        json.dump(
            {
                "background": pkg.get("background", ""),
                "title": pkg.get("title", ""),
                "description": pkg.get("description", ""),
                "hashtags": pkg.get("hashtags", []),
                "thumbnail_hook": pkg.get("thumbnail_hook", ""),
            },
            f, ensure_ascii=False, indent=2,
        )
    with open(meta_txt, "w", encoding="utf-8") as f:
        f.write(f"TITLE:\n{pkg.get('title', '')}\n\nDESCRIPTION:\n{pkg.get('description', '')}\n\n{tags}\n")
    print("Saved metadata:", meta_txt, meta_json)


def apply_ai_direction_or_auto(scene: AnimationScene, items: List[Dict[str, Any]], timed: List[DialogueLine]) -> None:
    if not all("pose" in it for it in items):
        auto_choreograph(scene)
        return
    cx_mid, cy_mid = scene.width / 2, scene.height / 2
    for it, dl in zip(items, timed):
        pose = it.get("pose", "talk_1") if it.get("pose") in VALID_POSES else "talk_1"
        expr = it.get("expression", "normal") if it.get("expression") in VALID_EXPRS else "normal"
        fx = it.get("fx") if it.get("fx") in VALID_FX else None
        prop = "chai_cup" if it.get("prop") == "chai_cup" else None
        zoom = max(1.0, min(1.25, float(it.get("zoom", 1.0))))
        sp_char = scene.characters.get(dl.speaker)
        if sp_char:
            sp_char.add_keyframe(CharacterKeyframe(time=dl.start_time, pose_name=pose, expression=expr, fx=fx, prop=prop, easing="ease_out_back"))
        for oname, ch in scene.characters.items():
            if oname != dl.speaker:
                ch.add_keyframe(CharacterKeyframe(time=dl.start_time, pose_name="shocked" if expr == "shocked" else "idle", expression="shocked" if expr == "shocked" else "normal"))
        fx_x = lerp(cx_mid, sp_char.x, 0.35) if (sp_char and zoom > 1.03) else cx_mid
        fx_y = lerp(cy_mid, scene.height * 0.56, 0.25) if zoom > 1.03 else cy_mid
        scene.add_camera_keyframe(CameraKeyframe(time=dl.start_time, center_x=fx_x, center_y=fx_y, zoom=zoom, easing="ease_out_back"))


def main():
    parser = argparse.ArgumentParser(description="Pro AI Stickman Shorts Studio (Gemini Live)")
    parser.add_argument("--story", default="")
    parser.add_argument("--lang", choices=["en", "hi"], default="hi")
    parser.add_argument("--out", default="output_short_9x16.mp4")
    parser.add_argument("--background", default="", help="Optional: force a specific built-in or backgrounds/ key")
    parser.add_argument("--hd", action="store_true")
    parser.add_argument("--sfx", action="store_true", default=True)
    parser.add_argument("--karaoke", action="store_true", default=True)
    args = parser.parse_args()

    available_bgs, custom_files = discover_backgrounds(CUSTOM_BG_DIR)
    print(f"Available backgrounds ({len(available_bgs)}): {sorted(available_bgs.keys())}")
    if custom_files:
        print(f"Custom background files loaded: {sorted(custom_files.keys())}")

    pkg = generate_full_package_with_ai(args.story.strip(), args.lang, available_bgs)
    chosen_bg = args.background.strip().lower() or pkg["background"]
    if chosen_bg not in available_bgs:
        chosen_bg = pkg["background"]
    pkg["background"] = chosen_bg
    save_metadata(pkg, args.out)

    voice_wav = "temp_ai_audio/raw_voice.wav"
    timed = asyncio.run(synthesize_timed_audio(pkg["lines"], args.lang, voice_wav))

    bg_img = custom_files.get(chosen_bg)
    bg_theme = "studio" if bg_img else chosen_bg

    W, H = (1080, 1920) if args.hd else (720, 1280)
    floor_y = int(H * 0.74)
    scene = AnimationScene(
        width=W,
        height=H,
        fps=30,
        background=bg_theme,
        background_image=bg_img,
        title="",
    )

    chars = pkg.get("characters", [])
    if chars:
        n = len(chars)
        xs = [W * 0.26, W * 0.74] if n == 2 else [W * (0.18 + i * (0.64 / max(1, n - 1))) for i in range(n)]
        for i, cs in enumerate(chars):
            cid = cs.get("id", chr(65 + i))
            scene.add_character(Character(
                name=cid, x=float(xs[i]), y=float(floor_y),
                facing=1 if i < n / 2 else -1, scale=1.18 if i == 0 else 1.15,
                accent_color=rgb_to_bgr(cs.get("accent_rgb"), (235, 115, 35)),
                shirt_color=rgb_to_bgr(cs.get("shirt_rgb"), (225, 165, 105)),
                hair_style=cs.get("hair_style", "spiky") if cs.get("hair_style") in VALID_HAIR else "spiky",
                accessory=cs.get("accessory", "none") if cs.get("accessory") in VALID_ACC else "none",
                line_width=7,
            ))
    else:
        for ch in generate_story_cast(sorted({d.speaker for d in timed}), width=W, height=H):
            scene.add_character(ch)

    for dl in timed:
        scene.add_dialogue(dl)
    apply_ai_direction_or_auto(scene, pkg["lines"], timed)

    final_wav = voice_wav
    if args.sfx:
        final_wav = "temp_ai_audio/mixed_master.wav"
        mix_audio_with_sfx_and_bgm(voice_wav, collect_sfx_events(scene), final_wav)

    scene.render(args.out, audio_wav=final_wav, karaoke_captions=args.karaoke)
    thumb_path = os.path.splitext(args.out)[0] + "_thumbnail.png"
    save_auto_thumbnail(args.out, thumb_path, hook_text=pkg.get("thumbnail_hook", ""), lang=args.lang)
    print(f"DONE! bg='{chosen_bg}' | MP4: {args.out} | Thumbnail: {thumb_path}")


if __name__ == "__main__":
    main()
