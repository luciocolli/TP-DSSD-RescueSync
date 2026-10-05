"""BonitaClient against an in-memory httpx.MockTransport (no network)."""

import json

import httpx
import pytest

from apps.bonita.client import BonitaClient, BonitaError

TOKEN = "csrf-token-123"


class FakeBonita:
    """Records every request and answers from a (METHOD, path) -> response/callable table."""

    def __init__(self, routes=None, login_status=204, set_cookie=True):
        self.routes = routes or {}
        self.login_status = login_status
        self.set_cookie = set_cookie
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path.endswith("/loginservice"):
            headers = (
                {"set-cookie": f"X-Bonita-API-Token={TOKEN}; Path=/"} if self.set_cookie else {}
            )
            return httpx.Response(self.login_status, headers=headers, text="login body")
        handler = self.routes.get((request.method, request.url.path))
        if handler is None:
            return httpx.Response(404, text="no route")
        return handler(request) if callable(handler) else handler

    @property
    def logins(self):
        return [r for r in self.requests if r.url.path.endswith("/loginservice")]

    @property
    def api_calls(self):
        return [r for r in self.requests if not r.url.path.endswith("/loginservice")]


def _json(data, status=200):
    return httpx.Response(status, json=data)


# ---- login / csrf ----


def test_login_posts_form_credentials(bonita_transport):
    server = FakeBonita()
    client = bonita_transport(server, username="ana", password="pw")
    client._login()
    request = server.logins[0]
    assert request.method == "POST"
    assert str(request.url) == "http://bonita.test/bonita/loginservice"
    assert request.headers["content-type"] == "application/x-www-form-urlencoded"
    body = request.content.decode()
    assert "username=ana" in body and "password=pw" in body and "redirect=false" in body


@pytest.mark.parametrize("status", [400, 401, 500])
def test_login_error_raises_bonita_error(bonita_transport, status):
    client = bonita_transport(FakeBonita(login_status=status))
    with pytest.raises(BonitaError, match=str(status)):
        client._login()


def test_csrf_token_is_read_from_cookie_after_login(bonita_transport):
    server = FakeBonita()
    client = bonita_transport(server)
    assert client._get_csrf_token() == TOKEN
    assert len(server.logins) == 1


def test_csrf_token_is_cached_while_cookie_exists(bonita_transport):
    server = FakeBonita()
    client = bonita_transport(server)
    client._get_csrf_token()
    client._get_csrf_token()
    assert len(server.logins) == 1


def test_relogin_when_cookie_is_missing(bonita_transport):
    server = FakeBonita()
    client = bonita_transport(server)
    client._get_csrf_token()
    client._client.cookies.clear()
    assert client._get_csrf_token() == TOKEN
    assert len(server.logins) == 2


def test_missing_cookie_after_login_yields_empty_token(bonita_transport):
    client = bonita_transport(FakeBonita(set_cookie=False))
    assert client._get_csrf_token() == ""


def test_headers_carry_token_and_json_content_type(bonita_transport):
    client = bonita_transport(FakeBonita())
    assert client._headers() == {
        "X-Bonita-API-Token": TOKEN,
        "Content-Type": "application/json",
    }


# ---- start_process ----


@pytest.mark.parametrize("status", [200, 201])
@pytest.mark.parametrize("key,value,expected", [("caseId", 55, "55"), ("id", "77", "77")])
def test_start_process_returns_case_id(bonita_transport, status, key, value, expected):
    server = FakeBonita(
        {("POST", "/bonita/API/bpm/process/9/instantiation"): _json({key: value}, status)}
    )
    client = bonita_transport(server)
    assert client.start_process("9", {"a": 1}) == expected
    call = server.api_calls[0]
    assert json.loads(call.content) == {"a": 1}
    assert call.headers["X-Bonita-API-Token"] == TOKEN


