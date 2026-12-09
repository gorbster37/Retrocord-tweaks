"""The Profile model: a RetroAchievements user profile (API_GetUserProfile)."""

import time

from config.config import BASE_URL
from utils.formatting import format_points


class Profile:
    """
    A user's profile: name, avatar and point totals. Missing fields become
    "N/A" (0 for counts and points).
    """

    def __init__(self, data: dict):
        self.user = data.get('User', "N/A")
        self.user_pic = f"{BASE_URL}{data.get('UserPic', '')}"
        # The avatar URL with a timestamp added, so Discord fetches the current
        # avatar instead of showing an old cached one.
        self.user_pic_unique = f"{self.user_pic}?timestamp={int(time.time())}"
        self.user_url = f"{BASE_URL}/user/{self.user}"
        self.member_since = data.get('MemberSince', "N/A")
        self.rich_presence_msg = data.get('RichPresenceMsg', "N/A")
        self.last_game_id = data.get('LastGameID', "N/A")
        self.contrib_count = data.get('ContribCount', 0)
        self.contrib_yield = data.get('ContribYield', 0)
        # Hardcore points.
        self.total_points = data.get('TotalPoints', 0)
        self.total_points_format = format_points(self.total_points)
        self.total_softcore_points = data.get('TotalSoftcorePoints', 0)
        self.total_softcore_points_format = format_points(self.total_softcore_points)
        # RetroPoints.
        self.total_true_points = data.get('TotalTruePoints', 0)
        self.total_true_points_format = format_points(self.total_true_points)
        self.permissions = data.get('Permissions', "N/A")
        self.untracked = data.get('Untracked', "N/A")
        self.id = data.get('ID', "N/A")
        self.user_wall_active = data.get('UserWallActive', "N/A")
        self.motto = data.get('Motto', "N/A")
