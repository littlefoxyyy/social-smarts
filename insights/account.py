"""Who is using the app. Clerk signs the user in; this checks the token it issues.

Only public keys are needed, so Clerk's secret key is never asked for.
"""

import base64
import binascii
import re

import jwt

from .errors import InsightsError

USER = re.compile(r"user_[A-Za-z0-9]+")            # also used as a folder name in the history
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
CLOCK_DIFFERENCE = 10                              # seconds this computer's clock may be off


class Clerk:
    def __init__(self, publishable_key, origins):
        self.publishable_key = publishable_key
        self.origins = origins
        self.domain = _domain(publishable_key)
        self.scripts = [
            f"https://{self.domain}/npm/@clerk/ui@1/dist/ui.browser.js",
            f"https://{self.domain}/npm/@clerk/clerk-js@6/dist/clerk.browser.js",
        ]
        self._keys = jwt.PyJWKClient(
            f"https://{self.domain}/.well-known/jwks.json", lifespan=3600, timeout=10,
            headers={"User-Agent": "python"},
        )

    def user(self, token):
        """The user ID in a valid token, or None. May fetch Clerk's public keys."""
        try:
            claims = jwt.decode(
                token, self._keys.get_signing_key_from_jwt(token).key, algorithms=["RS256"],
                issuer=f"https://{self.domain}", leeway=CLOCK_DIFFERENCE,
                options={"require": ["exp", "nbf", "iss", "sub"], "verify_aud": False},
            )
        except jwt.PyJWKClientConnectionError as error:
            raise InsightsError("login_unreachable") from error
        except (jwt.PyJWTError, ValueError):
            return None
        # azp is the page that asked for the token. sts=pending means sign-up is not finished.
        if claims.get("azp", self.origins[0]) not in self.origins or claims.get("sts") == "pending":
            return None
        return claims["sub"] if USER.fullmatch(claims["sub"]) else None


def _domain(key):
    """A publishable key is pk_test_ or pk_live_, then the domain and "$" in base64."""
    kind, _, encoded = key.rpartition("_")
    try:
        domain = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode().removesuffix("$")
    except (binascii.Error, UnicodeDecodeError):
        domain = ""
    if kind not in ("pk_test", "pk_live") or not DOMAIN.fullmatch(domain):
        raise ValueError("CLERK_PUBLISHABLE_KEY is not a Clerk publishable key")
    return domain
