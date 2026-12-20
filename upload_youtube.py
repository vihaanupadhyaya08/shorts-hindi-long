"""
Automated YouTube Shorts Uploader & Daily 3:00 PM IST Scheduler
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Optional

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

IST = timezone(timedelta(hours=5, minutes=30))
TARGET_HOUR_IST = 15
TARGET_MINUTE_IST = 0
SAFETY_BUFFER_MINUTES = 10
TOKEN_URI = "https" + "://oauth2.googleapis.com/token"


def load_state(state_path: str) -> Dict[str, Any]:
    if not os.path.exists(state_path):
        return {
            "last_scheduled_date": "",
            "last_video_id": "",
            "last_publish_at_ist": "",
            "last_publish_at_utc": "",
            "history": [],
        }
    with open(state_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return {"last_scheduled_date": "", "history": []}
    data.setdefault("last_scheduled_date", "")
    data.setdefault("history", [])
    return data


def save_state(state_path: str, state: Dict[str, Any]) -> None:
    tmp_path = state_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp_path, state_path)


def compute_next_slot(
    state: Dict[str, Any],
    now_ist: Optional[datetime] = None,
    min_start_date: Optional[str] = None,
) -> datetime:
    if now_ist is None:
        now_ist = datetime.now(IST)

    today_slot = datetime.combine(
        now_ist.date(),
        time(TARGET_HOUR_IST, TARGET_MINUTE_IST),
        tzinfo=IST,
    )
    if now_ist <= today_slot - timedelta(minutes=SAFETY_BUFFER_MINUTES):
        earliest_date = now_ist.date()
    else:
        earliest_date = now_ist.date() + timedelta(days=1)

    target_date = earliest_date

    if min_start_date:
        floor_d = date.fromisoformat(min_start_date.strip())
        if floor_d > target_date:
            target_date = floor_d

    last_str = str(state.get("last_scheduled_date", "") or "").strip()
    if last_str:
        try:
            last_d = date.fromisoformat(last_str)
            next_after_last = last_d + timedelta(days=1)
            if next_after_last > target_date:
                target_date = next_after_last
        except ValueError:
            print(f"Warning: invalid last_scheduled_date '{last_str}' ignored.")

    return datetime.combine(
        target_date,
        time(TARGET_HOUR_IST, TARGET_MINUTE_IST),
        tzinfo=IST,
    )


def get_youtube_client():
    client_id = os.getenv("YT_CLIENT_ID", "").strip()
    client_secret = os.getenv("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("YT_REFRESH_TOKEN", "").strip()

    missing = [
        name for name, val in (
            ("YT_CLIENT_ID", client_id),
            ("YT_CLIENT_SECRET", client_secret),
            ("YT_REFRESH_TOKEN", refresh_token),
        )
        if not val
    ]
    if missing:
        raise RuntimeError(f"Missing YouTube OAuth env vars: {', '.join(missing)}")

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload & schedule YouTube Short at 3:00 PM IST")
    parser.add_argument("--video", default="output_short_hi.mp4")
    parser.add_argument("--meta", default="output_short_hi_metadata.json")
    parser.add_argument("--state", default="schedule_state.json")
    parser.add_argument("--start-date", default="", help="Optional earliest YYYY-MM-DD date")
    parser.add_argument("--max-buffer-days", type=int, default=0, help="0 = unlimited")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    now_ist = datetime.now(IST)
    state = load_state(args.state)
    target_ist = compute_next_slot(state, now_ist=now_ist, min_start_date=args.start_date or None)
    target_utc = target_ist.astimezone(timezone.utc)
    publish_at_utc = target_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    days_ahead = (target_ist.date() - now_ist.date()).days

    print(f"Now (IST):            {now_ist.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Last scheduled date:  {state.get('last_scheduled_date') or 'none'}")
    print(f"Next target slot:     {target_ist.strftime('%Y-%m-%d %H:%M:%S IST')} ({publish_at_utc})")
    print(f"Days ahead:           {days_ahead}")

    if args.max_buffer_days > 0 and days_ahead > args.max_buffer_days:
        print(f"Buffer limit ({args.max_buffer_days} days) reached. Skipping upload.")
        return 0

    if args.check_only:
        return 0

    if not os.path.exists(args.video):
        raise FileNotFoundError(f"Video file not found: {args.video}")
    if not os.path.exists(args.meta):
        raise FileNotFoundError(f"Metadata file not found: {args.meta}")

    with open(args.meta, "r", encoding="utf-8") as f:
        meta = json.load(f)

    title = str(meta.get("title", "Funny Animated Short")).strip()[:100]
    tags_list = [str(t).lstrip("#").strip() for t in meta.get("hashtags", []) if str(t).strip()]
    hashtags_str = " ".join(
        t if str(t).startswith("#") else f"#{t}" for t in meta.get("hashtags", []) if str(t).strip()
    )
    description = str(meta.get("description", "")).strip()
    if hashtags_str:
        description = f"{description}\n\n{hashtags_str}".strip()

    body = {
        "snippet": {
            "title": title,
            "description": description[:5000],
            "tags": tags_list[:15],
            "categoryId": "23",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_at_utc,
            "selfDeclaredMadeForKids": False,
        },
    }

    youtube = get_youtube_client()
    media = MediaFileUpload(args.video, mimetype="video/mp4", chunksize=5 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"Uploaded & scheduled! Video ID: {video_id} | Publish at: {target_ist.strftime('%Y-%m-%d %H:%M IST')}")

    scheduled_date_str = target_ist.date().isoformat()
    state["last_scheduled_date"] = scheduled_date_str
    state["last_video_id"] = video_id
    state["last_publish_at_ist"] = target_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    state["last_publish_at_utc"] = publish_at_utc
    state.setdefault("history", []).append(
        {
            "date": scheduled_date_str,
            "video_id": video_id,
            "title": title,
            "publish_at_ist": state["last_publish_at_ist"],
            "publish_at_utc": publish_at_utc,
        }
    )
    state["history"] = state["history"][-60:]
    save_state(args.state, state)
    print(f"Updated {args.state} -> last_scheduled_date = {scheduled_date_str}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
