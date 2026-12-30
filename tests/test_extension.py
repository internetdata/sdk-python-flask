"""The extension, through a real Flask request cycle, plus the shared corpus.

A test client connects from ``127.0.0.1``, which is a bogon and is answered locally
without a request. Anything that needs a served answer therefore has to arrive wearing
a public address, through a selector.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import pathlib
import re
import socket
import threading
from typing import Any
from wsgiref.simple_server import WSGIRequestHandler, make_server

import httpx
import pytest
from asgiref.sync import AsyncSingleThreadContext
from flask import Blueprint, Flask, Response, jsonify, request
from internetdata import InternetData as Client
from internetdata.middleware import Lookup
from werkzeug.exceptions import Forbidden
from werkzeug.middleware.proxy_fix import ProxyFix

from internetdata_flask import (
    InternetData,
    block_if,
    default_ip_selector,
    header_ip_selector,
    lookup,
    xff_ip_selector,
)

CORPUS = json.loads(
    (pathlib.Path(__file__).parent.parent / "testdata/testdata.json").read_text()
)
MIDDLEWARE = CORPUS["middleware"]
# Served answers from the lookup corpus: the free plan's, and a paid plan's.
ANSWERS: dict[str, dict[str, Any]] = {case["name"]: case["body"] for case in CORPUS["lookup"]}
FREE = ANSWERS["free-answer"]
PAID = ANSWERS["paid-full-shape"]
ELSEWHERE = {**FREE, "location": {**FREE["location"], "country": "FR"}}
PUBLIC_IP = PAID["ip"]
EMBARGO = {"location": {"country": ["DE", "AT"]}}


def serving(
    body: dict[str, Any], *, status: int = 200, headers: dict[str, str] | None = None
) -> Client:
    """A client whose every answer is ``body`` for the address asked about, recording
    those addresses."""

    def handle(request: httpx.Request) -> httpx.Response:
        ip = request.url.path.lstrip("/")
        asked.append(ip)
        return httpx.Response(status, json={**body, "ip": ip}, headers=headers)

    asked: list[str] = []
    client = Client(cache=False, retries=0, transport=httpx.MockTransport(handle))
    client.asked = asked  # type: ignore[attr-defined]
    return client


def describe() -> Any:
    found = lookup()
    result = found.result if found else None
    return jsonify(
        {
            "ip": found.ip if found else None,
            "country": result.location.country if result else None,
            "is_vpn": result.is_vpn if result else None,
            "is_bogon": result.is_bogon if result else None,
            "error": type(found.error).__name__ if found and found.error else None,
            "attached": found is not None,
        }
    )


def app_with(*, guard: dict[str, Any] | None = None, **options: Any) -> Flask:
    """An app with the extension, whose ``/guarded`` view carries ``block_if(**guard)``."""
    app = Flask(__name__)
    InternetData(app, **options)
    app.route("/", endpoint="index")(describe)
    app.route("/guarded", endpoint="guarded")(
        block_if(**(guard or {"condition": EMBARGO}))(describe)
    )
    return app


def get(
    app: Flask, headers: dict[str, str] | None = None, url: str = "/"
) -> tuple[int, dict[str, Any]]:
    response = app.test_client().get(url, headers=headers or {})
    return response.status_code, response.get_json()


def fixed_ip(_request: Any) -> str:
    return PUBLIC_IP


def test_enriches_the_request_and_leaves_the_decision_to_the_app() -> None:
    client = serving(FREE)
    status, body = get(app_with(client=client, ip_selector=fixed_ip))
    assert status == 200
    assert body["attached"] is True and body["country"] == "AT" and body["ip"] == PUBLIC_IP
    assert body["is_vpn"] is None, "The free plan leaves is_vpn out, and absent is not false"
    assert client.asked == [PUBLIC_IP]


def test_blocks_on_a_country_and_the_view_never_runs() -> None:
    status, body = get(
        app_with(client=serving(FREE), ip_selector=fixed_ip, block_condition=EMBARGO)
    )
    assert status == 403
    assert body == {"error": "access denied"}

    status, _ = get(
        app_with(client=serving(ELSEWHERE), ip_selector=fixed_ip, block_condition=EMBARGO)
    )
    assert status == 200


def test_blocks_on_a_network_type_and_on_anonymity() -> None:
    status, _ = get(
        app_with(
            client=serving(PAID),
            ip_selector=fixed_ip,
            block_condition={"asn": {"type": "hosting"}},
        )
    )
    assert status == 403, "the network's type is a paid answer's"

    warnings: list[str] = []
    status, _ = get(
        app_with(
            client=serving(FREE),
            ip_selector=fixed_ip,
            block_condition={"asn": {"type": "hosting"}},
            on_warn=warnings.append,
        )
    )
    assert status == 200, "a free answer carries no type, so the term never matches"
    assert len(warnings) == 1 and warnings[0].startswith("block_condition names asn.type,")

    status, _ = get(
        app_with(
            client=serving(PAID),
            ip_selector=fixed_ip,
            block_condition=[{"is_tor": True}, {"is_vpn": True}],
        )
    )
    assert status == 403


@pytest.mark.parametrize(
    ("name", "condition"),
    [
        ("company", {"company": {"type": "hosting"}}),
        ("abuse", {"abuse": {"email": "abuse@m247.ro"}}),
    ],
)
def test_a_condition_inside_company_or_abuse_reads_what_the_answer_carried(
    name: str, condition: dict[str, Any]
) -> None:
    assert name not in FREE, "a free answer carries neither"
    warnings: list[str] = []
    status, _ = get(
        app_with(
            client=serving(FREE),
            ip_selector=fixed_ip,
            block_condition=condition,
            on_warn=warnings.append,
        )
    )
    assert status == 200, "the free answer reads empty, so the term never matches"
    assert len(warnings) == 1 and warnings[0].startswith(f"block_condition names {name},")

    status, _ = get(
        app_with(client=serving(PAID), ip_selector=fixed_ip, block_condition=condition)
    )
    assert status == 403, "a paid answer carries the object, so the term matches it"


def test_a_condition_reaches_the_evidence_fields() -> None:
    status, _ = get(
        app_with(
            client=serving(PAID),
            ip_selector=fixed_ip,
            block_condition={"vpn": {"provider": "nordvpn"}},
        )
    )
    assert status == 200, "a different provider must not match"

    status, _ = get(
        app_with(
            client=serving(PAID),
            ip_selector=fixed_ip,
            block_condition={"vpn": {"provider": "MULLVAD"}},
        )
    )
    assert status == 403, "a provider must compare without case"


def test_on_blocked_replaces_the_refusal() -> None:
    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        block_condition=EMBARGO,
        on_blocked=lambda found: (jsonify({"why": found.result.location.country}), 451),
    )
    response = app.test_client().get("/")
    assert response.status_code == 451
    assert response.get_json() == {"why": "AT"}


def test_skip_leaves_the_request_untouched() -> None:
    client = serving(FREE)
    put_to_skip: list[str] = []

    def skip(request: Any) -> bool:
        put_to_skip.append(request.path)
        return bool(request.path == "/")

    status, body = get(
        app_with(client=client, ip_selector=fixed_ip, block_condition=EMBARGO, skip=skip)
    )
    assert status == 200 and body["attached"] is False
    assert client.asked == []
    assert put_to_skip == ["/"]


def test_a_failing_lookup_lets_the_visitor_through() -> None:
    failing = serving({"error": "boom"}, status=500)
    status, body = get(app_with(client=failing, ip_selector=fixed_ip, block_condition=EMBARGO))
    assert status == 200
    assert body["error"] == "InternetDataError"


# The test that matters. Every other assertion here would pass whether or not the
# selector is right, because a direct connection has nothing to confuse.
def test_a_forged_x_forwarded_for_is_ignored_by_default() -> None:
    client = serving(FREE)
    _, body = get(app_with(client=client), {"X-Forwarded-For": PUBLIC_IP})
    assert body["ip"] == "127.0.0.1", "remote_addr is the socket peer; the header is a forgery"
    assert client.asked == [], "and a bogon is answered locally, so nothing was asked"

    explicit = serving(FREE)
    _, body = get(
        app_with(client=explicit, ip_selector=xff_ip_selector()), {"X-Forwarded-For": PUBLIC_IP}
    )
    assert body["ip"] == PUBLIC_IP
    assert explicit.asked == [PUBLIC_IP]


class _Quiet(WSGIRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass


# RFC 9110 section 5.3: two `X-Forwarded-For` lines are one list. Werkzeug's test client keeps
# only the last of two same-named headers, so it cannot send two lines; a WSGI server is what
# joins them, and this serves the request to a real one over a socket. The address is PUBLIC,
# since a bogon is answered locally and the lookup would never reach the stub.
def test_a_repeated_x_forwarded_for_is_one_list_counted_from_the_right() -> None:
    client = serving(FREE)
    app = app_with(client=client, ip_selector=xff_ip_selector(1))
    server = make_server("127.0.0.1", 0, app, handler_class=_Quiet)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    try:
        with socket.create_connection(server.server_address[:2], timeout=10) as sock:
            sock.sendall(
                b"GET / HTTP/1.1\r\nHost: localhost\r\n"
                b"X-Forwarded-For: 6.6.6.6\r\nX-Forwarded-For: 8.8.4.4\r\n"
                b"Connection: close\r\n\r\n"
            )
            served = b""
            while chunk := sock.recv(65536):
                served += chunk
    finally:
        thread.join(10)
        server.server_close()
    assert served.startswith((b"HTTP/1.0 200", b"HTTP/1.1 200")), served[:80]
    assert client.asked == ["8.8.4.4"], "the rightmost hop is the second line's"


def test_a_header_selector_reads_the_edge_that_writes_it() -> None:
    client = serving(FREE)
    _, body = get(
        app_with(client=client, ip_selector=header_ip_selector("CF-Connecting-IP")),
        {"CF-Connecting-IP": "45.83.91.9"},
    )
    assert body["ip"] == "45.83.91.9"
    assert client.asked == ["45.83.91.9"]


def test_depth_counts_trusted_hops_from_the_right() -> None:
    client = serving(FREE)
    get(
        app_with(client=client, ip_selector=xff_ip_selector(1)),
        {"X-Forwarded-For": f"{PUBLIC_IP}, 70.41.3.18, 150.172.238.178"},
    )
    assert client.asked == ["150.172.238.178"]


def test_a_private_client_address_is_answered_locally_and_never_blocks() -> None:
    client = serving(FREE)
    status, body = get(
        app_with(
            client=client,
            block_condition={"asn": {"type": "hosting"}},
            ip_selector=default_ip_selector,
        )
    )
    assert status == 200, "local development must not lock you out of your own app"
    assert body["is_bogon"] is True
    assert client.asked == []


# The corpus's `bogonWarning`, through a request cycle with a header selector: a visitor can
# write that header, so the warning is said once whatever the address, and names it without its
# zone, which is any text at all.
def test_a_non_public_client_address_is_warned_of_once_and_without_its_zone(
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = MIDDLEWARE["bogonWarning"]
    selector = header_ip_selector("X-Client-IP")
    stub = serving(FREE)
    warnings: list[str] = []
    app = app_with(
        client=stub,
        ip_selector=selector,
        block_condition={"is_hosting": True},
        on_warn=warnings.append,
    )

    for ip in case["ips"]:
        _, body = get(app, {"X-Client-IP": ip})
        assert body["is_bogon"] is True, ip
    assert len(warnings) == case["warnings"], warnings
    assert stub.asked == []

    get(app, {"X-Client-IP": PUBLIC_IP})
    assert len(warnings) == case["warnings"] + 1 and "is_hosting" in warnings[-1], warnings

    zoned = app_with(client=serving(FREE), ip_selector=selector)
    with caplog.at_level(logging.WARNING, logger="internetdata"):
        get(zoned, {"X-Client-IP": case["zoned"]["ip"]})
    [line] = [r.getMessage() for r in caplog.records if r.name == "internetdata"]
    assert f"as {case['zoned']['names']}, which is not a public address" in line
    assert "forged" not in line and "\x1b" not in line


# Nothing in a sync request can await an ``async def`` ``on_warn``, so its lines go to the log.
def test_an_async_on_warn_loses_no_line(caplog: pytest.LogCaptureFixture) -> None:
    async def sink(_message: str) -> None:
        raise AssertionError("nothing awaits it")

    app = app_with(client=serving(FREE), on_warn=sink)
    with caplog.at_level(logging.WARNING, logger="internetdata"):
        status, body = get(app)

    assert status == 200 and body["attached"] is True
    lines = [r.getMessage() for r in caplog.records if r.name == "internetdata"]
    assert "not a public address" in lines[0]
    assert "on_warn must be a plain function" in lines[1]


def test_a_condition_that_constrains_nothing_is_refused_at_construction() -> None:
    with pytest.raises(ValueError, match="constrains nothing"):
        InternetData(block_condition={"is_vpn": False})


@pytest.mark.parametrize(
    ("options", "error", "match"),
    [
        ({"retries": -1}, ValueError, "retries"),
        ({"retries": float("nan")}, ValueError, "retries"),
        ({"retries": "2"}, ValueError, "retries"),
        ({"block_condition": []}, ValueError, "blocks nothing"),
        ({"block_condition": "is_vpn"}, TypeError, "mapping of members"),
    ],
)
def test_a_retry_count_or_condition_that_blocks_nothing_is_refused_at_construction(
    options: dict[str, Any], error: type[Exception], match: str
) -> None:
    """Each built, and then failed open on every request or never blocked anyone."""
    with pytest.raises(error, match=match):
        InternetData(**options)


@pytest.mark.parametrize("case", MIDDLEWARE["conditions"], ids=lambda c: c["name"])
def test_corpus_conditions(case: dict[str, Any]) -> None:
    ip = case.get("bogon") or case["body"]["ip"]
    client = serving(case.get("body") or {})
    warnings: list[str] = []
    status, body = get(
        app_with(
            client=client,
            ip_selector=lambda _request, ip=ip: ip,
            block_condition=case["condition"],
            on_warn=warnings.append,
        )
    )
    assert status == (403 if case["expect"]["blocked"] else 200), case["why"]
    if not case["expect"]["blocked"]:
        # A request the middleware never saw is a 200 with no warning too, so a case that
        # expects neither would pass with the middleware removed: assert what it attached.
        assert body["attached"] is True and body["ip"] == ip, case["why"]
        assert client.asked == ([] if case.get("bogon") else [ip]), case["why"]
    reported = [w for w in warnings if "does not include" in w]
    assert len(reported) == (1 if case["expect"]["missing"] else 0), case["why"]
    for member in case["expect"]["missing"]:
        assert member in reported[0], case["why"]


def test_block_if_refuses_only_the_view_it_decorates() -> None:
    client = serving(FREE)
    app = app_with(client=client, ip_selector=fixed_ip)
    status, body = get(app, url="/guarded")
    assert status == 403
    assert body == {"error": "access denied"}
    status, body = get(app)
    assert status == 200, "the extension itself has no condition, so other views are open"
    assert body["country"] == "AT"
    assert client.asked == [PUBLIC_IP, PUBLIC_IP], (
        "one lookup per request, none by the decorator"
    )

    status, body = get(
        app_with(client=serving(ELSEWHERE), ip_selector=fixed_ip), url="/guarded"
    )
    assert status == 200
    assert body["attached"] is True


def test_block_if_on_blocked_replaces_the_refusal() -> None:
    def refuse(found: Any) -> Any:
        return jsonify({"why": found.result.location.country}), 451

    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        guard={"condition": EMBARGO, "on_blocked": refuse},
    )
    status, body = get(app, url="/guarded")
    assert status == 451
    assert body == {"why": "AT"}


def test_block_if_lets_a_skipped_request_through() -> None:
    client = serving(FREE)
    put_to_skip: list[str] = []

    def skip(request: Any) -> bool:
        put_to_skip.append(request.path)
        return True

    app = app_with(client=client, ip_selector=fixed_ip, skip=skip)
    status, body = get(app, url="/guarded")
    assert status == 200
    assert body["attached"] is False
    assert client.asked == []
    assert put_to_skip == ["/guarded"]


def test_block_if_fails_open_unless_told_to_fail_closed() -> None:
    failing = serving({"error": "boom"}, status=500)
    status, body = get(app_with(client=failing, ip_selector=fixed_ip), url="/guarded")
    assert status == 200
    assert body["error"] == "InternetDataError"

    closed = app_with(
        client=failing,
        ip_selector=fixed_ip,
        guard={"condition": EMBARGO, "fail_closed": True},
    )
    status, body = get(closed, url="/guarded")
    assert status == 403
    assert body == {"error": "access denied"}


def test_block_if_without_the_extension_is_an_error() -> None:
    app = Flask(__name__)
    app.testing = True
    app.route("/guarded")(block_if(EMBARGO)(describe))
    with pytest.raises(RuntimeError, match="register the InternetData extension"):
        app.test_client().get("/guarded")


@pytest.mark.parametrize("registered_by", ["a before_request", "a blueprint"])
def test_block_if_that_runs_ahead_of_the_extension_is_an_error(registered_by: str) -> None:
    """Its view guard found no answer and let the request by, since the app had the
    extension: a visitor the condition names was served."""
    app = Flask(__name__)
    app.testing = True
    guard = block_if(EMBARGO)(lambda: None)
    if registered_by == "a blueprint":
        gate = Blueprint("gate", __name__)
        gate.before_app_request(guard)
        app.register_blueprint(gate)
    else:
        app.before_request(guard)
    InternetData(app, client=serving(FREE), ip_selector=fixed_ip)
    app.route("/")(describe)

    with pytest.raises(RuntimeError, match="before any before_request"):
        app.test_client().get("/")


def test_block_if_on_a_context_the_extension_never_ran_in_is_an_error() -> None:
    app = app_with(client=serving(FREE), ip_selector=fixed_ip)
    with app.test_request_context("/"), pytest.raises(RuntimeError, match="found no answer"):
        block_if(EMBARGO)(describe)()


def test_lookup_outside_a_request_is_none() -> None:
    with app_with(client=serving(FREE)).app_context():
        assert lookup() is None


def test_lookup_answers_in_a_teardown_appcontext_handler() -> None:
    app = app_with(client=serving(FREE), ip_selector=fixed_ip)
    seen: list[str | None] = []

    @app.teardown_appcontext
    def note(_error: BaseException | None) -> None:
        found = lookup()
        seen.append(found.ip if found else None)

    get(app)
    assert seen == [PUBLIC_IP]


def test_block_if_in_an_app_the_environ_is_handed_to_is_an_error() -> None:
    inner = Flask("inner")
    inner.testing = True
    inner.route("/forward")(block_if(EMBARGO)(describe))
    put_to_skip: list[str] = []

    def skip(incoming: Any) -> bool:
        put_to_skip.append(incoming.path)
        return bool(incoming.path == "/forward")

    outer = app_with(client=serving(FREE), ip_selector=fixed_ip, skip=skip)
    outer.testing = True
    outer.add_url_rule("/forward", "forward", lambda: inner)

    with pytest.raises(RuntimeError, match="found no answer"):
        outer.test_client().get("/forward")
    assert put_to_skip == ["/forward"]


def test_a_skipped_request_reads_no_answer_an_earlier_one_left() -> None:
    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        skip=lambda request: request.path == "/guarded",
    )
    # A pushed app context, and so its `g`, outlives each request made under it.
    with app.app_context():
        assert get(app)[1]["attached"] is True
        status, body = get(app, url="/guarded")
    assert status == 200 and body["attached"] is False


def test_a_request_the_app_makes_to_itself_leaves_the_visitor_judged() -> None:
    """Both requests share the app context, and so its ``g``: the inner one's answer took
    the visitor's place there, and the view guard judged that one."""

    def handle(request: httpx.Request) -> httpx.Response:
        ip = request.url.path.lstrip("/")
        return httpx.Response(200, json={**(FREE if ip == PUBLIC_IP else ELSEWHERE), "ip": ip})

    app = Flask(__name__)
    InternetData(
        app,
        client=Client(cache=False, retries=0, transport=httpx.MockTransport(handle)),
        ip_selector=lambda incoming: incoming.headers.get("X-Visitor", PUBLIC_IP),
    )
    app.add_url_rule("/inner", "inner", lambda: "ok")

    @app.before_request
    def ask_itself() -> None:
        found = lookup()
        if found and found.ip == PUBLIC_IP:
            app.test_client().get("/inner", headers={"X-Visitor": "9.9.9.9"})

    app.route("/guarded")(block_if(EMBARGO)(describe))

    assert app.test_client().get("/guarded").status_code == 403


