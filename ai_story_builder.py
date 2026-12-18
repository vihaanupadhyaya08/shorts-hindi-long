"""
Fully Automated AI Stickman Shorts Studio — Hinglish & English Live Edition
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import subprocess
import time
import urllib.error
import urllib.request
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

GEMINI_HOST = "generativelanguage.googleapis.com"
GEMINI_MODELS = (
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
)

VOICE_POOL = {
    "en": ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AriaNeural"],
    "hi": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi-IN-AaravNeural"],
}

BUILTIN_BACKGROUNDS = [
    "office",
    "chai_tapri",
    "space",
    "train",
    "school",
    "beach",
    "city_night",
    "jungle",
    "cricket",
]

CUSTOM_BG_DIR = "backgrounds"
CUSTOM_BG_EXTS = (".png", ".jpg", ".jpeg", ".webp")

VALID_POSES = {
    "idle", "talk_1", "talk_2", "wave", "point", "shrug",
    "facepalm", "shocked", "celebrate", "think", "sip_chai", "proud", "slump",
}
VALID_EXPRS = {"normal", "happy", "excited", "shocked", "tired", "angry", "skeptical", "proud"}
VALID_FX = {"exclamation", "sweat", "lightbulb", "sparkles", None}
VALID_HAIR = {"spiky", "cap", "side_part", "none"}
VALID_ACC = {"glasses", "tie", "none"}


def discover_backgrounds() -> Dict[str, Optional[str]]:
    """Returns mapping of scene_name -> image_path (or None for built-in vector themes)."""
    available: Dict[str, Optional[str]] = {name: None for name in BUILTIN_BACKGROUNDS}
    if os.path.isdir(CUSTOM_BG_DIR):
        for fname in sorted(os.listdir(CUSTOM_BG_DIR)):
            low = fname.lower()
            if low.endswith(CUSTOM_BG_EXTS):
                key = os.path.splitext(fname)[0].strip().lower().replace(" ", "_")
                if key:
                    available[key] = os.path.join(CUSTOM_BG_DIR, fname)
    return available


def rgb_to_bgr(rgb: Any, default: Tuple[int, int, int]) -> Tuple[int, int, int]:
    if isinstance(rgb, list) and len(rgb) == 3:
        return (int(rgb[2]), int(rgb[1]), int(rgb[0]))
    return default


def strip_non_latin_if_hinglish(text: str) -> str:
    """Clean stray control/box glyphs from Hinglish strings."""
    return re.sub(r"[\u0900-\u097F]+", "", str(text)).strip()


def extract_json_object(raw: str) -> Dict[str, Any]:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    s, e = raw.find("{"), raw.rfind("}") + 1
    if s == -1 or e <= s:
        raise ValueError(f"No JSON object found in Gemini output: {raw[:220]}")
    return json.loads(raw[s:e])


def generate_full_package_with_ai(
    story_prompt: str,
    available_bgs: Dict[str, Optional[str]],
    lang: str = "hi",
) -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set! Add it in GitHub Repo Settings -> Secrets -> Actions."
        )

    bg_names = sorted(available_bgs.keys())
    bg_list_str = ", ".join(bg_names)

    if lang == "hi":
        lang_instruction = (
            "Write ALL text (title, description, thumbnail_hook, and every line's text) in "
            "natural, funny HINGLISH (Romanized Hindi written strictly with English A-Z letters, "
            "like 'Kaun ho aap?', 'Arre bhai yeh kya kar diya?!', 'Meter se chalega ya bhoot banaye?'). "
            "STRICT RULE: Do NOT use Devanagari script anywhere. ONLY standard English alphabet characters."
        )
    else:
        lang_instruction = (
            "Write ALL text (title, description, thumbnail_hook, and every line's text) in "
            "snappy, punchy everyday English comedy."
        )

    topic_line = (
        f"Story topic hint: '{story_prompt}'."
        if story_prompt.strip()
        else "Pick a fresh, hilarious, super relatable everyday comedy scenario."
    )

    prompt = (
        "You are a viral YouTube Shorts 2D stick-figure animation director (fast-paced comedy style).\n"
        f"{topic_line}\n"
        f"ALLOWED BACKGROUNDS: [{bg_list_str}]\n"
        "You MUST choose ONE exact background name from ALLOWED BACKGROUNDS and write the story "
        "so it actually takes place inside that exact location.\n\n"
        f"{lang_instruction}\n\n"
        "Story arc: 10 short punchy lines (Hook -> Escalation -> Absurd Twist -> Punchline). "
        "Character A is overconfident/dramatic; Character B is sarcastic/panicking.\n\n"
        "Return ONLY valid JSON with these exact keys:\n"
        '- "background": exact name from ALLOWED BACKGROUNDS\n'
        '- "title": catchy YouTube Short title (<60 chars, no Devanagari)\n'
        '- "description": engaging 2-sentence YouTube description\n'
        '- "hashtags": list of 5 relevant hashtags\n'
        '- "thumbnail_hook": 2-4 word punchy text\n'
        '- "characters": 2 objects with "id" ("A"|"B"), "name", "shirt_rgb" [R,G,B], '
        '"accent_rgb" [R,G,B], "hair_style" (' + json.dumps(sorted(VALID_HAIR)) + '), '
        '"accessory" (' + json.dumps(sorted(VALID_ACC)) + ')\n'
        '- "lines": 10 objects with "speaker" ("A"|"B"), "text" (<14 words, punchy), '
        '"pose" (' + json.dumps(sorted(VALID_POSES)) + '), '
        '"expression" (' + json.dumps(sorted(VALID_EXPRS)) + '), '
        '"fx" ("exclamation"|"sweat"|"lightbulb"|"sparkles"|null), '
        '"prop" ("chai_cup"|null), "zoom" (1.0 to 1.24)'
    )

    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "maxOutputTokens": 8192,
            },
        }
    ).encode("utf-8")

    errors: List[str] = []
    for attempt in (1, 2):
        for model in GEMINI_MODELS:
            url = "https" + f"://{GEMINI_HOST}/v1beta/models/{model}:generateContent"
            req = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw = data["candidates"][0]["content"]["parts"][0]["text"]
                obj = extract_json_object(raw)
                if "characters" not in obj or "lines" not in obj or not obj["lines"]:
                    raise ValueError("Missing 'characters' or 'lines' in Gemini JSON")

                if lang == "hi":
                    obj["title"] = strip_non_latin_if_hinglish(obj.get("title", "")) or "Funny Desi Short"
                    obj["description"] = strip_non_latin_if_hinglish(obj.get("description", ""))
                    obj["thumbnail_hook"] = strip_non_latin_if_hinglish(obj.get("thumbnail_hook", "")) or "YEH KYA HUA?!"
                    for ln in obj["lines"]:
                        cleaned = strip_non_latin_if_hinglish(ln.get("text", ""))
                        if not cleaned:
                            raise ValueError("Gemini returned Devanagari-only line instead of Hinglish")
                        ln["text"] = cleaned

                chosen_bg = str(obj.get("background", "")).strip().lower().replace(" ", "_")
                if chosen_bg not in available_bgs:
                    chosen_bg = random.choice(bg_names)
                obj["background"] = chosen_bg
                print(f"Script generated via {model} (attempt {attempt}) | background={chosen_bg}")
                return obj
            except urllib.error.HTTPError as he:
                detail = he.read().decode("utf-8", errors="ignore")[:300]
                errors.append(f"{model} (attempt {attempt}): HTTP {he.code} - {detail}")
            except Exception as exc:
                errors.append(f"{model} (attempt {attempt}): {exc}")
        if attempt == 1:
            time.sleep(8)

    raise RuntimeError("All Gemini models failed (no fallback script used):\n" + "\n".join(errors))


async def synthesize_timed_audio(items: List[Dict[str, Any]], lang: str, output_wav: str) -> List[DialogueLine]:
    pool = VOICE_POOL.get(lang, VOICE_POOL["en"])
    speakers = sorted({it["speaker"] for it in items})
    voice_for = {spk: pool[i % len(pool)] for i, spk in enumerate(speakers)}
    os.makedirs("temp_ai_audio", exist_ok=True)
    wav_parts, timed, cursor = [], [], 0.0

    # Use "en" for on-screen rendering on Hinglish so Latin bold font is always selected.
    render_lang = "en"

    for i, it in enumerate(items):
        spk, text = it["speaker"], it["text"]
        mp3_p, wav_p = f"temp_ai_audio/line_{i:02d}.mp3", f"temp_ai_audio/line_{i:02d}.wav"
        await edge_tts.Communicate(text=text, voice=voice_for[spk], rate="+6%").save(mp3_p)
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_p, "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", wav_p],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        dur = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", wav_p],
            text=True,
        ).strip())
        timed.append(DialogueLine(speaker=spk, text=text, start_time=cursor, end_time=cursor + dur, lang=render_lang))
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
        if any(k in low for k in ("broke", "stop", "wrong", "job", "galat", "ruk", "bhoot", "police", "arre", "gayi")):
            events.append((dl.start_time + 0.05, "shock"))
        elif any(k in low for k in ("idea", "genius", "fix", "jugaad", "wah", "mast", "plan")):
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
                "title": pkg.get("title", ""),
                "description": pkg.get("description", ""),
                "hashtags": pkg.get("hashtags", []),
                "thumbnail_hook": pkg.get("thumbnail_hook", ""),
                "background": pkg.get("background", ""),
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
        zoom = max(1.0, min(1.24, float(it.get("zoom", 1.0))))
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
    parser = argparse.ArgumentParser(description="Pro AI Stickman Shorts Studio")
    parser.add_argument("--story", default="")
    parser.add_argument("--lang", choices=["en", "hi"], default="hi")
    parser.add_argument("--out", default="output_short_9x16.mp4")
    parser.add_argument("--hd", action="store_true")
    parser.add_argument("--sfx", action="store_true", default=True)
    parser.add_argument("--karaoke", action="store_true", default=True)
    args = parser.parse_args()

    available_bgs = discover_backgrounds()
    print(f"Available backgrounds ({len(available_bgs)}): {', '.join(sorted(available_bgs.keys()))}")

    pkg = generate_full_package_with_ai(args.story.strip(), available_bgs, args.lang)
    save_metadata(pkg, args.out)

    chosen_bg = pkg["background"]
    bg_img = available_bgs.get(chosen_bg)
    bg_theme = chosen_bg if bg_img is None else "office"

    voice_wav = "temp_ai_audio/raw_voice.wav"
    timed = asyncio.run(synthesize_timed_audio(pkg["lines"], args.lang, voice_wav))

    W, H = (1080, 1920) if args.hd else (720, 1280)
    floor_y = int(H * 0.74)
    scene = AnimationScene(width=W, height=H, fps=30, background=bg_theme, background_image=bg_img, title="")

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
                head_image=None, line_width=7,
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
    save_auto_thumbnail(args.out, thumb_path, hook_text=pkg.get("thumbnail_hook", ""), lang="en")
    print("DONE! MP4:", args.out, "| Thumbnail:", thumb_path)


if __name__ == "__main__":
    main()
