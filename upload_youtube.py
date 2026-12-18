"""
Upload & schedule a rendered YouTube Short to 3:00 PM IST daily.
Remembers the latest scheduled date in schedule_state.json so subsequent
runs always schedule for the next day (never double-booking the same day).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))
PUBLISH_HOUR_IST = 15  # 3:00 PM IST
PUBLISH_MINUTE_IST = 0
SAFETY_MINUTES = 10


def load_state(state_path: Path) -> Dict[str, Any]:
    if state_path.exists():
        try:
            return json.loads(state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {
        "last_scheduled_date": None,
        "last_video_id": None,
        "last_publish_at_ist": None,
        "last_publish_at_utc": None,
        "history": [],
    }


def save_state(state_path: Path, state: Dict[str, Any]) -> None:
    state["history"] = state.get("history", [])[-30:]
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def compute_next_slot(
    state: Dict[str, Any],
    now_ist: Optional[datetime] = None,
    publish_hour_ist: int = PUBLISH_HOUR_IST,
    publish_minute_ist: int = PUBLISH_MINUTE_IST,
) -> Tuple[date, datetime, datetime]:
    if now_ist is None:
        now_ist = datetime.now(IST)

    today = now_ist.date()
    today_slot = datetime.combine(today, time(publish_hour_ist, publish_minute_ist), tzinfo=IST)
    earliest_date = today if now_ist <= (today_slot - timedelta(minutes=SAFETY_MINUTES)) else today + timedelta(days=1)

    last_raw = state.get("last_scheduled_date")
    if last_raw:
        try:
            last_date = date.fromisoformat(last_raw)
            target_date = max(earliest_date, last_date + timedelta(days=1))
        except ValueError:
            target_date = earliest_date
    else:
        target_date = earliest_date

    publish_ist = datetime.combine(target_date, time(publish_hour_ist, publish_minute_ist), tzinfo=IST)
    publish_utc = publish_ist.astimezone(timezone.utc)
    return target_date, publish_ist, publish_utc


def build_youtube_client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    client_id = os.environ["YT_CLIENT_ID"].strip()
    client_secret = os.environ["YT_CLIENT_SECRET"].strip()
    refresh_token = os.environ["YT_REFRESH_TOKEN"].strip()

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube",
        ],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def load_metadata(metadata_path: Path) -> Tuple[str, str, list[str]]:
    if not metadata_path.exists():
        return "Animated Short", "#Shorts", ["Shorts"]

    data = json.loads(metadata_path.read_text(encoding="utf-8"))
    title = str(data.get("title", "Animated Short")).strip()[:100]
    description = str(data.get("description", "")).strip()
    hashtags = data.get("hashtags", []) or []
    hashtag_line = " ".join(str(h).strip() for h in hashtags if str(h).strip())
    if hashtag_line and hashtag_line not in description:
        description = f"{description}\n\n{hashtag_line}".strip()
    tags = [str(h).lstrip("#").strip() for h in hashtags if str(h).strip()][:15]
    return title, description, tags


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--thumbnail", default="")
    parser.add_argument("--state", default="schedule_state.json")
    parser.add_argument("--max-buffer-days", type=int, default=0)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    state_path = Path(args.state)
    state = load_state(state_path)
    now_ist = datetime.now(IST)
    target_date, publish_ist, publish_utc = compute_next_slot(state, now_ist=now_ist)
    days_ahead = (target_date - now_ist.date()).days

    print(f"Now (IST):            {now_ist.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Last scheduled date:  {state.get('last_scheduled_date') or 'none'}")
    print(f"Next target slot:     {publish_ist.strftime('%Y-%m-%d %H:%M:%S IST')} ({publish_utc.strftime('%Y-%m-%dT%H:%M:%SZ')})")
    print(f"Days ahead:           {days_ahead}")

    if args.max_buffer_days > 0 and days_ahead > args.max_buffer_days:
        print(f"SKIP: Already scheduled {days_ahead} days ahead (limit: {args.max_buffer_days}).")
        return 0

    if args.check_only:
        return 0

    title, description, tags = load_metadata(Path(args.metadata))
    publish_iso_utc = publish_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    if args.dry_run:
        video_id = f"DRY_RUN_{target_date.isoformat()}"
        print(f"[DRY RUN] Would upload '{title}' scheduled for {publish_ist.strftime('%Y-%m-%d %I:%M %p IST')}")
    else:
        from googleapiclient.http import MediaFileUpload

        video_path = Path(args.video)
        if not video_path.exists():
            print(f"ERROR: Video file not found: {video_path}", file=sys.stderr)
            return 1

        youtube = build_youtube_client()
        body = {
            "snippet": {
                "title": title,
                "description": description,
                "tags": tags,
                "categoryId": "23",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_iso_utc,
                "selfDeclaredMadeForKids": False,
            },
        }
        media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                print(f"Upload progress: {int(status.progress() * 100)}%")

        video_id = response["id"]
        print(f"Uploaded & scheduled video ID: {video_id} for {publish_ist.strftime('%Y-%m-%d %I:%M %p IST')}")

        if args.thumbnail and Path(args.thumbnail).exists():
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(args.thumbnail, mimetype="image/png"),
                ).execute()
                print(f"Thumbnail uploaded: {args.thumbnail}")
            except Exception as exc:
                print(f"WARNING: Thumbnail upload skipped ({exc})")

    state["last_scheduled_date"] = target_date.isoformat()
    state["last_video_id"] = video_id
    state["last_publish_at_ist"] = publish_ist.strftime("%Y-%m-%d %H:%M:%S IST")
    state["last_publish_at_utc"] = publish_iso_utc
    state.setdefault("history", []).append(
        {
            "date": target_date.isoformat(),
            "video_id": video_id,
            "publish_at_ist": state["last_publish_at_ist"],
            "title": title,
        }
    )
    save_state(state_path, state)
    print(f"Saved state to {state_path} (last_scheduled_date={state['last_scheduled_date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
