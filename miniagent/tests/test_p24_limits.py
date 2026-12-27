"""离线验证工具循环、HTTP 重试和按实际 token 用量记账。"""
import io
import json
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

from miniagent.core.hooks import EventBus, EventType
from miniagent.core.message import Message
from miniagent.llm import LLMClient
from miniagent.runtime.budget import Budget, BudgetExceeded
from miniagent.runtime.retry import LoopDetected, LoopDetector, NonRetryableError, with_retry


def test_equivalent_json_counts_as_one_action_but_arguments_stay_intact():
    detector = LoopDetector(window=2)
    detector.check("query", '{"filters":{"a":1,"b":"北京"},"limit":2}')
    args = json.dumps({"limit": 2, "filters": {"b": "北京", "a": 1}})
    with pytest.raises(LoopDetected) as err:
        detector.check("query", args)
    assert err.value.tool_args == args
    assert err.value.period == 1


def test_different_arrays_and_non_json_are_not_accidentally_merged():
    detector = LoopDetector(window=2)
    for args in ['{"ids":[1,2]}', '{"ids":[2,1]}', '{"ids":["2",1]}', 'foo', 'bar']:
        detector.check("query", args)
    with pytest.raises(LoopDetected):
        detector.check("query", "bar")


def test_alternating_cycle_stops_on_last_call_of_third_round():
    detector = LoopDetector(window=3, max_period=2)
    for name in "XABABA":
        detector.check(name, "{}")
    with pytest.raises(LoopDetected) as err:
        detector.check("B", "{ }")
    assert (err.value.period, err.value.times) == (2, 3)
    detector.reset()
    detector.check("B", "{}")


def test_enabling_longer_cycles_keeps_single_action_detection():
    detector = LoopDetector(window=2, max_period=2)
    detector.check("A", "{}")
    detector.check("B", "{}")
    with pytest.raises(LoopDetected):
        detector.check("B", "{}")


def test_alternation_is_opt_in_and_zero_disables_the_guard():
    detector = LoopDetector(window=2)
    disabled = LoopDetector(window=0, max_period=2)
    for name in "ABABAB":
        detector.check(name, "{}")
        disabled.check("A", "{}")
    assert disabled.recent == []


def _error(code):
    return HTTPError("https://example.invalid", code, "offline", {}, io.BytesIO(b"mock"))


def _success(usage):
    body = {"choices": [{"message": {"content": "回答"}}], "usage": usage}
    return io.BytesIO(json.dumps(body).encode())


@pytest.mark.parametrize("code", [400, 401, 403, 404, 422])
def test_permanent_http_errors_are_never_retried_by_either_layer(code):
    client = LLMClient({"model": "mock", "retries": 2})
    with patch("urllib.request.urlopen", side_effect=_error(code)) as http, patch("time.sleep") as wait:
        with pytest.raises(NonRetryableError, match=str(code)):
            with_retry(lambda: client.chat([]), max_retries=2, sleep=wait)
    assert http.call_count == 1
    wait.assert_not_called()


@pytest.mark.parametrize("code", [408, 425, 429, 503])
def test_transient_http_errors_can_recover_via_the_outer_retry(code):
    client = LLMClient({"model": "mock", "retries": 0})
    waits = []
    with patch("urllib.request.urlopen", side_effect=[_error(code), _success(None)]) as http:
        reply = with_retry(lambda: client.chat([]), max_retries=2, sleep=waits.append)
    assert http.call_count == 2 and len(waits) == 1
    assert reply.content == "回答"


@pytest.mark.parametrize("retries", [0, 2])
def test_cli_assembly_limits_actual_http_attempts(retries):
    from miniagent.cli import main

    with (patch("dotenv.load_dotenv", return_value=False),
          patch.dict("os.environ", {"DASHSCOPE_API_KEY": "offline"}),
          patch("urllib.request.urlopen", side_effect=TimeoutError("offline")) as http,
          patch("time.sleep")):
        code = main(["run", "test", "--max-retries", str(retries)])
    assert code != 0
    assert http.call_count == retries + 1


@pytest.mark.parametrize("usage,expected", [
    ({"total_tokens": 97, "prompt_tokens": 90, "completion_tokens": 7}, 97),
    ({"total_tokens": 30}, 30),
    ({"input_tokens": 16, "output_tokens": 0}, 16),
    ({"prompt_tokens": 9, "completion_tokens": 3}, 12),
    ({"prompt_tokens": 9}, 11),
    ({"total_tokens": -1, "input_tokens": True, "output_tokens": "invalid"}, 4),
    (None, 4),
])
def test_provider_usage_flows_from_http_to_budget_with_estimate_fallback(usage, expected):
    client = LLMClient({"model": "mock", "retries": 0})
    prompt = [Message.user("问题")]
    budget = Budget(max_tokens=expected - 1)
    bus = EventBus()
    budget.attach(bus)
    bus.emit(EventType.RUN_START)
    bus.emit(EventType.LLM_START, messages=prompt)
    with patch("urllib.request.urlopen", return_value=_success(usage)):
        reply = client.chat(prompt)
    assert reply.extra.get("usage") == usage
    bus.emit(EventType.LLM_END, reply=reply)
    assert budget.used_tokens == expected
    assert budget.used_cost == pytest.approx(expected / 1000 * budget.price_per_1k)
    with pytest.raises(BudgetExceeded):
        budget.check()
