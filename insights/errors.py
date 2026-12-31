"""Problems the user can act on. `code` selects the message in text.py."""


class InsightsError(Exception):
    code = "unexpected"

    def __init__(self, code=None, detail=""):
        self.code = code or self.code
        self.detail = detail
        super().__init__(f"{self.code}: {detail}" if detail else self.code)


class Rejected(InsightsError):
    """The link is not a supported single post."""


class Blocked(InsightsError):
    """Nothing in the post could be read. No model may be called."""


class Unreachable(InsightsError):
    """The platform did not respond. `saved` may hold an earlier record."""

    code = "unreachable"
    saved = None


class ModelError(InsightsError):
    """The model gave no usable answer. The evidence record is kept."""
