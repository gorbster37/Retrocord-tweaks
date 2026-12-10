# Retrocord DX

A Discord bot that follows a group of [RetroAchievements](https://retroachievements.org) players and posts what they unlock.

Based on [Retrocord](https://github.com/zeroquinc/Retrocord) by [zeroquinc](https://github.com/zeroquinc) (see [Credits](#credits)). Compared with the original, Retrocord DX adds Game Finished posts and separate softcore and hardcore mastery posts, a RetroAchievements client that stays within API limits as the group grows, scans that catch up after a delay without posting twice, a daily overview at the time and timezone you choose, a Discord status that follows what the group is playing, and a lighter install that suits a Raspberry Pi.

## What it does

- **Achievement posts.** Every 30 minutes (configurable) the bot checks each tracked user for new achievements and posts one embed per achievement: title, description, hardcore or softcore, the game and console, points and RetroPoints, how rare it is, and the user's progress in the game. Footers show when it was earned in your timezone, for example "Dec 9, 2026 · 10:59 PM".
- **Milestone posts.** When an achievement finishes a game (RetroAchievements' "beaten": every progression achievement plus a win condition), that achievement is posted as **Game Finished** with the mode and the user's finished-games count ("Hardcore • 7th game finished"), in silver. When an achievement completes a game, a gold **Hardcore Mastered** post (or **Game Mastered** for softcore) follows: which mastery this is for the user (their 12th, for example) and how many players have mastered the game in that mode. The counts cover the user's whole game list, however long it is. Milestone posts go to the mastery channel.
- **Daily overview.** Once a day, at a time and timezone you choose, each user who earned something in the last 24 hours gets a summary: achievement and point totals, their most-played game of the day, and their top achievement. For a while after it starts, achievement scans wait so the overview has the API to itself.
- **Rotating presence.** The bot's Discord status shows a game someone in the group played in the last few days, for example `Playing Metroid Fusion (GBA) | User: Player1`. It changes every two hours by default, and avoids showing the same player twice in a row when it can. Recent games are loaded when the bot starts, so the status is ready right away.

### What the posts look like

Every regular achievement gets its own post. The side color is the most colorful main color in the game's icon, so a pink Kirby icon gets a pink bar rather than the white of its background:

<img src="docs/images/achievement.png" alt="Achievement unlocked post" width="520">

The achievement that finishes a game (every progression achievement plus a win condition) is posted as **Game Finished** instead, in silver, with the mode and how many games the user has finished in it:

<img src="docs/images/game-finished.png" alt="Game Finished post" width="520">

Earning every achievement in a game adds a gold mastery post. Softcore masteries are **Game Mastered**; hardcore ones are **Hardcore Mastered** and keep their own count:

<img src="docs/images/game-mastered.png" alt="Game Mastered post" width="520">

<img src="docs/images/hardcore-mastered.png" alt="Hardcore Mastered post" width="520">

Once a day, everyone who earned something gets a **Daily Overview**:

<img src="docs/images/daily-overview.png" alt="Daily Overview post" width="520">

The examples use real Kirby's Adventure data with a placeholder player.

### Under the hood

- **Stays within RetroAchievements' limits.** Every request goes through one shared client that spaces requests out, retries brief network errors and server hiccups, and rests a key after a rate-limit response. An optional second API key can take over while the first one rests (see [Configuration](#configuration)). Achievement rarity data is cached for a day, so mastery posts don't fetch it again.
- **Catches up without double posts.** If a scan runs late, the next one looks back far enough to cover the gap, and skips anything it already posted. If a Discord send fails partway through, the retry only sends what didn't go out.
- **Light enough for a Raspberry Pi.** Embed colors are worked out with Pillow alone, image downloads run off the bot's main loop so Discord stays responsive, and its state lives in a few small JSON files (no database).

## Requirements

- Python 3.9 to 3.12 (see [Platforms](#platforms)).
- A RetroAchievements account and its Web API key (on retroachievements.org: Settings, then Keys).
- A Discord bot application ([Discord Developer Portal](https://discord.com/developers/applications)):
  - Under **Bot**, copy the token and turn on **Message Content Intent**. The bot asks for this intent at startup and can't connect without it.
  - Invite the bot to your server with the `bot` scope and these permissions in the channels it posts to: View Channels, Send Messages, Embed Links, and Use External Emojis (for console emoji).

The Python packages are listed in `requirements.txt`.

### Platforms

| Platform | Status |
|---|---|
| Raspberry Pi OS (Raspberry Pi 5), Python 3.11 | **Tested.** This is where the bot runs day to day. |
| Other Linux distributions | Should work, not tested. The setup steps and the [systemd service](#running-on-a-raspberry-pi-systemd) apply as written. |
| macOS | Should work, not tested. The setup steps apply as written; to run it in the background you'd use launchd instead of systemd. |
| Windows | Should work, not tested. Two differences: install the `tzdata` package as well (`pip install tzdata`), because Windows has no built-in timezone database; and use `.venv\Scripts\python` instead of `.venv/bin/python`. Set `RETROCORD_CONFIG_DIR` and `RETROCORD_DATA_DIR` with `set` (cmd) or `$env:` (PowerShell) before starting the bot. |

**Python version:** use 3.9 to 3.12. The pinned packages don't support Python 3.13 or newer: discord.py 2.3.2 imports `audioop`, which 3.13 removed, and Pillow 10.3.0 has no prebuilt packages for 3.13. On a system whose Python is newer, install 3.12 alongside it (for example with `pyenv` or `uv`) and create the virtual environment with that.

## Setup

These steps put everything in one folder, `~/retrocord-dx`, with the code in `bot/`, your settings in `config/` and the bot's data in `data/` (see [Folders](#folders)).

1. Get the code and install the packages into a virtual environment:

   ```sh
   mkdir -p ~/retrocord-dx && cd ~/retrocord-dx
   git clone https://github.com/gorbster37/retrocord-dx.git bot
   python3 -m venv bot/.venv
   bot/.venv/bin/pip install -r bot/requirements.txt
   ```

2. Create the config and data folders and copy the example config:

   ```sh
   mkdir -p config data
   cp bot/config/config_example.py config/config.py
   chmod 600 config/config.py
   ```

3. Fill in `config.py` (see [Configuration](#configuration)). At a minimum: `api_username`, `api_key`, `token`, `users`, and the three channel IDs.

4. Optional: set up console emoji (see [Console emoji](#console-emoji)).

5. Start the bot:

   ```sh
   cd ~/retrocord-dx/bot
   RETROCORD_CONFIG_DIR=~/retrocord-dx/config RETROCORD_DATA_DIR=~/retrocord-dx/data .venv/bin/python bot.py
   ```

   It logs to the terminal and to `~/retrocord-dx/data/logs/`. At startup it checks the three channels and logs any it can't find (`Channel not found for MASTERY_CHANNEL_ID ...`). With the default `TASK_START_DELAY`, the first achievement scan waits for the next `:00` or `:30`.

To keep it running in the background, set it up as a service: see [Running on a Raspberry Pi](#running-on-a-raspberry-pi-systemd).

## Configuration

`config.py` is a plain Python file. It holds your API key and bot token, so never commit it or share it. Everything is described in [`config/config_example.py`](config/config_example.py); in short:

| Setting | Default | What it does |
|---|---|---|
| `api_username`, `api_key` | | Your RetroAchievements username and Web API key. |
| `secondary_api_username`, `secondary_api_key` | empty | Optional second credential, used only when the first one is rate limited (429). Leave empty to disable. |
| `token` | | Your Discord bot token. |
| `users` | `[]` | RetroAchievements usernames to track, for example `["Player1", "Player2"]`. |
| `BASE_URL` | `https://retroachievements.org` | Used to build links and image URLs. |
| `DISCORD_IMAGE` | transparent image | Set as every embed's image so all embeds have the same width. Best left alone. |
| `RETRO_DAILY_IMAGE` | RA logo | Icon in the daily overview's header. |
| `ACHIEVEMENTS_CHANNEL_ID`, `MASTERY_CHANNEL_ID`, `DAILY_OVERVIEW_CHANNEL_ID` | | Channels to post to. With Developer Mode on in Discord, right-click a channel and choose Copy Channel ID. Numbers and quoted text both work. |
| `RETROACHIEVEMENTS_INTERVAL` | `30` | Minutes between achievement scans. |
| `PRESENCE_INTERVAL` | `120` | Minutes between presence updates (minimum 1). |
| `ACHIEVEMENT_EMBED_STYLE` | `2` | `2`: achievement title on top; Unlock Ratio, Points, Progress fields. `1`: game and unlock count in the text; Achievement, Points, Completion fields. |
| `PRESENCE_ACTIVE_WINDOW_DAYS` | `3` | Only games played within this many days can appear in the presence. |
| `PRESENCE_RECENT_GAMES_COUNT` | `2` | How many recently played games to fetch per user. |
| `RA_REQUEST_GAP_SECONDS` | `1.0` | Minimum time between two requests on the same API key. |
| `RA_CONNECT_TIMEOUT_SECONDS`, `RA_REQUEST_TIMEOUT_SECONDS` | `5`, `20` | Request timeouts. |
| `RA_TRANSIENT_RETRY_DELAY_SECONDS`, `RA_MAX_TRANSIENT_RETRIES` | `3`, `1` | Retry policy for timeouts, connection errors and 5xx responses. |
| `RA_RATE_LIMIT_COOLDOWN_SECONDS` | `60` | How long to rest an API key after a 429 (longer if the server says so). |
| `RA_SECONDARY_MODE` | `"fallback"` | `"fallback"` enables the second credential; any other value disables it. |
| `DAILY_OVERVIEW_TIMEZONE` | `"America/New_York"` | IANA timezone for the daily overview's time and for dates shown in embed footers. |
| `DAILY_OVERVIEW_TIME` | `"00:00"` | When the daily overview runs (24-hour `HH:MM`, local to the timezone above). It covers the 24 hours before that. |
| `DAILY_OVERVIEW_EXCLUSIVE_WINDOW_MINUTES` | `30` | Minutes after `DAILY_OVERVIEW_TIME` during which only daily-overview requests may start. `0` turns this off. |
| `EMBED_IMAGE_TIMEOUT_SECONDS` | `5` | Timeout for downloading the images used to pick embed colors. |
| `TASK_START_DELAY` | all `True` | Per task: `True` waits for the first scheduled slot; `False` runs it once right at startup. |

Settings from `PRESENCE_ACTIVE_WINDOW_DAYS` down have defaults in the code, so an older `config.py` without them keeps working. Restart the bot after changing `config.py`.

### Console emoji

Embeds show a console emoji next to the game name. By default that's :video_game:. To use your own custom emoji, upload them to a server the bot is in and create `emoji.json` in the config folder, mapping each console's short name in lowercase to the emoji's ID:

```json
{
    "gba": "123456789012345678",
    "ps2": "123456789012345679"
}
```

Short names come from `utils/consoles.py`, which covers 27 consoles across Nintendo, Sony, Sega and others (for example "Game Boy Advance" is `gba` and "PlayStation 2" is `ps2`); consoles not listed there use their full name, lowercased. See `emoji_example.json`. If `emoji.json` is missing, the bot creates an empty one. If the file is broken, the bot logs a warning and leaves it as it is. Restart the bot after editing it.

## Folders

Code, config and data can live in separate folders, so updating the code never touches your settings or data. `utils/paths.py` decides where each one is:

**Config folder** (`config.py`, `emoji.json`), first match wins:

1. `$RETROCORD_CONFIG_DIR`
2. `~/.config/retrocord-dx`, if it contains `config.py`
3. the code folder itself (`config/config.py` and `emoji.json` next to `bot.py`)

**Data folder** (caches and logs), first match wins:

1. `$RETROCORD_DATA_DIR`
2. `~/.local/share/retrocord-dx`, if that folder exists
3. the code folder itself

Paths never depend on the folder you start the bot from. If `RETROCORD_CONFIG_DIR` is set but has no `config.py`, the bot stops with "Config file not found".

The data folder holds:

| File | What's in it |
|---|---|
| `games.json` | Recently played games per user, for the presence. |
| `image_cache.json` | The embed color picked for each image URL. |
| `api_cache.json` | Achievement distributions (mastery rarity, hardcore and softcore), kept for 24 hours. |
| `logs/` | Log files, named after the day the bot was started. |

All of these are created when needed and can be deleted while the bot is stopped; they are rebuilt.

## Running on a Raspberry Pi (systemd)

The [Setup](#setup) steps already use this layout:

```
~/retrocord-dx/
├── bot/       git checkout of this repo, with its virtual environment in bot/.venv
├── config/    config.py (chmod 600) and emoji.json
└── data/      games.json, caches, logs/
```

To run the bot as a service that starts on boot and restarts after a crash, create `/etc/systemd/system/retrocord-dx.service`, replacing `pi` with your username:

```ini
[Unit]
Description=Retrocord DX Discord bot
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=pi
Group=pi
WorkingDirectory=/home/pi/retrocord-dx/bot
Environment=PYTHONUNBUFFERED=1
Environment=RETROCORD_CONFIG_DIR=/home/pi/retrocord-dx/config
Environment=RETROCORD_DATA_DIR=/home/pi/retrocord-dx/data
ExecStart=/home/pi/retrocord-dx/bot/.venv/bin/python bot.py
KillSignal=SIGINT
TimeoutStopSec=30
Restart=on-failure
RestartSec=30

[Install]
WantedBy=multi-user.target
```

`KillSignal=SIGINT` lets the bot log out of Discord cleanly when stopped. Enable and start it:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now retrocord-dx
```

Watch the log (the bot's output also goes to the systemd journal):

```sh
journalctl -u retrocord-dx -f
```

Only run one copy of the bot at a time, or every post is sent twice.

### Deploying an update

1. Pull the new code:

   ```sh
   cd ~/retrocord-dx/bot && git pull
   ```

2. If `requirements.txt` changed, update the packages: `.venv/bin/pip install -r requirements.txt`.
3. Restart the bot between :05 and :25 past the hour, away from the :00 and :30 achievement scans, and not in the first 40 minutes after `DAILY_OVERVIEW_TIME` (the daily overview):

   ```sh
   sudo systemctl restart retrocord-dx
   ```

4. Watch the log until the bot logs in and the next scan finishes cleanly.

With the default `TASK_START_DELAY`, a restart posts nothing right away. The first scan after a restart looks back one normal interval.

## Running the tests

The tests use only the standard library's `unittest` and make no network requests. They need the bot's packages installed and a config file, so point them at a throwaway config and data folder, never your real ones:

```sh
mkdir -p /tmp/retrocord-test/config /tmp/retrocord-test/data
cp config/config_example.py /tmp/retrocord-test/config/config.py
RETROCORD_CONFIG_DIR=/tmp/retrocord-test/config \
RETROCORD_DATA_DIR=/tmp/retrocord-test/data \
.venv/bin/python -m unittest discover -s tests
```

Run this from the code folder. The tests print plenty of log output; the summary at the end should say `OK`.

## Credits

Retrocord DX started as a copy of [Retrocord](https://github.com/zeroquinc/Retrocord), created by [zeroquinc](https://github.com/zeroquinc). The core idea and much of the bot come from their work: tracking RetroAchievements players, the achievement and mastery embeds, the daily overview, the rotating Discord presence, console emoji and the overall code layout. Thank you, zeroquinc, for building it and releasing it under the GPL.

**Modification notice:** Retrocord DX is a modified version of Retrocord, changed substantially since February 8, 2026. The changes began as small tweaks in a fork, [Retrocord-tweaks](https://github.com/gorbster37/Retrocord-tweaks). As they grew into a much larger rework, the fork was outgrowing its original purpose, so on December 9, 2026 the code moved to this repository as Retrocord DX, and the fork was archived. Changes up to that date are recorded in Retrocord-tweaks; later changes are recorded in this repository's commit history. It is released under the same GNU General Public License v3.0.

## Development

I'm a software engineer with 7+ years of experience in the field. Retrocord DX is a side project: a bot I run for my friends on Discord.

The project is developed with AI assistance from [Claude Code](https://claude.com/claude-code). I review and test every change before it's merged.

## License

Licensed under the GNU General Public License v3.0. See [LICENSE](LICENSE).
