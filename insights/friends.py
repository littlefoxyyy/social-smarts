"""Friends, and which history entries are shared with them.

A row in friend_links means that user_id wants friend_id as a friend. Two users are friends
only when both rows exist, so a request is one row and accepting it adds the other. Every
read of a shared entry checks this again, so ending a friendship ends the access.

Other users are named by their friend code, never by their Clerk user ID.
"""

import re
import secrets

from .database import DatabaseError
from .errors import InsightsError
from .text import one_line

LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"     # without 0, O, 1, I and L, which look alike
CODE_LENGTH = 10
NAME_LENGTH = 40
TABLES = (
    """
CREATE TABLE IF NOT EXISTS profiles (
    user_id TEXT NOT NULL PRIMARY KEY,
    code    TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL
) WITHOUT ROWID""",
    """
CREATE TABLE IF NOT EXISTS friend_links (
    user_id   TEXT NOT NULL,
    friend_id TEXT NOT NULL,
    PRIMARY KEY (user_id, friend_id)
) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS friend_links_back ON friend_links (friend_id)",
    """
CREATE TABLE IF NOT EXISTS shares (
    owner_id  TEXT NOT NULL,
    entry_id  TEXT NOT NULL,
    friend_id TEXT NOT NULL,
    PRIMARY KEY (owner_id, entry_id, friend_id)
) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS shares_to ON shares (friend_id, entry_id)",
)
# Shares "s" that may be read now: the entry "a" still exists and both users are still friends.
READABLE = """
FROM shares s
JOIN analyses a ON a.user_id = s.owner_id AND a.id = s.entry_id
JOIN profiles p ON p.user_id = s.owner_id
JOIN friend_links given ON given.user_id = s.owner_id AND given.friend_id = s.friend_id
JOIN friend_links taken ON taken.user_id = s.friend_id AND taken.friend_id = s.owner_id
WHERE s.friend_id = ?"""


class Friends:
    def __init__(self, database):
        self.database = database

    def overview(self, user):
        """The user's own profile, friends, and requests in both directions."""
        me = self._query("SELECT code, name FROM profiles WHERE user_id = ?", user)
        people = self._query(
            "SELECT p.code, p.name, mine.user_id IS NOT NULL AS wanted, theirs.user_id IS NOT NULL AS wants "
            "FROM profiles p "
            "LEFT JOIN friend_links mine ON mine.user_id = ? AND mine.friend_id = p.user_id "
            "LEFT JOIN friend_links theirs ON theirs.friend_id = ? AND theirs.user_id = p.user_id "
            "WHERE p.user_id IN (SELECT friend_id FROM friend_links WHERE user_id = ? "
            "UNION SELECT user_id FROM friend_links WHERE friend_id = ?) "
            "ORDER BY p.name COLLATE NOCASE, p.code", user, user, user, user)

        def pick(wanted, wants):
            return [{"code": shown(p["code"]), "name": p["name"]} for p in people
                    if (bool(p["wanted"]), bool(p["wants"])) == (wanted, wants)]

        return {
            "me": {"code": shown(me[0]["code"]), "name": me[0]["name"]} if me else None,
            "friends": pick(True, True), "requests": pick(False, True), "sent": pick(True, False),
        }

    def set_name(self, user, name):
        """Choose the name others see. The first time, this also creates the friend code."""
        name = one_line(name)
        if not name or len(name) > NAME_LENGTH:
            raise InsightsError("friend_name_invalid")
        code = "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH))
        self._query("INSERT INTO profiles (user_id, code, name) VALUES (?, ?, ?) "
                    "ON CONFLICT (user_id) DO UPDATE SET name = excluded.name", user, code, name)

    def add(self, user, code):
        """Send a request, or accept the one this person already sent."""
        if not self._query("SELECT 1 FROM profiles WHERE user_id = ?", user):
            raise InsightsError("friend_name_invalid")
        other = self._person(code)
        if other == user:
            raise InsightsError("friend_self")
        self._query("INSERT INTO friend_links (user_id, friend_id) VALUES (?, ?) ON CONFLICT DO NOTHING", user, other)

    def remove(self, user, code):
        """End a friendship, decline a request or withdraw one. Shares in both directions end too."""
        other = self._person(code)
        both = (user, other, other, user)
        self._query("DELETE FROM shares WHERE (owner_id = ? AND friend_id = ?) OR (owner_id = ? AND friend_id = ?)", *both)
        self._query("DELETE FROM friend_links WHERE (user_id = ? AND friend_id = ?) OR (user_id = ? AND friend_id = ?)", *both)

    # Sharing

    def share(self, user, entry_id, code):
        other = self._person(code)
        links = self._query("SELECT 1 FROM friend_links WHERE (user_id = ? AND friend_id = ?) OR (user_id = ? AND friend_id = ?)",
                            user, other, other, user)
        if len(links) != 2:
            raise InsightsError("friend_not_found")
        # Selecting from analyses makes sure the entry exists and belongs to this user.
        self._query("INSERT INTO shares (owner_id, entry_id, friend_id) "
                    "SELECT user_id, id, ? FROM analyses WHERE user_id = ? AND id = ? ON CONFLICT DO NOTHING",
                    other, user, entry_id)

    def unshare(self, user, entry_id, code):
        self._query("DELETE FROM shares WHERE owner_id = ? AND entry_id = ? AND friend_id = ?",
                    user, entry_id, self._person(code))

    def shared_with(self, user, entry_id):
        """The codes of the friends who can open this entry."""
        rows = self._query("SELECT p.code FROM shares s JOIN profiles p ON p.user_id = s.friend_id "
                           "WHERE s.owner_id = ? AND s.entry_id = ?", user, entry_id)
        return [shown(row["code"]) for row in rows]

    def sharer(self, user, entry_id):
        """The user ID and name of the friend who shares this entry with the user."""
        rows = self._query(f"SELECT s.owner_id, p.name {READABLE} AND s.entry_id = ?", user, entry_id)
        if not rows:
            raise InsightsError("share_ended")
        return rows[0]["owner_id"], rows[0]["name"]

    def _person(self, code):
        code = re.sub(r"[\s-]", "", code).upper()
        rows = self._query("SELECT user_id FROM profiles WHERE code = ?", code)
        if not rows:
            raise InsightsError("friend_not_found")
        return rows[0]["user_id"]

    def _query(self, sql, *values):
        try:
            return self.database.query(sql, *values)
        except DatabaseError as error:
            raise InsightsError("friends_unavailable") from error


def shown(code):
    return f"{code[:5]}-{code[5:]}"
