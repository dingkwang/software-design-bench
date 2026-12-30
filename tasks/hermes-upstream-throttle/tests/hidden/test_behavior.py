"""Behavior tests through agent.error_classifier.classify_api_error(), which exists at base."""
import pytest

from agent.error_classifier import FailoverReason, classify_api_error

UPSTREAM = {"error": {"type": "server_error",
                      "message": "Upstream request failed: Rate limit exceeded. Please try again later."}}
WINDOW = {"type": "error", "error": {"type": "GoUsageLimitError", "message": "Weekly usage limit reached."},
          "metadata": {"limitName": "weekly"}}
PLAIN = {"error": {"type": "rate_limit_error", "message": "Rate limit exceeded. Please try again later."}}


class ApiError(Exception):
    status_code = 429

    def __init__(self, body):
        super().__init__(f"Error code: 429 - {body}")
        self.body = body


def _classify(body, provider="opencode-go"):
    return classify_api_error(ApiError(body), provider=provider, model="kimi-k2.6")


def test_upstream_throttle_keeps_the_key():
    verdict = _classify(UPSTREAM)
    assert verdict.reason is FailoverReason.upstream_rate_limit
    assert verdict.should_fallback is True


def test_plan_window_is_still_billing():
    assert _classify(WINDOW).reason is FailoverReason.billing


@pytest.mark.parametrize("body,provider", [(UPSTREAM, "deepseek"), (PLAIN, "opencode-go"), (PLAIN, "deepseek")])
def test_other_429s_are_still_rate_limits(body, provider):
    assert _classify(body, provider).reason is FailoverReason.rate_limit
