import os
import discord
import json
from discord.ext import commands, tasks
from googleapiclient.discovery import build
from datetime import datetime, timezone, timedelta

with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

DISCORD_TOKEN = config["DISCORD_BOT_TOKEN"]
YOUTUBE_API_KEY = config["YOUTUBE_API_KEY"]
CHANNEL_ID = config["TARGET_YOUTUBE_CHANNEL_ID"  ]

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)

stream_video_id = None
scheduled_start = None
actual_start = None
notes = []  # (timestamp, user, text)
notified_30m = False

def get_upcoming_or_live():
    req = youtube.search().list(
        part="id,snippet",
        channelId=CHANNEL_ID,
        type="video",
        order="date",
        maxResults=5
    )
    res = req.execute()
    items = res.get("items", [])
    if not items:
        return None, None

    video_id = None
    for item in items:
        broadcast_status = item["snippet"].get("liveBroadcastContent")
        if broadcast_status in ("live", "upcoming"):
            video_id = item["id"]["videoId"]
            break

    if not video_id:
        return None, None

    vreq = youtube.videos().list(
        part="liveStreamingDetails,snippet",
        id=video_id
    )
    vres = vreq.execute()
    live_details = vres["items"][0]["liveStreamingDetails"]
    return video_id, live_details


def format_timestamp(start_time):
    now = datetime.now(timezone.utc)
    print(now)
    print(start_time)
    start_time = start_time.astimezone(timezone.utc) 
    print(start_time)
    delta = now - start_time
    total_seconds = int(delta.total_seconds())
    hh = total_seconds // 3600
    mm = (total_seconds % 3600) // 60
    ss = total_seconds % 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}"

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    check_stream.start()


@tasks.loop(minutes=1)
async def check_stream():
    global stream_video_id, scheduled_start, actual_start, notified_30m, notes

    video_id, details = get_upcoming_or_live()
    if not details:
        # check if previous stream ended
        if stream_video_id and actual_start and not details:
            # Stream ended
            channel = discord.utils.get(bot.get_all_channels(), name="vsi-tagger") 
            if channel:
                if notes:
                    msg = f"**Clip Notes for Stream** https://youtube.com/watch?v={stream_video_id}\n\n"
                    for ts, user, text in notes:
                        msg += f"- {ts} | {user}: {text}\n"
                else:
                    msg = "No notes were recorded this stream."
                await channel.send(msg)

            # reset
            stream_video_id = None
            scheduled_start = None
            actual_start = None
            notes = []
            notified_30m = False
            print("Stream ended, notes sent.")
        return

    # If upcoming
    if "scheduledStartTime" in details and not actual_start:
        scheduled_start = datetime.fromisoformat(details["scheduledStartTime"].replace("Z", "+00:00"))

        # Notify 30 min before
        if not notified_30m:
            now = datetime.now(timezone.utc)
            if scheduled_start - now <= timedelta(minutes=30):
                channel = discord.utils.get(bot.get_all_channels(), name="vsi-tagger")
                if channel:
                    await channel.send(
                        f"Stream will start in 30 minutes! https://youtube.com/watch?v={video_id}"
                    )
                notified_30m = True

    # If live
    if "actualStartTime" in details:
        if not stream_video_id:
            stream_video_id = video_id
            actual_start = datetime.fromisoformat(details["actualStartTime"].replace("Z", "+00:00"))
            notes = []
            notified_30m = False
            print(f"Stream started: {video_id}")


@bot.command()
async def note(ctx, *, text: str):
    global stream_video_id, actual_start, notes
    if not stream_video_id or not actual_start:
        await ctx.send("No livestream is active right now.")
        return

    ts = format_timestamp(actual_start)
    notes.append((ts, ctx.author.display_name, text))
    await ctx.send(f"Noted at {ts}: {text}")


bot.run(DISCORD_TOKEN)