def test_start_process_prefers_case_id_over_id(bonita_transport):
    server = FakeBonita(
        {("POST", "/bonita/API/bpm/process/9/instantiation"): _json({"caseId": 1, "id": 2})}
    )
    assert bonita_transport(server).start_process("9", {}) == "1"


def test_start_process_without_case_id_raises(bonita_transport):
    server = FakeBonita({("POST", "/bonita/API/bpm/process/9/instantiation"): _json({"other": 1})})
    with pytest.raises(BonitaError, match="no caseId"):
        bonita_transport(server).start_process("9", {})


def test_start_process_error_status_raises(bonita_transport):
    server = FakeBonita(
        {("POST", "/bonita/API/bpm/process/9/instantiation"): httpx.Response(500, text="boom")}
    )
    with pytest.raises(BonitaError, match="500"):
        bonita_transport(server).start_process("9", {})


# ---- reads ----


def test_get_case_status_returns_json(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/case/5"): _json({"state": "started"})})
    assert bonita_transport(server).get_case_status("5") == {"state": "started"}


def test_get_case_status_http_error_raises(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/case/5"): httpx.Response(404)})
    with pytest.raises(httpx.HTTPStatusError):
        bonita_transport(server).get_case_status("5")


def test_get_process_id_by_name_returns_first_id(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/process"): _json([{"id": 123}, {"id": 456}])})
    assert bonita_transport(server).get_process_id_by_name("Proceso") == "123"
    params = server.api_calls[0].url.params
    assert params["s"] == "Proceso"
    assert params["f"] == "activationState=ENABLED"


def test_get_process_id_by_name_not_found_raises(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/process"): _json([])})
    with pytest.raises(BonitaError, match="No se encontr"):
        bonita_transport(server).get_process_id_by_name("Proceso")


def test_get_process_id_by_name_error_status_raises(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/process"): httpx.Response(500)})
    with pytest.raises(BonitaError, match="500"):
        bonita_transport(server).get_process_id_by_name("Proceso")


def test_get_pending_tasks_without_user_filters_only_by_state(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/humanTask"): _json([{"id": "1"}])})
    assert bonita_transport(server).get_pending_tasks() == [{"id": "1"}]
    assert server.api_calls[0].url.params.get_list("f") == ["state=ready"]


def test_get_pending_tasks_with_user_adds_assignee_filter(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/humanTask"): _json([])})
    bonita_transport(server).get_pending_tasks(user_id="7")
    assert server.api_calls[0].url.params.get_list("f") == ["state=ready", "assigned_id=7"]


def test_get_pending_tasks_error_raises(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/bpm/humanTask"): httpx.Response(500, text="x")})
    with pytest.raises(BonitaError, match="500"):
        bonita_transport(server).get_pending_tasks()


def test_get_current_user_id(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/system/session/unusedid"): _json({"user_id": 42})})
    assert bonita_transport(server).get_current_user_id() == "42"


def test_get_current_user_id_error_raises(bonita_transport):
    server = FakeBonita({("GET", "/bonita/API/system/session/unusedid"): httpx.Response(401)})
    with pytest.raises(BonitaError, match="401"):
        bonita_transport(server).get_current_user_id()


def test_get_user_memberships_returns_json_on_200(bonita_transport):
    data = [{"role_id": {"name": "auditor"}}]
    server = FakeBonita({("GET", "/bonita/API/identity/membership"): _json(data)})
    assert bonita_transport(server).get_user_memberships("42") == data
    params = server.api_calls[0].url.params
    assert params["f"] == "user_id=42"
    assert params["d"] == "role_id"


@pytest.mark.parametrize("status", [401, 404, 500])
def test_get_user_memberships_returns_empty_list_on_error(bonita_transport, status):
    server = FakeBonita({("GET", "/bonita/API/identity/membership"): httpx.Response(status)})
    assert bonita_transport(server).get_user_memberships("42") == []


# ---- writes ----


@pytest.mark.parametrize("status", [200, 204])
def test_execute_task_success(bonita_transport, status):
    server = FakeBonita({("POST", "/bonita/API/bpm/userTask/3/execution"): httpx.Response(status)})
    bonita_transport(server).execute_task("3", {"k": "v"})
    assert json.loads(server.api_calls[0].content) == {"k": "v"}


def test_execute_task_without_contract_sends_empty_object(bonita_transport):
    server = FakeBonita({("POST", "/bonita/API/bpm/userTask/3/execution"): httpx.Response(204)})
    bonita_transport(server).execute_task("3")
    assert json.loads(server.api_calls[0].content) == {}


def test_execute_task_error_raises(bonita_transport):
    server = FakeBonita(
        {("POST", "/bonita/API/bpm/userTask/3/execution"): httpx.Response(500, text="no")}
    )
    with pytest.raises(BonitaError, match="3"):
        bonita_transport(server).execute_task("3")


def test_assign_task_puts_assignee(bonita_transport):
    server = FakeBonita({("PUT", "/bonita/API/bpm/humanTask/3"): httpx.Response(200)})
    bonita_transport(server).assign_task("3", "42")
    call = server.api_calls[0]
    assert call.method == "PUT"
    assert json.loads(call.content) == {"assigned_id": "42"}


def test_assign_task_error_raises(bonita_transport):
    server = FakeBonita({("PUT", "/bonita/API/bpm/humanTask/3"): httpx.Response(403)})
    with pytest.raises(BonitaError, match="403"):
        bonita_transport(server).assign_task("3", "42")


# ---- retries ----


def _task_route(responses):
    """Answer the humanTask query with each item of `responses` in turn."""
    queue = list(responses)

    def handler(request):
        return queue.pop(0)

    return {("GET", "/bonita/API/bpm/humanTask"): handler}


def test_get_task_with_retries_finds_task_after_empty_attempts(bonita_transport, no_sleep):
    server = FakeBonita(_task_route([_json([]), _json([]), _json([{"id": 88}])]))
    task_id = bonita_transport(server).get_task_for_case_with_retries("5", "Registrar", retries=4)
    assert task_id == "88"
    assert len(server.api_calls) == 3
    assert no_sleep == [1.0, 1.0]


def test_get_task_with_retries_builds_query(bonita_transport):
    server = FakeBonita(_task_route([_json([{"id": 1}])]))
    bonita_transport(server).get_task_for_case_with_retries("5", "Registrar")
    assert server.api_calls[0].url.params.get_list("f") == [
        "caseId=5",
        "name=Registrar",
        "state=ready",
    ]


def test_get_task_with_retries_raises_when_exhausted(bonita_transport, no_sleep):
    server = FakeBonita(_task_route([_json([])] * 3))
    with pytest.raises(BonitaError, match="Registrar"):
        bonita_transport(server).get_task_for_case_with_retries(
            "5", "Registrar", retries=3, delay=0.5
        )
    assert len(server.api_calls) == 3
    assert no_sleep == [0.5, 0.5, 0.5]


def test_get_task_with_retries_treats_error_status_as_miss(bonita_transport):
    server = FakeBonita(_task_route([httpx.Response(500), _json([{"id": 2}])]))
    assert bonita_transport(server).get_task_for_case_with_retries("5", "T", retries=2) == "2"


# ---- lifecycle ----


def test_context_manager_closes_http_client(bonita_transport):
    client = bonita_transport(FakeBonita())
    with client as entered:
        assert entered is client
        assert client._client.is_closed is False
    assert client._client.is_closed is True


def test_defaults_come_from_settings(settings):
    settings.BONITA_URL = "http://configured.test/bonita"
    settings.BONITA_USERNAME = "cfg-user"
    settings.BONITA_PASSWORD = "cfg-pass"
    with BonitaClient() as client:
        assert client.base_url == "http://configured.test/bonita"
        assert (client.username, client.password) == ("cfg-user", "cfg-pass")


def test_explicit_credentials_override_settings():
    with BonitaClient(username="me", password="pw") as client:
        assert (client.username, client.password) == ("me", "pw")
