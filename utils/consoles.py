"""Short names for RetroAchievements console names, used in embeds and the presence status.

The short name is also the key looked up in emoji.json (lowercased), so
"Game Boy Advance" -> "GBA" -> emoji.json key "gba". Consoles not listed
here keep their full name.
"""

CONSOLE_NAME_MAP = {
    "NES/Famicom": "NES",
    "Nintendo Entertainment System": "NES",
    "Famicom": "FC",
    "SNES/Super Famicom": "SNES",
    "Super Nintendo Entertainment System": "SNES",
    "Super Famicom": "SFC",
    "Virtual Boy": "VB",
    "PlayStation 1": "PS1",
    "PlayStation 2": "PS2",
    "PlayStation Portable": "PSP",
    "Nintendo 64": "N64",
    "GameCube": "GC",
    "Wii": "Wii",
    "Wii U": "Wii U",
    "Nintendo DS": "NDS",
    "Nintendo 3DS": "3DS",
    "Game Boy": "GB",
    "Game Boy Color": "GBC",
    "Game Boy Advance": "GBA",
    "Master System": "SMS",
    "Mega Drive": "MD",
    "Genesis": "GEN",
    "Sega CD": "SCD",
    "32X": "32X",
    "Saturn": "SAT",
    "Dreamcast": "DC",
    "Game Gear": "GG",
}
