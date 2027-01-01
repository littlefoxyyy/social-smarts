"""Groups, their members, and the history entries shared in them.

Anyone may join a public group. A private group is only visible to its members and to people
its author invites. A row in group_members is an invitation until `joined` is 1. Every read of
a shared entry checks that both the reader and the person who shared it are still members.

Members are named by an ID that only means something inside one group, so joining a group
gives nobody's friend code or Clerk user ID away.
"""

import re
import secrets

from .database import DatabaseError
from .errors import InsightsError
from .text import one_line

GROUP_ID = re.compile(r"[0-9a-f]{16}")
NAME_LENGTH = 60
FOUND = 30                            # public groups shown at once; searching finds the others
TABLES = (
    """
CREATE TABLE IF NOT EXISTS user_groups (
    id       TEXT NOT NULL PRIMARY KEY,
    owner_id TEXT NOT NULL,
    name     TEXT NOT NULL,
    private  INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID""",
    """
CREATE TABLE IF NOT EXISTS group_members (
    group_id   TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    id         TEXT NOT NULL,
    joined     INTEGER NOT NULL,
    invited_by TEXT,
    PRIMARY KEY (group_id, user_id)
) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS group_members_of ON group_members (user_id)",
    """
CREATE TABLE IF NOT EXISTS group_posts (
    group_id TEXT NOT NULL,
    id       TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    PRIMARY KEY (group_id, id),
    UNIQUE (owner_id, entry_id, group_id)
) WITHOUT ROWID""",
)
# Posts "s" in a group that may be read now: the entry "a" still exists, and both the reader and "p" are members.
READABLE = """
FROM group_posts s
JOIN user_groups g ON g.id = s.group_id
JOIN analyses a ON a.user_id = s.owner_id AND a.id = s.entry_id
JOIN profiles p ON p.user_id = s.owner_id
JOIN group_members reader ON reader.group_id = s.group_id AND reader.joined = 1
JOIN group_members sharer ON sharer.group_id = s.group_id AND sharer.joined = 1 AND sharer.user_id = s.owner_id
WHERE reader.user_id = ? AND s.group_id = ?"""
SUMMARY = """
SELECT g.id, g.name, g.private, p.name AS author,
    (SELECT COUNT(*) FROM group_members c WHERE c.group_id = g.id AND c.joined = 1) AS members
FROM user_groups g JOIN profiles p ON p.user_id = g.owner_id"""


class Groups:
    def __init__(self, database, friends):
        self.database, self.friends = database, friends

    def overview(self, user):
        """The groups the user is in, and the invitations waiting for an answer."""
        rows = self._query(
            "SELECT s.*, m.joined, i.name AS invited_by "
            f"FROM group_members m JOIN ({SUMMARY}) s ON s.id = m.group_id "
            "LEFT JOIN profiles i ON i.user_id = m.invited_by "
            "WHERE m.user_id = ? ORDER BY s.name COLLATE NOCASE, s.id", user)
        return {
            "named": self._named(user),
            "mine": [_shown(row) for row in rows if row["joined"]],
            "invitations": [_shown(row) | {"invited_by": row["invited_by"]} for row in rows if not row["joined"]],
        }

    def find(self, user, words=""):
        """Public groups the user is not in, the largest first."""
        rows = self._query(
            f"{SUMMARY} WHERE g.private = 0 AND instr(lower(g.name), lower(?)) > 0 "
            "AND NOT EXISTS (SELECT 1 FROM group_members m WHERE m.group_id = g.id AND m.user_id = ?) "
            "ORDER BY members DESC, g.name COLLATE NOCASE, g.id LIMIT ?", one_line(words), user, FOUND + 1)
        return {"items": [_shown(row) for row in rows[:FOUND]], "more": len(rows) > FOUND}

    def show(self, user, group):
        """One group, for its members only."""
        rows = self._query(
            f"SELECT s.*, g.owner_id = m.user_id AS own FROM ({SUMMARY}) s JOIN user_groups g ON g.id = s.id "
            "JOIN group_members m ON m.group_id = s.id AND m.joined = 1 WHERE m.user_id = ? AND s.id = ?", user, group)
        if not rows:
            raise InsightsError("group_not_found")
        own, private = bool(rows[0]["own"]), bool(rows[0]["private"])
        people = self._query(
            "SELECT m.id, p.name, m.joined, m.user_id = g.owner_id AS author, m.user_id = ? AS you "
            "FROM group_members m JOIN user_groups g ON g.id = m.group_id JOIN profiles p ON p.user_id = m.user_id "
            "WHERE m.group_id = ? ORDER BY author DESC, p.name COLLATE NOCASE, m.id", user, group)
        can_invite = own or not private
        friends = self._query(
            "SELECT p.code, p.name FROM friend_links mine "
            "JOIN friend_links theirs ON theirs.user_id = mine.friend_id AND theirs.friend_id = mine.user_id "
            "JOIN profiles p ON p.user_id = mine.friend_id WHERE mine.user_id = ? "
            "AND NOT EXISTS (SELECT 1 FROM group_members m WHERE m.group_id = ? AND m.user_id = p.user_id) "
            "ORDER BY p.name COLLATE NOCASE, p.code", user, group) if can_invite else []
        return {
            **_shown(rows[0]), "own": own, "can_invite": can_invite, "friends": friends,
            "people": [{"id": p["id"], "name": p["name"], "author": bool(p["author"]), "you": bool(p["you"])}
                       for p in people if p["joined"]],
            "invited": [{"id": p["id"], "name": p["name"]} for p in people if not p["joined"]] if own else [],
        }

    def create(self, user, name, private=False):
        name = _name(name)
        self._check_named(user)
        group = secrets.token_hex(8)
        # The author's membership comes first: without the group it is never shown.
        self._query("INSERT INTO group_members (group_id, user_id, id, joined) VALUES (?, ?, ?, 1)",
                    group, user, secrets.token_hex(8))
        self._query("INSERT INTO user_groups (id, owner_id, name, private) VALUES (?, ?, ?, ?)",
                    group, user, name, int(private))
        return group

    def change(self, user, group, name, private):
        name = _name(name)
        self._check_author(user, group)
        self._query("UPDATE user_groups SET name = ?, private = ? WHERE id = ? AND owner_id = ?",
                    name, int(private), group, user)

    def delete(self, user, group):
        self._check_author(user, group)
        # Nothing in a group can be read without this row, so what follows only tidies up.
        self._query("DELETE FROM user_groups WHERE id = ? AND owner_id = ?", group, user)
        self._query("DELETE FROM group_posts WHERE group_id = ?", group)
        self._query("DELETE FROM group_members WHERE group_id = ?", group)

    # Members

    def join(self, user, group):
        """Join a public group, or accept an invitation. Nobody has to approve it."""
        self._check_named(user)
        # One statement, so a group that turns private at this moment cannot be joined.
        self._query(
            "INSERT INTO group_members (group_id, user_id, id, joined) SELECT g.id, ?, ?, 1 FROM user_groups g "
            "WHERE g.id = ? AND (g.private = 0 OR EXISTS ("
            "SELECT 1 FROM group_members m WHERE m.group_id = g.id AND m.user_id = ?)) "
            "ON CONFLICT (group_id, user_id) DO UPDATE SET joined = 1", user, secrets.token_hex(8), group, user)
        self._check_member(user, group)

    def leave(self, user, group):
        """Leave a group or decline an invitation. What the user shared there goes too."""
        if self._query("SELECT 1 FROM user_groups WHERE id = ? AND owner_id = ?", group, user):
            raise InsightsError("group_author_stays")
        self._drop(group, user)

    def invite(self, user, group, code):
        """Any member may invite people to a public group, and only the author to a private one."""
        self._check_member(user, group)
        other = self.friends.person(code)
        if self._query("SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?", group, other):
            raise InsightsError("group_already_in")
        self._query(
            "INSERT INTO group_members (group_id, user_id, id, joined, invited_by) "
            "SELECT id, ?, ?, 0, ? FROM user_groups WHERE id = ? AND (private = 0 OR owner_id = ?) "
            "ON CONFLICT DO NOTHING", other, secrets.token_hex(8), user, group, user)
        if not self._query("SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?", group, other):
            raise InsightsError("group_author_only")

    def remove(self, user, group, member):
        """The author removes a member or withdraws an invitation."""
        self._check_author(user, group)
        rows = self._query("SELECT user_id FROM group_members WHERE group_id = ? AND id = ?", group, member)
        if rows and rows[0]["user_id"] != user:
            self._drop(group, rows[0]["user_id"])

    # Shared entries

    def share(self, user, entry_id, group, post_id):
        """post_id decides the place in the list; see History.new_id."""
        self._check_member(user, group)
        # Selecting from analyses makes sure the entry exists and belongs to this user.
        self._query(
            "INSERT INTO group_posts (group_id, id, owner_id, entry_id) "
            "SELECT m.group_id, ?, a.user_id, a.id FROM analyses a "
            "JOIN group_members m ON m.user_id = a.user_id AND m.joined = 1 "
            "WHERE m.group_id = ? AND a.user_id = ? AND a.id = ? ON CONFLICT DO NOTHING", post_id, group, user, entry_id)

    def unshare(self, user, entry_id, group):
        self._query("DELETE FROM group_posts WHERE owner_id = ? AND entry_id = ? AND group_id = ?", user, entry_id, group)

    def shared_in(self, user, entry_id):
        """The IDs of the groups this entry is shared in."""
        return [row["group_id"] for row in self._query(
            "SELECT group_id FROM group_posts WHERE owner_id = ? AND entry_id = ?", user, entry_id)]

    def remove_post(self, user, group, post_id):
        """Take an entry out of a group: one's own, or any entry in one's own group."""
        self._query(
            "DELETE FROM group_posts WHERE group_id = ? AND id = ? AND (owner_id = ? OR EXISTS ("
            "SELECT 1 FROM user_groups g WHERE g.id = group_posts.group_id AND g.owner_id = ?))", group, post_id, user, user)

    def sharer(self, user, group, post_id):
        """Whose entry a post is: the user ID, entry ID and name."""
        rows = self._query(f"SELECT s.owner_id, s.entry_id, p.name {READABLE} AND s.id = ?", user, group, post_id)
        if not rows:
            raise InsightsError("share_ended")
        return rows[0]["owner_id"], rows[0]["entry_id"], rows[0]["name"]

    def _drop(self, group, user):
        # In this order, so a failure halfway can be repeated and joining again brings nothing back.
        self._query("DELETE FROM group_posts WHERE group_id = ? AND owner_id = ?", group, user)
        self._query("DELETE FROM group_members WHERE group_id = ? AND user_id = ?", group, user)

    def _named(self, user):
        return bool(self._query("SELECT 1 FROM profiles WHERE user_id = ?", user))

    def _check_named(self, user):
        if not self._named(user):
            raise InsightsError("group_needs_name")

    def _check_member(self, user, group):
        if not self._query("SELECT 1 FROM group_members m JOIN user_groups g ON g.id = m.group_id "
                           "WHERE m.user_id = ? AND m.group_id = ? AND m.joined = 1", user, group):
            raise InsightsError("group_not_found")

    def _check_author(self, user, group):
        self._check_member(user, group)
        if not self._query("SELECT 1 FROM user_groups WHERE id = ? AND owner_id = ?", group, user):
            raise InsightsError("group_author_only")

    def _query(self, sql, *values):
        try:
            return self.database.query(sql, *values)
        except DatabaseError as error:
            raise InsightsError("groups_unavailable") from error


def _name(value):
    name = one_line(value)
    if not name or len(name) > NAME_LENGTH:
        raise InsightsError("group_name_invalid")
    return name


def _shown(row):
    return {"id": row["id"], "name": row["name"], "private": bool(row["private"]),
            "author": row["author"], "members": row["members"]}
