"""Provider-agnostic AI gateway (ARCHITECTURE.md §7, ADR-020).

A provider takes a system prompt and a user message and returns one parsed,
schema-validated object plus token usage. It gets no tools: the model cannot
call the Google Ads API or anything else (SECURITY.md T-14). The API key is
passed in from the OS vault for one call and never stored on the object
longer than the client that uses it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
from pydantic import ValidationError

from webyuz_backend.ai.analysis import AccountAnalysis

Effort = Literal["low", "medium", "high", "xhigh", "max"]
FALLBACK_BETA = "server-side-fallback-2026-07-01"
REQUEST_TIMEOUT_S = 300.0


class AIError(Exception):
    """A failed AI call. ``code`` is stored and shown; the message never holds secrets."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class AIRequest:
    model: str
    system: str
    user: str
    max_output_tokens: int
    effort: Effort


@dataclass(frozen=True, slots=True)
class AIResponse:
    analysis: AccountAnalysis
    model: str  # the model that actually served the call (may be a fallback)
    input_tokens: int
    output_tokens: int
    request_id: str | None


class AIProvider(Protocol):
    name: str

    def analyze(self, request: AIRequest) -> AIResponse: ...


# Builds a provider for one call from the API key read out of the vault.
ProviderFactory = Callable[[str], AIProvider]


class AnthropicProvider:
    """Claude via the official ``anthropic`` SDK with structured outputs.

    * ``output_format`` = the Pydantic model: the API constrains the answer to
      its JSON Schema and the SDK validates it again on our side.
    * Server-side refusal fallback (``fallbacks="default"``): if a safety
      classifier declines, the API re-runs the call on a fallback model in the
      same request. A final ``stop_reason == "refusal"`` is reported as such.
    * Effort is set explicitly (Opus 5.5 defaults to ``medium``); thinking is
      adaptive and always on for this model.
    """

    name = "anthropic"

    def __init__(self, api_key: str, *, client: anthropic.Anthropic | None = None) -> None:
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=REQUEST_TIMEOUT_S, max_retries=2
        )

    def analyze(self, request: AIRequest) -> AIResponse:
        try:
            msg = self._client.beta.messages.parse(
                model=request.model,
                max_tokens=request.max_output_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.user}],
                output_format=AccountAnalysis,
                output_config={"effort": request.effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise AIError("ai_auth_failed", "AI anahtarı geçersiz veya iptal edilmiş.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise AIError("ai_permission_denied", "AI anahtarının bu modele izni yok.") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("ai_rate_limited", "AI sağlayıcısı istek sınırına ulaşıldı.") from exc
        except anthropic.BadRequestError as exc:
            raise AIError("ai_bad_request", "AI sağlayıcısı isteği reddetti.") from exc
        except anthropic.APIStatusError as exc:
            raise AIError("ai_provider_error", f"AI sağlayıcı hatası ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("ai_unreachable", "AI sağlayıcısına bağlanılamadı.") from exc
        except ValidationError as exc:
            raise AIError("ai_invalid_output", "AI yanıtı beklenen yapıda değil.") from exc

        usage = msg.usage
        in_tok = int(usage.input_tokens or 0) + int(
            getattr(usage, "cache_creation_input_tokens", 0) or 0
        )
        in_tok += int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        out_tok = int(usage.output_tokens or 0)
        if msg.stop_reason == "refusal":
            raise AIUsageError(
                "ai_refused", "Model bu isteği yanıtlamayı reddetti.", msg.model, in_tok, out_tok
            )
        if msg.stop_reason == "max_tokens":
            raise AIUsageError(
                "ai_truncated", "AI yanıtı uzunluk sınırında kesildi.", msg.model, in_tok, out_tok
            )
        parsed = msg.parsed_output
        if not isinstance(parsed, AccountAnalysis):
            raise AIUsageError(
                "ai_invalid_output", "AI yanıtı beklenen yapıda değil.", msg.model, in_tok, out_tok
            )
        return AIResponse(
            analysis=parsed,
            model=msg.model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            request_id=getattr(msg, "_request_id", None),
        )


class AIUsageError(AIError):
    """A failure after the provider billed tokens; usage is kept for cost accounting."""

    def __init__(
        self, code: str, message: str, model: str, input_tokens: int, output_tokens: int
    ) -> None:
        super().__init__(code, message)
        self.model = model
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
