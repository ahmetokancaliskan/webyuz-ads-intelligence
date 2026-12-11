"""Minimal OAuth 2.0 client for Google's installed-app flow.

Response bodies and tokens are never logged or put into exception messages:
errors carry only Google's machine-readable ``error`` code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

ADWORDS_SCOPE = "https://www.googleapis.com/auth/adwords"
SCOPES: tuple[str, ...] = ("openid", "email", ADWORDS_SCOPE)
# Optional, read-only, requested later on an existing connection (ADR-024).
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
TAGMANAGER_SCOPE = "https://www.googleapis.com/auth/tagmanager.readonly"
MEASUREMENT_SCOPES: tuple[str, ...] = (ANALYTICS_SCOPE, TAGMANAGER_SCOPE)


@dataclass(frozen=True, slots=True)
class OAuthEndpoints:
    auth_url: str
    token_url: str
    revoke_url: str
    userinfo_url: str


GOOGLE_ENDPOINTS = OAuthEndpoints(
    auth_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",  # noqa: S106  # nosec B106 (URL)
    revoke_url="https://oauth2.googleapis.com/revoke",
    userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
)


class OAuthError(Exception):
    """``code`` is Google's ``error`` value or one of ours (network_error, bad_response)."""

    def __init__(self, code: str, status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status

    @property
    def needs_reauth(self) -> bool:
        return self.code in {"invalid_grant", "unauthorized_client", "invalid_client"}


@dataclass(frozen=True, slots=True)
class TokenResponse:
    access_token: str
    expires_in: int
    refresh_token: str | None
    scopes: tuple[str, ...]

    def __repr__(self) -> str:  # keep tokens out of tracebacks / debug output
        return f"TokenResponse(expires_in={self.expires_in}, scopes={self.scopes})"


@dataclass(frozen=True, slots=True)
class UserInfo:
    subject: str
    email: str
    email_verified: bool


HttpFactory = Callable[[], httpx.Client]


def default_http_factory() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(20.0), follow_redirects=False)


class OAuthClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        endpoints: OAuthEndpoints = GOOGLE_ENDPOINTS,
        http_factory: HttpFactory = default_http_factory,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._endpoints = endpoints
        self._http_factory = http_factory

    def __repr__(self) -> str:
        return "OAuthClient(<redacted>)"

    def authorization_url(
        self,
        *,
        redirect_uri: str,
        state: str,
        code_challenge: str,
        extra_scopes: tuple[str, ...] = (),
        login_hint: str | None = None,
    ) -> str:
        params = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES + extra_scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            # Always ask for consent so Google returns a refresh token even
            # when the account had authorised this client before.
            "prompt": "consent select_account",
        }
        if extra_scopes:
            # Incremental authorization: the new grant keeps the scopes the
            # account already gave, and the user may still decline the new ones.
            params["include_granted_scopes"] = "true"
            params["prompt"] = "consent"
        if login_hint:
            params["login_hint"] = login_hint
        return f"{self._endpoints.auth_url}?{urlencode(params)}"

    def _post_token(self, data: dict[str, str]) -> TokenResponse:
        payload = {"client_id": self._client_id, "client_secret": self._client_secret, **data}
        body = self._request("POST", self._endpoints.token_url, data=payload)
        try:
            return TokenResponse(
                access_token=str(body["access_token"]),
                expires_in=int(body.get("expires_in", 3600)),
                refresh_token=body.get("refresh_token"),
                scopes=tuple(str(body.get("scope", "")).split()),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise OAuthError("bad_response") from exc

    def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> TokenResponse:
        return self._post_token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
            }
        )

    def refresh(self, refresh_token: str) -> TokenResponse:
        return self._post_token({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def revoke(self, token: str) -> None:
        self._request("POST", self._endpoints.revoke_url, data={"token": token}, expect_json=False)

    def userinfo(self, access_token: str) -> UserInfo:
        body = self._request(
            "GET",
            self._endpoints.userinfo_url,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        sub, email = body.get("sub"), body.get("email")
        if not isinstance(sub, str) or not isinstance(email, str) or not sub:
            raise OAuthError("bad_response")
        return UserInfo(subject=sub, email=email, email_verified=bool(body.get("email_verified")))

    def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        expect_json: bool = True,
    ) -> dict[str, Any]:
        try:
            with self._http_factory() as http:
                resp = http.request(method, url, data=data, headers=headers)
        except httpx.HTTPError:
            raise OAuthError("network_error") from None
        if resp.status_code >= 400:
            code = "http_error"
            try:
                err = resp.json().get("error")
                if isinstance(err, str) and err.isascii() and len(err) <= 64:
                    code = err
            except ValueError:
                pass
            raise OAuthError(code, resp.status_code)
        if not expect_json:
            return {}
        try:
            body = resp.json()
        except ValueError as exc:
            raise OAuthError("bad_response") from exc
        if not isinstance(body, dict):
            raise OAuthError("bad_response")
        return body
