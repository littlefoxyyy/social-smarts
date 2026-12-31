"""A Cloudflare D1 database, through its web API. Values are always sent apart from the SQL."""

import json
import urllib.error
import urllib.request

ADDRESS = "https://api.cloudflare.com/client/v4/accounts/{}/d1/database/{}/query"


class DatabaseError(OSError):
    """D1 could not be reached or refused the query."""


class D1:
    def __init__(self, account_id, database_id, token):
        self.address = ADDRESS.format(account_id, database_id)
        self._token = token

    def query(self, sql, *values):
        """Run one statement and return its rows as dictionaries."""
        request = urllib.request.Request(
            self.address, json.dumps({"sql": sql, "params": values}).encode(), method="POST",
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json", "User-Agent": "python"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            raise DatabaseError(f"D1: {_reason(error)}") from error
        except (OSError, ValueError) as error:
            raise DatabaseError(f"D1: {error}") from error
        if not reply.get("success"):
            raise DatabaseError(f"D1: {reply.get('errors')}")
        return reply["result"][0]["results"]


def _reason(error):
    try:
        return "; ".join(item["message"] for item in json.load(error)["errors"]) or f"HTTP {error.code}"
    except (OSError, ValueError, KeyError, TypeError):
        return f"HTTP {error.code}"
