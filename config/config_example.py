"""
Example configuration for Retrocord DX.

Copy this file to config.py (in your config folder, see the README) and fill in
the values. config.py holds secrets: never commit it, and keep it readable only
by the user that runs the bot (chmod 600).

Settings below the "Optional" line have defaults in the code, so an older
config.py without them keeps working.
"""

# --- Credentials and tracked users -------------------------------------------

# Your RetroAchievements username and its Web API key
# (retroachievements.org > Settings > Keys).
api_key = ""
api_username = ""
# Optional second RetroAchievements credential. It is used only after the
# primary one gets a 429 (rate limited) response; leave both empty to disable.
secondary_api_key = ""
secondary_api_username = ""
# Your Discord bot token.
token = ''
# RetroAchievements usernames to track, for example ["User1", "User2", "User3"].
users = []

# --- Discord ------------------------------------------------------------------

BASE_URL = "https://retroachievements.org"

# A transparent image set as every embed's image, so all embeds get the same
# (maximum) width. Recommended not to change.
DISCORD_IMAGE = "https://i.postimg.cc/KvSTwcQ0/undefined-Imgur.png"
# Author icon of the Daily Overview embed.
RETRO_DAILY_IMAGE = "https://i.imgur.com/P0nEGGs.png"

# Channels to post to. Right-click a channel in Discord (with Developer Mode
# on) > Copy Channel ID. Numbers (123) and text ("123") both work.
ACHIEVEMENTS_CHANNEL_ID = ""
DAILY_OVERVIEW_CHANNEL_ID = ""
MASTERY_CHANNEL_ID = ""

# Minutes between achievement scans.
RETROACHIEVEMENTS_INTERVAL = 30
# Minutes between presence updates (the "Playing ..." status). Minimum 1.
PRESENCE_INTERVAL = 120
# Achievement embed layout: 1 (fields: achievement, points, completion) or
# 2 (achievement title on top; fields: unlock ratio, points, progress).
ACHIEVEMENT_EMBED_STYLE = 2

# --- Optional -----------------------------------------------------------------

# Presence shows games played within this many days ...
PRESENCE_ACTIVE_WINDOW_DAYS = 3
# ... out of this many recently played games fetched per user.
PRESENCE_RECENT_GAMES_COUNT = 2

# RetroAchievements request safety.
RA_REQUEST_GAP_SECONDS = 1.0            # minimum gap between requests per credential
RA_CONNECT_TIMEOUT_SECONDS = 5
RA_REQUEST_TIMEOUT_SECONDS = 20
RA_TRANSIENT_RETRY_DELAY_SECONDS = 3    # wait before retrying a timeout or 5xx error
RA_MAX_TRANSIENT_RETRIES = 1
RA_RATE_LIMIT_COOLDOWN_SECONDS = 60     # pause after a 429 (longer if Retry-After says so)
RA_SECONDARY_MODE = "fallback"          # "fallback" enables the secondary credential

# Daily Overview runs at this local time and receives an exclusive request
# window: for this many minutes, only Daily Overview requests may start.
DAILY_OVERVIEW_TIMEZONE = "America/New_York"
DAILY_OVERVIEW_TIME = "00:00"
DAILY_OVERVIEW_EXCLUSIVE_WINDOW_MINUTES = 30

# Dates in embed footers ("Dec 9, 2026 · 10:59 PM") are shown in this timezone.
# Optional: without it, DAILY_OVERVIEW_TIMEZONE is used.
# DISPLAY_TIMEZONE = "America/New_York"

# Image-color downloads use this timeout and fall back to a default color on error.
EMBED_IMAGE_TIMEOUT_SECONDS = 5

# True: the task waits for its first scheduled slot (for example the next
# :00 or :30 for a 30-minute interval). False: it runs once right at startup.
TASK_START_DELAY = {
    'process_achievements': True,
    'process_daily_overview': True,
    'process_presence': True
}
