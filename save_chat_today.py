import os
import json
import time
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

TOKEN = os.environ.get("SLACK_BOT_TOKEN")
if not TOKEN:
    raise ValueError("SLACK_BOT_TOKEN not found in .env file")

HEADERS = {"Authorization": f"Bearer {TOKEN}"}

# Slack uses UTC timestamps
UTC = timezone.utc
today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def get_public_channels():
    """Return a list of (channel_id, channel_name) for public channels."""
    channels = []
    cursor = None

    while True:
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor

        r = requests.get(
            "https://slack.com/api/conversations.list",
            headers=HEADERS,
            params=params
        )

        data = r.json()
        if not data.get("ok"):
            print("Error:", data)
            break

        for ch in data["channels"]:
            if ch["is_channel"] and not ch["is_private"]:
                channels.append((ch["id"], ch["name"]))

        cursor = data.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            break

    return channels


def fetch_today_messages(channel_id):
    """Fetch only messages from today."""
    messages = []
    cursor = None

    while True:
        params = {
            "channel": channel_id,
            "oldest": today_start,
            "limit": 200
        }
        if cursor:
            params["cursor"] = cursor

        r = requests.get(
            "https://slack.com/api/conversations.history",
            headers=HEADERS,
            params=params
        )
        data = r.json()

        if not data.get("ok"):
            print("Error:", data)
            break

        msgs = data.get("messages", [])
        messages.extend(msgs)

        cursor = data.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            break

        time.sleep(0.4)

    return messages


def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main():
    channels = get_public_channels()

    print("Public channels:")
    for cid, name in channels:
        print(f" - {name} ({cid})")

    print("\nFetching today's messages...\n")

    for channel_id, channel_name in channels:
        msgs = fetch_today_messages(channel_id)

        if not msgs:  # only save if there are messages today
            continue

        filename = f"{channel_name}-{datetime.now().strftime('%Y-%m-%d')}.json"
        save_json(filename, msgs)

        print(f"Saved {len(msgs)} messages → {filename}")

    print("\nDone! Today's messages saved.\n")


if __name__ == "__main__":
    main()