def test_block_if_refuses_a_condition_that_constrains_nothing() -> None:
    with pytest.raises(ValueError, match="constrains nothing"):
        block_if({"is_vpn": False})(describe)


def test_block_if_warns_once_naming_the_view() -> None:
    warnings: list[str] = []
    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        guard={"condition": {"location": {"city": "Vienna"}}, "on_warn": warnings.append},
    )
    get(app, url="/guarded")
    get(app, url="/guarded")
    assert len(warnings) == 1
    assert warnings[0].startswith("block_if on describe names location.city")


# Flask runs an async view only with its async extra installed, so the wrapper is driven
# directly here, inside a request the extension has already looked up.
def test_block_if_guards_an_async_view() -> None:
    async def checkout() -> str:
        return "served"

    guarded = block_if(EMBARGO)(checkout)
    assert inspect.iscoroutinefunction(guarded)
    for body, expected in ((FREE, 403), (ELSEWHERE, 200)):
        app = app_with(client=serving(body), ip_selector=fixed_ip)
        with app.test_request_context("/"):
            app.preprocess_request()
            answer = asyncio.run(guarded())
            status = answer.status_code if expected == 403 else 200
            assert status == expected
            assert (answer == "served") is (expected == 200)


@pytest.mark.parametrize("case", MIDDLEWARE["conditions"], ids=lambda c: c["name"])
def test_corpus_conditions_through_block_if(case: dict[str, Any]) -> None:
    ip = case.get("bogon") or case["body"]["ip"]
    client = serving(case.get("body") or {})
    warnings: list[str] = []
    app = app_with(
        client=client,
        ip_selector=lambda _request, ip=ip: ip,
        guard={"condition": case["condition"], "on_warn": warnings.append},
    )
    status, body = get(app, url="/guarded")
    assert status == (403 if case["expect"]["blocked"] else 200), case["why"]
    if not case["expect"]["blocked"]:
        # A request the middleware never saw is a 200 with no warning too, so a case that
        # expects neither would pass with the middleware removed: assert what it attached.
        assert body["attached"] is True and body["ip"] == ip, case["why"]
        assert client.asked == ([] if case.get("bogon") else [ip]), case["why"]
    reported = [w for w in warnings if "does not include" in w]
    assert len(reported) == (1 if case["expect"]["missing"] else 0), case["why"]
    for member in case["expect"]["missing"]:
        assert member in reported[0], case["why"]


