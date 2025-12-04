#!/bin/env python3

import os
import json
import time
from datetime import datetime, timezone, timedelta
import requests
from dotenv import load_dotenv

# -----------------------------
# Load environment variables
# -----------------------------
load_dotenv()
TOKEN = os.environ.get("SLACK_BOT_TOKEN")
if not TOKEN:
    raise ValueError("SLACK_BOT_TOKEN not found in .env file")

HEADERS = {"Authorization": f"Bearer {TOKEN}"}

# -----------------------------
# Timezones
# -----------------------------
UTC = timezone.utc
JST = timezone(timedelta(hours=9))

today_start_utc = (
    datetime.now(JST)
    .replace(hour=0, minute=0, second=0, microsecond=0)
    .astimezone(UTC)
    .timestamp()
)

# -----------------------------
# Load all users once
# -----------------------------
username_map = {}

def load_all_usernames():
    cursor = None
    global username_map

    while True:
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor

        r = requests.get(
            "https://slack.com/api/users.list", headers=HEADERS, params=params
        )
        data = r.json()
        if not data.get("ok"):
            print("Error fetching users:", data)
            return

        for member in data.get("members", []):
            user_id = member["id"]
            profile = member.get("profile", {})
            display = profile.get("display_name") or profile.get("real_name") or user_id
            username_map[user_id] = display

        cursor = data.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            break

# -----------------------------
# List public channels
# -----------------------------
def get_public_channels():
    channels = []
    cursor = None

    while True:
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor

        r = requests.get(
            "https://slack.com/api/conversations.list",
            headers=HEADERS,
            params=params,
        )
        data = r.json()
        if not data.get("ok"):
            print("Error fetching channels:", data)
            break

        for ch in data["channels"]:
            if ch["is_channel"] and not ch["is_private"]:
                channels.append((ch["id"], ch["name"]))

        cursor = data.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            break

    return channels

# -----------------------------
# Fetch today's messages
# -----------------------------
def fetch_today_messages(channel_id):
    messages = []
    cursor = None

    while True:
        params = {
            "channel": channel_id,
            "oldest": today_start_utc,
            "limit": 200,
        }
        if cursor:
            params["cursor"] = cursor

        r = requests.get(
            "https://slack.com/api/conversations.history",
            headers=HEADERS,
            params=params,
        )
        data = r.json()
        if not data.get("ok"):
            print("Error:", data)
            break

        messages.extend(data.get("messages", []))
        cursor = data.get("response_metadata", {}).get("next_cursor", "")
        if not cursor:
            break

        time.sleep(0.3)

    return messages

# -----------------------------
# Download attached file
# -----------------------------
def download_file(file_url, save_path):
    """
    Download a Slack file using the bot token.

    Parameters:
        file_url (str): The `url_private_download` from Slack message JSON.
        save_path (str): Where to save the file locally.

    Returns:
        bool: True if download succeeded, False otherwise.
    """
    if not file_url:
        print("No file URL provided.")
        return False

    try:
        # Use bot token to access private file
        with requests.get(file_url, headers={"Authorization": f"Bearer {TOKEN}"}, stream=True) as r:
            if r.status_code != 200:
                print(f"Failed downloading file ({r.status_code}): {file_url}")
                return False

            # Ensure parent folder exists
            os.makedirs(os.path.dirname(save_path), exist_ok=True)

            with open(save_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

        print(f"Downloaded file → {save_path}")
        return True

    except Exception as e:
        print(f"Error downloading file: {e}")
        return False



# -----------------------------
# Transform Slack message → custom schema
# -----------------------------
def transform_message(msg, attached_folder):
    user_id = msg.get("user")
    username = username_map.get(user_id, user_id)

    ts = float(msg.get("ts", 0))
    send_time_jst = datetime.fromtimestamp(ts, UTC).astimezone(JST)
    send_time_str = send_time_jst.strftime("%Y-%m-%d %H:%M:%S JST")

    file_link = None
    saved_filename = None

    # Download first attached file if exists
    if "files" in msg:
        first = msg["files"][0]
        file_link = first.get("url_private_download")
        original_name = first.get("name", "file")
        safe_name = original_name.replace("/", "_").replace(" ", "_")
        saved_filename = f"{msg['ts']}_{safe_name}"
        save_path = os.path.join(attached_folder, saved_filename)

        if file_link:
            print(f"  Downloading file: {saved_filename}")
            download_file(file_link, save_path)

    return {
        "user-name": username,
        "send-time": send_time_str,
        "content-text": msg.get("text", ""),
        "file-download-link": file_link,
        "saved-file": saved_filename,
    }

# -----------------------------
# Save JSON
# -----------------------------
def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# -----------------------------
# Main
# -----------------------------
def main():
    print("Loading all usernames (1 request)...")
    load_all_usernames()

    print("Fetching channel list...")
    channels = get_public_channels()

    # Archive folders
    today_jst_str = datetime.now(JST).strftime("%Y-%m-%d")
    outer_archive_folder = "archive"
    os.makedirs(outer_archive_folder, exist_ok=True)

    archive_folder = os.path.join(outer_archive_folder, f"archive-{today_jst_str}")
    os.makedirs(archive_folder, exist_ok=True)

    attached_folder = os.path.join(archive_folder, "attached-files")
    os.makedirs(attached_folder, exist_ok=True)

    for channel_id, channel_name in channels:
        print(f"\nFetching today’s messages from {channel_name}...")
        raw_msgs = fetch_today_messages(channel_id)

        if not raw_msgs:
            continue

        transformed = [transform_message(m, attached_folder) for m in raw_msgs]

        filename = os.path.join(archive_folder, f"{channel_name}-{today_jst_str}.json")
        save_json(filename, transformed)

        print(f"Saved {len(transformed)} messages → {filename}")

    print("\nDone.")

if __name__ == "__main__":
    main()
