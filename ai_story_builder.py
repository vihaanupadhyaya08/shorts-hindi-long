"""
Fully Automated AI Stickman Shorts Studio — Complete Pro Edition
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import subprocess
import urllib.parse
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

VOICE_POOL = {
    "en": ["en-US-GuyNeural", "en-US-JennyNeural", "en-US-AriaNeural"],
    "hi": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi-IN-AaravNeural"],
}

RANDOM_IDEAS = {
    "en": [
        "Two friends accidentally board a rocket instead of the airport shuttle",
        "A developer deletes the production database 2 minutes before a client demo",
        "Two friends realize they got on the wrong express train heading to the wrong city",
    ],
    "hi": [
        "दो दोस्त चाँद पर चाय पीने गए और वापसी का टिकट भूल गए",
        "बंटी ने गलती से बॉस के ग्रुप में छुट्टी वाला मेमे भेज दिया",
        "दो दोस्त गलत ट्रेन में बैठ गए जो गोवा की जगह शिमला जा रही थी",
    ],
}

VALID_POSES = {
    "idle", "talk_1", "talk_2", "wave", "point", "shrug",
    "facepalm", "shocked", "celebrate", "think", "sip_chai", "proud", "slump",
}
VALID_EXPRS = {"normal", "happy", "excited", "shocked", "tired", "angry", "skeptical", "proud"}
VALID_FX = {"exclamation", "sweat", "lightbulb", "sparkles", None}
VALID_HAIR = {"spiky", "cap", "side_part", "none"}
VALID_ACC = {"glasses", "tie", "none"}


def rgb_to_bgr(rgb: Any, default: Tuple[int, int, int]) -> Tuple[int, int, int]:
    if isinstance(rgb, list) and len(rgb) == 3:
        return (int(rgb[2]), int(rgb[1]), int(rgb[0]))
    return default


def generate_full_package_with_ai(story_prompt: str, lang: str = "en") -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        lang_name = "Hindi (Devanagari script)" if lang == "hi" else "English"
        prompt = (
            f"You are a viral YouTube Shorts animation director. For this story: '{story_prompt}', "
            f"create a complete Short package in {lang_name}. Return ONLY JSON with keys:\n"
            f'- "title": catchy YouTube Short title (<65 chars)\n'
            f'- "description": engaging 2-sentence YouTube description\n'
            f'- "hashtags": list of 5 relevant hashtags\n'
            f'- "thumbnail_hook": 2-4 word punchy text for thumbnail\n'
            f'- "characters": 2 objects with "id" ("A"|"B"), "name", "visual_desc" (short English cartoon head), '
            f'"shirt_rgb" [R,G,B], "accent_rgb" [R,G,B], "hair_style" ({sorted(VALID_HAIR)}), "accessory" ({sorted(VALID_ACC)})\n'
            f'- "lines": 8 objects with "speaker" ("A"|"B"), "text" (<18 words), "pose" ({sorted(VALID_POSES)}), '
            f'"expression" ({sorted(VALID_EXPRS)}), "fx" ("exclamation"|"sweat"|"lightbulb"|"sparkles"|null), '
            f'"prop" ("chai_cup"|null), "zoom" (1.0 to 1.24)'
        )
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        for model in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                raw = data["candidates"][0]["content"]["parts"][0]["text"]
                s, e = raw.find("{"), raw.rfind("}") + 1
                obj = json.loads(raw[s:e])
                if "characters" in obj and "lines" in obj:
                    print(f"Script generated with {model}")
                    return obj
            except Exception as exc:
                print(f"WARNING: {model} failed ({exc}), trying next...")

    if lang == "hi":
        return {
            "title": f"{story_prompt[:45]}! | मज़ेदार कॉमेडी Short",
            "description": f"{story_prompt} — देखिए कैसे दो दोस्तों की प्लानिंग पूरी तरह उल्टी पड़ गई! ऐसे ही मज़ेदार एनिमेशन के लिए लाइक और सब्सक्राइब करें।",
            "hashtags": ["#Shorts", "#HindiComedy", "#StickmanAnimation", "#DesiHumor", "#FunnyShort"],
            "thumbnail_hook": "ये क्या हो गया?!",
            "characters": [
                {"id": "A", "name": "Hero", "visual_desc": f"funny expressive 2d cartoon boy head for {story_prompt}", "shirt_rgb": [95, 165, 235], "accent_rgb": [35, 115, 235], "hair_style": "spiky", "accessory": "none"},
                {"id": "B", "name": "Pal", "visual_desc": f"quirky skeptical 2d cartoon friend head with glasses for {story_prompt}", "shirt_rgb": [235, 140, 105], "accent_rgb": [240, 95, 65], "hair_style": "cap", "accessory": "glasses"},
            ],
            "lines": [
                {"speaker": "A", "text": f"अरे रुक जा! {story_prompt} — आज तो बड़ी गड़बड़ हो गई!"},
                {"speaker": "B", "text": "क्या बात कर रहा है भाई? इतनी टेंशन क्यों ले रहा है?"},
                {"speaker": "A", "text": "सब कुछ उल्टा हो गया, अब क्या करें?!"},
                {"speaker": "B", "text": "अरे छोड़, मेरे पास एक धांसू जुगाड़ है!"},
                {"speaker": "A", "text": "सच में? बता भाई, जल्दी बता!"},
                {"speaker": "B", "text": "पहले एक कप अदरक वाली चाय पीते हैं, फिर सोचेंगे!"},
            ],
        }
    return {
        "title": f"{story_prompt[:48]}! | Funny Animated Short",
        "description": f"{story_prompt} — watch these two friends panic their way through total chaos! Like & subscribe for daily stickman comedy Shorts.",
        "hashtags": ["#Shorts", "#Animation", "#Comedy", "#Stickman", "#Funny"],
        "thumbnail_hook": "HUGE MISTAKE!",
        "characters": [
            {"id": "A", "name": "Hero", "visual_desc": f"funny expressive 2d cartoon boy head for {story_prompt}", "shirt_rgb": [95, 165, 235], "accent_rgb": [35, 115, 235], "hair_style": "spiky", "accessory": "none"},
            {"id": "B", "name": "Pal", "visual_desc": f"quirky skeptical 2d cartoon friend head with glasses for {story_prompt}", "shirt_rgb": [235, 140, 105], "accent_rgb": [240, 95, 65], "hair_style": "cap", "accessory": "glasses"},
        ],
        "lines": [
            {"speaker": "A", "text": f"Stop everything! {story_prompt} — we are in huge trouble!"},
            {"speaker": "B", "text": "Wait, how did that even happen?!"},
            {"speaker": "A", "text": "I honestly just tried to take one tiny shortcut!"},
            {"speaker": "B", "text": "Oh no, your shortcuts always end in total chaos!"},
            {"speaker": "A", "text": "Relax, I have a genius plan to fix this."},
            {"speaker": "B", "text": "Please tell me it does NOT involve running away!"},
        ],
    }


def fetch_pollinations_image(prompt: str, out_path: str, width: int, height: int) -> Optional[str]:
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    enc = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{enc}?width={width}&height={height}&seed={random.randint(1,999999)}&nologo=true"
    try:
        urllib.request.urlretrieve(url, out_path)
        return out_path if os.path.exists(out_path) and os.path.getsize(out_path) > 4000 else None
    except Exception as exc:
        print(f"AI image fetch skipped ({exc}).")
        return None


async def synthesize_timed_audio(items: List[Dict[str, Any]], lang: str, output_wav: str) -> List[DialogueLine]:
    pool = VOICE_POOL.get(lang, VOICE_POOL["en"])
    speakers = sorted({it["speaker"] for it in items})
    voice_for = {spk: pool[i % len(pool)] for i, spk in enumerate(speakers)}
    os.makedirs("temp_ai_audio", exist_ok=True)
    wav_parts, timed, cursor = [], [], 0.0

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
        if any(k in low for k in ("broke", "stop", "wrong", "job", "गलत", "रुक", "गई", "डर")):
            events.append((dl.start_time + 0.05, "shock"))
        elif any(k in low for k in ("idea", "genius", "fix", "जुगाड़", "आइडिया", "वाह")):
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
    parser = argparse.ArgumentParser(description="Pro AI Stickman Shorts Studio")
    parser.add_argument("--story", default="")
    parser.add_argument("--lang", choices=["en", "hi"], default="hi")
    parser.add_argument("--out", default="output_short_9x16.mp4")
    parser.add_argument("--hd", action="store_true")
    parser.add_argument("--ai-bg", action="store_true")
    parser.add_argument("--ai-chars", action="store_true")
    parser.add_argument("--sfx", action="store_true", default=True)
    parser.add_argument("--karaoke", action="store_true", default=True)
    args = parser.parse_args()

    story = args.story.strip() or random.choice(RANDOM_IDEAS[args.lang])
    pkg = generate_full_package_with_ai(story, args.lang)
    save_metadata(pkg, args.out)

    voice_wav = "temp_ai_audio/raw_voice.wav"
    timed = asyncio.run(synthesize_timed_audio(pkg["lines"], args.lang, voice_wav))

    bg_img = fetch_pollinations_image(
        f"clean 2d flat vector cartoon animation background, bright cozy lighting, clear floor line at bottom, no people, no characters, no text: {story}",
        "temp_ai_audio/ai_bg.png", 720, 1280,
    ) if args.ai_bg else None

    W, H = (1080, 1920) if args.hd else (720, 1280)
    floor_y = int(H * 0.74)
    scene = AnimationScene(width=W, height=H, fps=30, background="auto", background_image=bg_img, title="")

    chars = pkg.get("characters", [])
    if chars:
        n = len(chars)
        xs = [W * 0.26, W * 0.74] if n == 2 else [W * (0.18 + i * (0.64 / max(1, n - 1))) for i in range(n)]
        for i, cs in enumerate(chars):
            cid = cs.get("id", chr(65 + i))
            head_path = fetch_pollinations_image(
                f"simple bold-outline 2d cartoon face portrait centered on pure white background, flat colors, expressive, no text: {cs.get('visual_desc', story)}",
                f"temp_ai_audio/head_{cid}.png", 256, 256,
            ) if args.ai_chars else None
            scene.add_character(Character(
                name=cid, x=float(xs[i]), y=float(floor_y),
                facing=1 if i < n / 2 else -1, scale=1.18 if i == 0 else 1.15,
                accent_color=rgb_to_bgr(cs.get("accent_rgb"), (235, 115, 35)),
                shirt_color=rgb_to_bgr(cs.get("shirt_rgb"), (225, 165, 105)),
                hair_style=cs.get("hair_style", "spiky") if cs.get("hair_style") in VALID_HAIR else "spiky",
                accessory=cs.get("accessory", "none") if cs.get("accessory") in VALID_ACC else "none",
                head_image=head_path, line_width=7,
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
    print("DONE! MP4:", args.out, "| Thumbnail:", thumb_path)


if __name__ == "__main__":
    main()