# Built exactly as the README builds it: the key from the environment and nothing else.
# Every other test hands the extension a client, so none of them could see a core that
# cannot start from a key alone. The test client's loopback peer is a bogon, answered
# with no request.
@pytest.mark.parametrize("key", ["a-key", None])
def test_the_extension_starts_the_way_the_readme_builds_it(
    monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    if key is None:
        monkeypatch.delenv("INTERNETDATA_API_KEY", raising=False)
    else:
        monkeypatch.setenv("INTERNETDATA_API_KEY", key)
    status, body = get(app_with(api_key=os.environ.get("INTERNETDATA_API_KEY")))

    assert status == 200
    assert body["attached"] is True
    assert body["is_bogon"] is True
    assert body["error"] is None


# The README's own first block, run as written and served a PUBLIC peer with a forged
# X-Forwarded-For: the key must reach the API when it is set and no Authorization go out when it is not, and the
# socket address must be the one looked up. The test above is answered with no request, so
# it passed with the key dropped. httpx's own transport answers for the API's host alone,
# so nothing leaves the machine.
@pytest.mark.parametrize("key", ["a-key", None])
def test_the_readme_extension_sends_its_key_for_a_public_peer(
    monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    sent: list[tuple[str, str | None]] = []

    def handle(_transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.internetdata.io":
            raise httpx.ConnectError("only the API's host answers here", request=request)
        sent.append((request.url.path, request.headers.get("Authorization")))
        return httpx.Response(200, json={**FREE, "ip": PUBLIC_IP})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    if key is None:
        monkeypatch.delenv("INTERNETDATA_API_KEY", raising=False)
    else:
        monkeypatch.setenv("INTERNETDATA_API_KEY", key)
    readme = (pathlib.Path(__file__).parent.parent / "README.md").read_text()
    [quickstart, *_] = re.findall(r"```python\n(.*?)```", readme, re.DOTALL)
    names: dict[str, Any] = {"__name__": __name__}
    exec(quickstart, names)  # noqa: S102 - our own README
    app = names["app"]
    app.route("/")(describe)
    response = app.test_client().get(
        "/", headers={"X-Forwarded-For": "1.1.1.1"}, environ_base={"REMOTE_ADDR": PUBLIC_IP}
    )
    status, body = response.status_code, response.get_json()

    assert status == 200
    assert body["ip"] == PUBLIC_IP, "the socket peer is looked up; the header is a forgery"
    assert body["error"] is None and body["country"] == "AT"
    assert len(sent) == 1 and sent[0][0].endswith(PUBLIC_IP)
    assert sent[0][1] == (f"Bearer {key}" if key else None)


# The bot flag is a paid answer's: the README's extension with a condition on it, served a PUBLIC
# peer, refuses a crawler's address and lets a person's through with no warning, and warns once
# that a free answer, which lacks the flag, can never match.
@pytest.mark.parametrize("paid", [True, False], ids=["a paid answer", "a free answer"])
def test_a_condition_on_the_bot_flag_refuses_a_bot_from_a_public_peer(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, paid: bool
) -> None:
    bot = ANSWERS["paid-bot"]
    served = (
        {bot["ip"]: bot, PUBLIC_IP: PAID}
        if paid
        else {ip: {**FREE, "ip": ip} for ip in (bot["ip"], PUBLIC_IP)}
    )
    sent: list[str] = []

    def handle(_transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.internetdata.io":
            raise httpx.ConnectError("only the API's host answers here", request=request)
        ip = request.url.path.lstrip("/")
        sent.append(ip)
        return httpx.Response(200, json=served[ip])

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    monkeypatch.setenv("INTERNETDATA_API_KEY", "a-key")
    app = app_with(
        api_key=os.environ.get("INTERNETDATA_API_KEY"), block_condition={"is_bot": True}
    )
    statuses = [
        app.test_client().get("/", environ_base={"REMOTE_ADDR": peer}).status_code
        for peer in (bot["ip"], PUBLIC_IP)
    ]

    assert statuses == ([403, 200] if paid else [200, 200])
    assert sent == [bot["ip"], PUBLIC_IP]
    warned = [r for r in caplog.records if "names is_bot" in r.getMessage()]
    assert bool(warned) is not paid, "only an answer without the flag is a plan gap"


GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def api_answering(
    monkeypatch: pytest.MonkeyPatch,
    verdicts: dict[str, str] | None,
    *,
    verdict: str = "not_bot",
    vouched: bool = True,
) -> list[str | None]:
    """The API's host, answering every lookup as a match for ``{"is_hosting": True}``, with
    the address's operator ``vouched`` for or not, and, for a sent agent, with the verdict
    ``verdicts`` holds for it, ``verdict`` for any other (None: no verdict, as a free
    answer has). Returns the ``user_agent`` each lookup sent."""
    sent: list[str | None] = []

    def handle(_transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.internetdata.io":
            raise httpx.ConnectError("only the API's host answers here", request=request)
        agent = request.url.params.get("user_agent")
        sent.append(agent)
        body: dict[str, Any] = {**PAID, "ip": request.url.path.lstrip("/"), "is_hosting": True}
        body["bot"] = {**PAID["bot"], "verified": vouched}
        if agent and verdicts is not None:
            served = verdicts.get(agent, verdict)
            body["user_agent"] = {"agent": "Googlebot", "kind": "bot", "verdict": served}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    return sent


def readme_app(**options: Any) -> Flask:
    """The README's build, with ``allow_bots`` and the README's hosting condition, and a
    ``/guarded`` view behind ``block_if`` on the same condition."""
    return app_with(
        api_key=os.environ["INTERNETDATA_API_KEY"],
        guard={"condition": {"is_hosting": True}},
        **options,
    )


def visit(app: Flask, user_agent: str | None, url: str = "/", peer: str = PUBLIC_IP) -> int:
    client = app.test_client()
    # The test client sends a User-Agent of its own unless told otherwise.
    client.environ_base.pop("HTTP_USER_AGENT", None)
    headers = {} if user_agent is None else {"User-Agent": user_agent}
    response = client.get(url, headers=headers, environ_base={"REMOTE_ADDR": peer})
    return response.status_code


@pytest.fixture
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INTERNETDATA_API_KEY", "a-key")


@pytest.mark.usefixtures("key")
def test_allow_bots_sends_the_requests_own_user_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = api_answering(monkeypatch, {GOOGLEBOT: "verified"})
    app = readme_app(allow_bots=True)

    visit(app, GOOGLEBOT)
    visit(app, "", peer="45.83.91.2")
    visit(app, None, peer="45.83.91.3")

    assert sent[0] == GOOGLEBOT
    assert sent[1:] == [None, None], "an empty or absent header sent an agent"


@pytest.mark.usefixtures("key")
def test_without_allow_bots_no_user_agent_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = api_answering(monkeypatch, {GOOGLEBOT: "verified"})

    status = visit(readme_app(block_condition={"is_hosting": True}), GOOGLEBOT)

    assert sent == [None]
    assert status == 403


@pytest.mark.usefixtures("key")
@pytest.mark.parametrize(
    ("verdict", "status"), [("verified", 200), ("spoofed", 403), ("not_bot", 403)]
)
@pytest.mark.parametrize("url", ["/", "/guarded"])
def test_a_verified_crawler_passes_a_condition_it_meets_and_no_other_does(
    monkeypatch: pytest.MonkeyPatch, url: str, verdict: str, status: int
) -> None:
    sent = api_answering(monkeypatch, {GOOGLEBOT: verdict})
    options: dict[str, Any] = {"allow_bots": True}
    if url == "/":
        options["block_condition"] = {"is_hosting": True}

    assert visit(readme_app(**options), GOOGLEBOT, url=url) == status
    assert sent == [GOOGLEBOT]


@pytest.mark.usefixtures("key")
def test_a_condition_naming_the_verdict_refuses_a_forged_crawler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_answering(monkeypatch, {GOOGLEBOT: "spoofed"})
    app = readme_app(allow_bots=True, block_condition={"user_agent": {"verdict": "spoofed"}})

    assert visit(app, GOOGLEBOT) == 403


def crawler(n: int) -> str:
    return f"Mozilla/5.0 (compatible; Examplebot/{n}.0)"


@pytest.mark.usefixtures("key")
@pytest.mark.parametrize(("vouched", "fifth"), [(False, 403), (True, 200)])
def test_one_address_is_looked_up_with_at_most_four_crawler_agents(
    monkeypatch: pytest.MonkeyPatch, vouched: bool, fifth: int
) -> None:
    sent = api_answering(monkeypatch, {}, verdict="verified", vouched=vouched)
    app = readme_app(
        client=Client(api_key="a-key", cache=False, retries=0),
        allow_bots=True,
        block_condition={"is_hosting": True},
    )

    statuses = [visit(app, crawler(n)) for n in range(1, 6)]
    statuses.append(visit(app, crawler(1)))
    statuses.append(visit(app, crawler(5), peer="45.83.91.2"))

    assert statuses == [200, 200, 200, 200, fifth, 200, 200]
    assert sent == [
        crawler(1),
        crawler(2),
        crawler(3),
        crawler(4),
        None,
        crawler(1),
        crawler(5),
    ]


@pytest.mark.usefixtures("key")
def test_a_browsers_user_agent_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = api_answering(monkeypatch, {}, verdict="verified")
    browser = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/151.0.0.0"

    status = visit(readme_app(allow_bots=True, block_condition={"is_hosting": True}), browser)

    assert sent == [None]
    assert status == 403


@pytest.mark.usefixtures("key")
def test_an_answer_without_a_verdict_warns_once(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = api_answering(monkeypatch, None)
    warnings: list[str] = []
    app = readme_app(allow_bots=True, on_warn=warnings.append)

    visit(app, GOOGLEBOT)
    visit(app, GOOGLEBOT, peer="45.83.91.2")

    assert sent == [GOOGLEBOT, GOOGLEBOT]
    assert len([w for w in warnings if "user_agent verdict" in w]) == 1, warnings


# A capped answer is a failed lookup to the extension: the request goes on with nothing
# attached unless it fails closed, and one error naming quota_exceeded is logged.
CAPPED = MIDDLEWARE["capped"]


def test_a_capped_lookup_lets_the_request_through_with_nothing_attached() -> None:
    assert CAPPED["expect"]["attached"] is False and CAPPED["expect"]["failOpen"] == "next"
    client = serving(CAPPED["body"])

    status, body = get(
        app_with(client=client, ip_selector=fixed_ip, block_condition={"is_vpn": True})
    )

    assert status == 200
    assert body["error"] == "CappedAnswerError"
    assert body["country"] is None, "the capped answer is the error's, never attached"
    assert client.asked == [PUBLIC_IP]


def test_a_capped_lookup_is_refused_when_the_extension_fails_closed() -> None:
    assert CAPPED["expect"]["failClosed"] == "refuse"
    status, _ = get(
        app_with(
            client=serving(CAPPED["body"]),
            ip_selector=fixed_ip,
            block_condition={"is_vpn": True},
            fail_closed=True,
        )
    )
    assert status == 403


def test_a_capped_lookup_logs_one_error_naming_quota_exceeded_however_many_requests(
    caplog: pytest.LogCaptureFixture,
) -> None:
    log = CAPPED["expect"]["log"]
    visitor = app_with(client=serving(CAPPED["body"]), ip_selector=fixed_ip).test_client()

    with caplog.at_level(logging.DEBUG, logger="internetdata"):
        for _ in range(6):
            assert visitor.get("/").status_code == 200

    logged = [r for r in caplog.records if r.levelno >= getattr(logging, log["level"].upper())]
    assert len(logged) == 1 and log["names"] in logged[0].getMessage()


def test_block_if_passes_a_capped_lookup_unless_it_fails_closed() -> None:
    open_ = app_with(client=serving(CAPPED["body"]), ip_selector=fixed_ip)
    closed = app_with(
        client=serving(CAPPED["body"]),
        ip_selector=fixed_ip,
        guard={"condition": EMBARGO, "fail_closed": True},
    )

    assert open_.test_client().get("/guarded").status_code == 200
    assert closed.test_client().get("/guarded").status_code == 403


# A key past its quota is refused with a 429 quota_exceeded and no answer (corpus
# `middleware.quotaSpent`): the same failed lookup as the capped answer above, which the same
# line reports.
SPENT = MIDDLEWARE["quotaSpent"]


def spent() -> Client:
    return serving(SPENT["body"], status=SPENT["status"], headers=SPENT["headers"])


def test_a_spent_quota_lets_the_request_through_with_nothing_attached() -> None:
    assert SPENT["expect"]["failOpen"] == {"passes": True, "attached": False}
    client = spent()

    status, body = get(
        app_with(client=client, ip_selector=fixed_ip, block_condition=SPENT["condition"])
    )

    assert status == 200
    assert body["error"] == "InternetDataError"
    assert body["country"] is None, "no answer is attached"
    assert client.asked == [PUBLIC_IP]


def test_a_spent_quota_is_refused_when_the_adapter_fails_closed() -> None:
    assert SPENT["expect"]["failClosed"]["passes"] is False
    status, _ = get(
        app_with(
            client=spent(),
            ip_selector=fixed_ip,
            block_condition=SPENT["condition"],
            fail_closed=True,
        )
    )
    assert status == 403


def test_a_spent_quota_logs_one_error_naming_quota_exceeded_however_many_requests(
    caplog: pytest.LogCaptureFixture,
) -> None:
    log = SPENT["expect"]["log"]
    visitor = app_with(client=spent(), ip_selector=fixed_ip).test_client()

    with caplog.at_level(logging.DEBUG, logger="internetdata"):
        for _ in range(6):
            assert visitor.get("/").status_code == 200

    logged = [
        r
        for r in caplog.records
        if r.name == "internetdata" and r.levelno >= getattr(logging, log["level"].upper())
    ]
    assert len(logged) == 1 and log["names"] in logged[0].getMessage()


@pytest.mark.parametrize(
    ("status", "headers"),
    [(500, {}), (401, {}), (403, {}), (400, {}), (429, {"Retry-After": "7"})],
)
def test_a_failure_that_is_not_a_spent_quota_logs_no_quota_line(
    caplog: pytest.LogCaptureFixture, status: int, headers: dict[str, str]
) -> None:
    app = app_with(
        client=serving({"error": "no"}, status=status, headers=headers),
        ip_selector=fixed_ip,
        block_condition={"is_vpn": True},
    )
    with caplog.at_level(logging.DEBUG, logger="internetdata"):
        got, body = get(app)

    assert got == 200 and body["error"] == "InternetDataError"
    assert not [r for r in caplog.records if "quota_exceeded" in r.getMessage()]


def test_block_if_passes_a_spent_quota_unless_it_fails_closed() -> None:
    open_ = app_with(client=spent(), ip_selector=fixed_ip)
    closed = app_with(
        client=spent(),
        ip_selector=fixed_ip,
        guard={"condition": EMBARGO, "fail_closed": True},
    )

    assert open_.test_client().get("/guarded").status_code == 200
    assert closed.test_client().get("/guarded").status_code == 403


# A failed lookup is logged by the core, at most once a minute, and the request passes or not by
# ``fail_closed``. Three requests each, so a line logged every time shows.
FAILED = MIDDLEWARE["failedLookups"]


@pytest.mark.parametrize("fail_closed", [False, True], ids=["failOpen", "failClosed"])
@pytest.mark.parametrize("case", FAILED["cases"], ids=lambda c: c["name"])
def test_corpus_failed_lookups(
    case: dict[str, Any], fail_closed: bool, caplog: pytest.LogCaptureFixture
) -> None:
    app = app_with(
        client=serving(case["body"], status=case["status"], headers=case["headers"]),
        ip_selector=fixed_ip,
        block_condition=FAILED["condition"],
        fail_closed=fail_closed,
    )
    with caplog.at_level(logging.DEBUG, logger="internetdata"):
        responses = [get(app) for _ in range(3)]

    expect = FAILED["expect"]["failClosed" if fail_closed else "failOpen"]
    for status, body in responses:
        assert status == (200 if expect["passes"] else 403)
        if expect["passes"]:
            assert body["country"] is None and body["error"], "nothing may be attached"
    told = [r for r in caplog.records if "a lookup raised" in r.getMessage()]
    if case["log"] is None:
        assert told == []
        return
    [line] = told
    message = line.getMessage()
    assert (
        line.levelno == {"error": logging.ERROR, "warn": logging.WARNING}[case["log"]["level"]]
    )
    assert f"a lookup raised {case['log']['names']}" in message
    assert f"was {'refused' if fail_closed else 'let through'}" in message
    assert PUBLIC_IP not in message
    assert not any(str(value) in message for value in case["body"].values())


@pytest.mark.parametrize("key", MIDDLEWARE["noKey"]["keys"], ids=repr)
def test_corpus_no_key(
    key: str | None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("INTERNETDATA_API_KEY", raising=False)
    case = MIDDLEWARE["noKey"]
    with caplog.at_level(logging.WARNING, logger="internetdata"):
        app = app_with(api_key=key)
        for _ in range(2):
            _, body = get(app)
            assert body["attached"] is True
    told = [r for r in caplog.records if case["names"] in r.getMessage()]
    assert len(told) == case["warnings"], [r.getMessage() for r in caplog.records]


def test_a_client_of_the_callers_is_warned_of_no_key_by_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="internetdata"):
        _, body = get(app_with(client=serving(FREE)))
    assert body["attached"] is True
    assert not [r for r in caplog.records if MIDDLEWARE["noKey"]["names"] in r.getMessage()]


# The agent travels in the lookup's URL, so it is cut to what the API reads.
@pytest.mark.parametrize("agent", MIDDLEWARE["longAgent"]["agents"], ids=["quotes", "euros"])
def test_corpus_long_agent(agent: dict[str, Any]) -> None:
    case = MIDDLEWARE["longAgent"]
    sent: list[str | None] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.params.get("user_agent"))
        return httpx.Response(200, json={**FREE, "ip": case["ip"], "is_vpn": True})

    app = app_with(
        client=Client(cache=False, retries=0, transport=httpx.MockTransport(handle)),
        ip_selector=lambda _request: case["ip"],
        block_condition=case["condition"],
        allow_bots=True,
    )
    full = agent["prefix"] + agent["repeat"] * agent["times"]
    status = app.test_client().get("/", headers={"User-Agent": full}).status_code

    assert status == (403 if case["expect"]["blocked"] else 200)
    assert len(sent) == case["expect"]["requests"]
    assert sent == [full.encode()[: agent["sentBytes"]].decode()]
    assert len(sent[0].encode()) == agent["sentBytes"]  # type: ignore[union-attr]


# Flask reads a before_request that returns None as carry on, so an on_blocked that only logs,
# or forgets its return, has to leave the 403 standing.
def test_an_on_blocked_that_returns_nothing_still_refuses() -> None:
    seen: list[str | None] = []

    def note(found: Any) -> Any:
        seen.append(found.ip)

    client = serving(FREE)
    app = app_with(
        client=client, ip_selector=fixed_ip, block_condition=EMBARGO, on_blocked=note
    )
    assert get(app) == (403, {"error": "access denied"})

    guard = {"condition": EMBARGO, "on_blocked": note}
    app = app_with(guard=guard, client=client, ip_selector=fixed_ip)
    assert get(app, url="/guarded") == (403, {"error": "access denied"})

    async def checkout() -> str:
        return "served"

    with app.test_request_context("/"):
        app.preprocess_request()
        answer = asyncio.run(block_if(EMBARGO, on_blocked=note)(checkout)())
        assert answer != "served" and answer.status_code == 403
    assert seen == [PUBLIC_IP] * 3, "on_blocked was still asked"


# A response can be called, as a WSGI app, but not with the answer alone.
@pytest.mark.parametrize(
    "on_blocked",
    ["refuse", True, Response("no", 403), Forbidden()],
    ids=["a-string", "True", "a-response", "an-http-exception"],
)
def test_an_on_blocked_that_cannot_be_called_is_refused_where_it_is_built(
    on_blocked: Any,
) -> None:
    with pytest.raises(TypeError, match="on_blocked must be callable"):
        InternetData(Flask(__name__), on_blocked=on_blocked)
    with pytest.raises(TypeError, match="on_blocked must be callable"):
        InternetData(on_blocked=on_blocked)
    with pytest.raises(TypeError, match="on_blocked must be callable"):
        block_if(EMBARGO, on_blocked=on_blocked)


@pytest.mark.parametrize("option", ["skip", "ip_selector"])
def test_an_async_skip_or_selector_is_refused_where_the_extension_is_built(
    option: str,
) -> None:
    """Neither is awaited: an async ``skip`` answered a coroutine, which is true, so every
    request was skipped, and an async selector resolved no address. Both let a visitor the
    condition names in."""

    async def never_awaited(_request: Any) -> None:
        return None

    with pytest.raises(TypeError, match=f"{option} must not be async"):
        InternetData(Flask(__name__), client=serving(FREE), **{option: never_awaited})


def test_a_skip_that_answers_a_coroutine_skips_nobody() -> None:
    async def check(_request: Any) -> bool:
        return False

    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        block_condition=EMBARGO,
        skip=lambda incoming: check(incoming),
    )
    assert get(app) == (403, {"error": "access denied"})


@pytest.mark.parametrize("unset", [None, False, ""])
def test_an_unset_on_blocked_leaves_the_403(unset: Any) -> None:
    client = serving(FREE)
    app = app_with(
        client=client, ip_selector=fixed_ip, block_condition=EMBARGO, on_blocked=unset
    )
    assert get(app) == (403, {"error": "access denied"})
    guard = {"condition": EMBARGO, "on_blocked": unset}
    app = app_with(guard=guard, client=client, ip_selector=fixed_ip)
    assert get(app, url="/guarded") == (403, {"error": "access denied"})


@pytest.mark.parametrize("case", MIDDLEWARE["invalidConditions"], ids=lambda c: c["name"])
def test_corpus_a_condition_that_constrains_nothing_is_refused(case: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="constrains nothing"):
        InternetData(Flask(__name__), block_condition=case["condition"])
    # A per-view check refuses it as the view is decorated.
    with pytest.raises(ValueError, match="constrains nothing"):
        block_if(case["condition"])(describe)


async def refuse_later(found: Lookup) -> Any:
    await asyncio.sleep(0)
    return jsonify({"why": "later"}), 451


async def note_later(found: Lookup) -> Any:
    await asyncio.sleep(0)


class RefuseLater:
    async def __call__(self, found: Lookup) -> Any:
        return await refuse_later(found)


ASYNC_REFUSALS: dict[str, tuple[Any, tuple[int, dict[str, Any]]]] = {
    "async-def": (refuse_later, (451, {"why": "later"})),
    "returns-nothing": (note_later, (403, {"error": "access denied"})),
    "async-call": (RefuseLater(), (451, {"why": "later"})),
}


async def describe_later() -> Any:
    return describe()


@pytest.mark.parametrize("name", ASYNC_REFUSALS)
@pytest.mark.parametrize("url", ["/", "/async"])
def test_an_async_on_blocked_answers_for_the_extension(name: str, url: str) -> None:
    on_blocked, expected = ASYNC_REFUSALS[name]
    app = app_with(
        client=serving(FREE),
        ip_selector=fixed_ip,
        block_condition=EMBARGO,
        on_blocked=on_blocked,
    )
    app.route("/async", endpoint="later")(describe_later)
    assert get(app, url=url) == expected


@pytest.mark.parametrize("name", ASYNC_REFUSALS)
@pytest.mark.parametrize("url", ["/guarded", "/guarded-async"])
def test_an_async_on_blocked_answers_for_block_if(name: str, url: str) -> None:
    on_blocked, expected = ASYNC_REFUSALS[name]
    guard = {"condition": EMBARGO, "on_blocked": on_blocked}
    app = app_with(guard=guard, client=serving(FREE), ip_selector=fixed_ip)
    app.route("/guarded-async", endpoint="later")(block_if(**guard)(describe_later))
    assert get(app, url=url) == expected


# An async view runs in an event loop, where a sync guarded one it calls cannot wait for
# on_blocked on the same thread.
def test_a_guarded_view_called_inside_an_event_loop_answers_the_refusal() -> None:
    async def refuse(found: Lookup) -> Any:
        return jsonify({"why": request.path}), 451

    app = app_with(client=serving(FREE), ip_selector=fixed_ip)
    guarded = block_if(EMBARGO, on_blocked=refuse)(describe)

    @app.get("/dispatch")
    async def dispatch() -> Any:
        return guarded()

    assert get(app, url="/dispatch") == (451, {"why": "/dispatch"})
    # Handed this context, asgiref sends the refusal to the thread already waiting for it.
    answered: list[tuple[int, dict[str, Any]]] = []

    def under_one_thread() -> None:
        with AsyncSingleThreadContext():
            answered.append(get(app, url="/dispatch"))

    visit = threading.Thread(target=under_one_thread, daemon=True)
    visit.start()
    visit.join(10)
    assert answered == [(451, {"why": "/dispatch"})]


@pytest.mark.parametrize("name", ASYNC_REFUSALS)
def test_an_async_on_blocked_without_asgiref_is_refused_where_it_is_set(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr("internetdata_flask.find_spec", lambda _: None)
    on_blocked = ASYNC_REFUSALS[name][0]
    with pytest.raises(RuntimeError, match=r"flask\[async\]"):
        InternetData(client=serving(FREE), on_blocked=on_blocked)
    with pytest.raises(RuntimeError, match=r"flask\[async\]"):
        block_if(EMBARGO, on_blocked=on_blocked)
    # A sync one needs nothing more.
    InternetData(client=serving(FREE), on_blocked=lambda found: jsonify({}))


FORWARDED = MIDDLEWARE["forwardedPort"]


# Some proxies write a visitor's address with its port, and ProxyFix hands it on as
# request.remote_addr.
@pytest.mark.parametrize("through", ["xff", "default"])
@pytest.mark.parametrize("case", FORWARDED["cases"], ids=lambda c: c["name"])
def test_an_address_that_arrives_with_its_port_is_refused(
    case: dict[str, str], through: str
) -> None:
    served = serving(PAID)
    handed: list[str | None] = []
    options: dict[str, Any] = {
        "client": served,
        "block_condition": FORWARDED["condition"],
        "on_blocked": lambda found: handed.append(found.ip),
    }
    if through == "xff":
        options["ip_selector"] = xff_ip_selector()
    app = app_with(**options)
    if through == "default":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)  # type: ignore[method-assign]

    status, _ = get(app, {"X-Forwarded-For": case["address"]})

    assert status == 403
    assert served.asked == [case["asked"]]  # type: ignore[attr-defined]
    assert handed == [case["asked"]]


def crawler_answers(verdict: str, bot: dict[str, Any] | None, sent: list[str | None]) -> Client:
    """Answers carrying ``bot`` where the plan has it, and ``verdict`` for a sent agent,
    recording the agent each lookup sent in ``sent``."""

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.params.get("user_agent"))
        body: dict[str, Any] = {**FREE, "ip": request.url.path.lstrip("/")}
        if bot is not None:
            body["bot"] = bot
        if "user_agent" in request.url.params:
            body["user_agent"] = {"agent": "Googlebot", "kind": "bot", "verdict": verdict}
        return httpx.Response(200, json=body)

    return Client(cache=False, retries=0, transport=httpx.MockTransport(handle))


@pytest.mark.parametrize(
    ("verdict", "bot", "status"),
    [
        ("spoofed", {}, 403),
        ("verified", {**PAID["bot"], "verified": True}, 200),
        ("verified", None, 200),
    ],
    ids=["a-forged-crawler", "a-real-one", "a-plan-without-bot"],
)
def test_the_readmes_check_refuses_a_forged_crawler_past_the_fourth_agent(
    verdict: str, bot: dict[str, Any] | None, status: int
) -> None:
    readme = (pathlib.Path(__file__).parent.parent / "README.md").read_text()
    [block] = [
        code
        for code in re.findall(r"```python\n(.*?)```", readme, re.DOTALL)
        if "def refuse_unchecked_crawlers" in code
    ]
    sent: list[str | None] = []
    app = app_with(
        client=crawler_answers(verdict, bot, sent),
        allow_bots=True,
        ip_selector=header_ip_selector("X-Test-IP"),
        block_condition={"user_agent": {"verdict": "spoofed"}},
    )
    exec(block, {"app": app})  # noqa: S102 - our own README

    def visit(agent: str, peer: str = PUBLIC_IP) -> int:
        return get(app, {"User-Agent": agent, "X-Test-IP": peer})[0]

    assert [visit(f"Examplebot/{n}.0") for n in range(6)] == [status] * 6
    assert visit("Mozilla/5.0") == 200, "a browser claims no crawler"
    assert visit("Examplebot/1.0", "127.0.0.1") == 200, "a private address is answered locally"
    assert sent == [*[f"Examplebot/{n}.0" for n in range(4)], None, None, None]
