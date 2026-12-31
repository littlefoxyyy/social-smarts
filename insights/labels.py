"""Labels a user puts on their own history entries. Friends never see them.

A label is only its name on an entry: it exists while at least one entry has it.
"""

from .database import DatabaseError
from .errors import InsightsError
from .text import one_line

LABEL_LENGTH = 30
TABLES = ("""
CREATE TABLE IF NOT EXISTS entry_labels (
    user_id  TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    label    TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (user_id, label, entry_id)
) WITHOUT ROWID""",)


class Labels:
    def __init__(self, database):
        self.database = database

    def all(self, user):
        """Every label the user has, with the number of entries that have it."""
        return self._query("SELECT label AS name, COUNT(*) AS entries FROM entry_labels "
                           "WHERE user_id = ? GROUP BY label ORDER BY label", user)

    def add(self, user, entry_id, label):
        label = one_line(label)
        if not label or len(label) > LABEL_LENGTH:
            raise InsightsError("label_invalid")
        # "resep" joins an existing "Resep". Selecting from analyses makes sure the entry is the user's own.
        used = self._query("SELECT label FROM entry_labels WHERE user_id = ? AND label = ? LIMIT 1", user, label)
        self._query("INSERT INTO entry_labels (user_id, entry_id, label) "
                    "SELECT user_id, id, ? FROM analyses WHERE user_id = ? AND id = ? ON CONFLICT DO NOTHING",
                    used[0]["label"] if used else label, user, entry_id)

    def remove(self, user, entry_id, label):
        self._query("DELETE FROM entry_labels WHERE user_id = ? AND entry_id = ? AND label = ?", user, entry_id, label)

    def on(self, user, entry_id):
        rows = self._query("SELECT label FROM entry_labels WHERE user_id = ? AND entry_id = ? ORDER BY label", user, entry_id)
        return [row["label"] for row in rows]

    def _query(self, sql, *values):
        try:
            return self.database.query(sql, *values)
        except DatabaseError as error:
            raise InsightsError("labels_unavailable") from error
