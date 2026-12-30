import requests

from retail_bi.orchestration import daily_schedule, is_transient
from retail_bi.exceptions import ExtractionError


def test_only_transient_errors_are_retried():
    assert is_transient(requests.Timeout())
    wrapped = ExtractionError("API unavailable")
    wrapped.__cause__ = requests.ConnectionError()
    assert is_transient(wrapped)
    assert not is_transient(ValueError("invalid schema"))
    assert not is_transient(FileNotFoundError("missing CSV"))
    for status, expected in [(503, True), (404, False)]:
        response = requests.Response()
        response.status_code = status
        assert is_transient(requests.HTTPError(response=response)) is expected


def test_schedule_uses_casablanca_local_time():
    schedule = daily_schedule()
    assert schedule.cron == "0 6 * * *"
    assert schedule.timezone == "Africa/Casablanca"
