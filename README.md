# [<img src="https://s3.internetdata.io/internetdata-public/brand/mark.svg" alt="InternetData" height="28"/>](https://internetdata.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask) InternetData Flask Extension

[![PyPI](https://img.shields.io/pypi/v/internetdata-flask.svg)](https://pypi.org/project/internetdata-flask/)
[![license](https://img.shields.io/pypi/l/internetdata-flask.svg)](LICENSE)

The official [Flask](https://flask.palletsprojects.com) extension for the [InternetData](https://internetdata.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask) API.

It looks up the visitor behind each request, where they are, which network they come from and whether it's a VPN, a proxy, Tor or a hosting server, and hands the answer to your views. Blocking is opt-in.

## Getting Started

```bash
pip install internetdata-flask
```

Requires Python 3.11 or newer and Flask 3.0 or newer.

**Start with a free API key**, no card needed: create one in the [console](https://app.internetdata.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask) and pass it in. A free key answers the basics on its organization's quota: the country, the network, the hostname, and the Tor, relay and anycast flags. Every lookup your app makes counts against that quota, and past it each lookup fails with `quota_exceeded` until the quota resets. A paid plan answers more, VPN, the proxy flags, hosting, CDN, bot, carrier, satellite, the service flags, the city, the company and its abuse contact among them, at the volume you need ([pricing](https://internetdata.io/pricing?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask)).

```python
import os

from flask import Flask
from internetdata_flask import InternetData

app = Flask(__name__)
InternetData(app, api_key=os.environ.get("INTERNETDATA_API_KEY"))
```

`init_app(app)` is supported for the application-factory pattern.

```python
from internetdata_flask import lookup


@app.route("/")
def index():
    found = lookup()
    country = found.result.location.country_name if found and found.result else "somewhere"
    return f"Hello, visitor from {country}"
```

By default nothing is blocked. Every request gets an answer and your own code decides what it means: a currency to show, a sign-up to review, a page to keep from some countries. A request your `skip` claims gets no answer, and `lookup()` is `None` for it.

## Blocking

Pass a `block_condition` and a matching request is answered with `403` and never reaches your views.

```python
InternetData(
    app,
    api_key=os.environ.get("INTERNETDATA_API_KEY"),
    block_condition={"location": {"country": ["CU", "IR", "KP"]}},
)
```

A condition is written in the shape of a result, keyed by the same names the API uses, and only the members you name are considered, so it can refuse on anything in the answer. The country works on every plan, and so does the first of these:

```python
{"is_anycast": True}  # anycast space
{"asn": {"type": "hosting"}}  # the network's type
[{"is_bot": True}, {"is_satellite": True}]  # crawlers, monitors and scanners; satellite space
{"place": {"category": "airport"}}  # an airport's network, from a plan that includes `place`
[{"is_hosting": True}, {"is_cdn": True}]  # traffic from servers, not people
[{"is_vpn": True}, {"is_tor": True}]  # anonymity: a list is OR
{"is_vpn": True, "vpn": {"provider": "nordvpn"}}  # one provider
{"dcproxy": {"hits": {"gte": 5}}}  # a numeric threshold
```

Values are matched by equality, strings without regard to case. A list means any-of. A member the answer holds as a list, such as `web`'s rows or `pubproxy`'s `protocols`, matches when any one element does: `{"web": {"port": 443}}`. A dict of `gte`/`gt`/`lte`/`lt` compares numbers, and every bound you give must hold, so two of them are a range. Members set to `False` or `None` are ignored, so a condition states the signals you act on; one that constrains nothing would match every request, and is refused when the extension is built rather than silently blocking all your traffic.

A rule on residential proxies or on hosting also turns away people on iCloud Private Relay, Apple's privacy service for iPhone and Mac users, since the addresses it gives them are often seen as both. To act on those signals, check `is_relay` first in your own view:

```python
from flask import redirect, render_template
from internetdata_flask import lookup


@app.get("/signup")
def signup():
    found = lookup()
    result = found.result if found else None
    if result and not result.is_relay and (result.is_resproxy or result.is_hosting):
        return redirect("/verify-email")
    return render_template("signup.html")
```

Replace the refusal with `on_blocked`, which takes the answer and returns a response. It may be `async def`, with Flask's async extra installed (`pip install "flask[async]"`):

```python
InternetData(
    app,
    api_key=os.environ.get("INTERNETDATA_API_KEY"),
    block_condition={"location": {"country": ["CU", "IR", "KP"]}},
    on_blocked=lambda found: (render_template("unavailable.html"), 451),
)
```

### Letting verified crawlers through

`allow_bots=True` sends each request's own `User-Agent` header with its lookup when it names a crawler, and a request whose answer verifies that crawler, `lookup().result.user_agent.verdict == "verified"`, is never refused, by `block_condition` or by `block_if`; the answer is still attached. Any other agent, or none, is not sent, since its verdict could only be `not_bot`. One address is looked up with at most four crawler agents an hour: past those its lookup sends none, and a request passes as a crawler only where the answer's `bot.verified` is true. It is off by default, which keeps one cached answer per address rather than one per agent.

```python
InternetData(
    app,
    api_key=os.environ.get("INTERNETDATA_API_KEY"),
    block_condition={"is_hosting": True},
    allow_bots=True,
)
```

With it on, a condition can name the verdict, refusing a forged crawler: `{"user_agent": {"verdict": "spoofed"}}`. Past its four agents an address gets no verdict, so a forged crawler gets by that rule. On a plan that answers `bot`, this refuses any crawler name past the four unless `bot` vouches for the address. Register it after the extension:

```python
from flask import abort, request
from internetdata.middleware import names_crawler
from internetdata_flask import lookup


@app.before_request
def refuse_unchecked_crawlers():
    found = lookup()
    if found and found.agent_unsent and found.result and not found.result.is_bogon:
        bot = found.result.bot
        claims = names_crawler(request.headers.get("User-Agent", ""))
        if claims and bot and not bot.verified:
            abort(403)
```

Only the answer of a paid plan that includes it carries `user_agent`: a free key's answer never has a verdict and lets no crawler through, and the extension warns once when that happens. `bot` and `is_bot` come with the answers of a paid plan that includes them too, so a free key gets no bot pass.

### Blocking one view

`block_condition` applies to every view. To refuse a visitor on some views only, decorate them below the route, sync or async:

```python
from internetdata_flask import block_if


@app.get("/checkout")
@block_if({"location": {"country": ["CU", "IR", "KP"]}})
def checkout(): ...
```

`block_if` takes the same condition, `on_blocked`, `fail_closed` and `on_missing_field`. It judges the answer the extension already attached, so a visitor is looked up once however many views check them, and it warns once for a member your plan doesn't include. A request `skip` claimed reaches the view. The extension still has to have seen the request: on an app without it, or in a `before_request` registered ahead of it, `block_if` raises `RuntimeError` instead of letting everyone through.

## Where the client address comes from

This is the setting that decides whether any of the above works, and it is the one thing only you can get right.

By default the extension uses `request.remote_addr`, which is the socket peer unless you have wrapped the app in werkzeug's `ProxyFix`. Behind a load balancer without it, every visitor looks like the load balancer, and that is the address that gets looked up: every visitor gets your proxy's country and network, and if it is a hosting address, a hosting rule blocks everyone. A load balancer in your own network usually has a private address, which the extension answers locally without a lookup, as an address with no country, and logs a warning. Adding `ProxyFix` is Flask's own answer and everything else here follows from it. It counts proxies from the right (`x_for=1` believes the last `X-Forwarded-For` entry), so it is right only when the app cannot be reached except through those proxies: anyone who connects to the app directly writes that entry themselves.

For an edge that writes the address into its own header, name the header:

```python
from internetdata_flask import header_ip_selector

InternetData(
    app,
    api_key=os.environ.get("INTERNETDATA_API_KEY"),
    ip_selector=header_ip_selector("CF-Connecting-IP"),  # or True-Client-IP, or your own
)
```

That header is read from every connection, whatever your proxy settings, so name it only when your edge is the one way in: let only its published address ranges reach the app, or have your own proxy drop the header from every other connection. Otherwise a visitor who reaches the app directly picks the address that gets looked up.

`xff_ip_selector()` reads `X-Forwarded-For` directly. Be aware that the left-most entry is whatever the caller sent, because proxies append to that header, so it's only trustworthy when an edge you control overwrites it. If you know how many proxies sit in front, count from the right instead: `xff_ip_selector(1)` is the address your nearest proxy saw.

Anything else, pass your own callable. It receives the request and returns an address. It is called, never awaited, so an `async def` one is refused when the extension is built, as an `async def` `skip` is.

If the address resolves to a private one, the extension says so once through the `internetdata` logger. That is expected on localhost and is the signal to fix your configuration anywhere else.

## When a lookup fails

The request is let through, and the reason is recorded on the answer's `error`. Our outage should not become yours, so a network failure, a rate limit or a rejected key all fail open. Pass `fail_closed=True` to block instead. Private addresses are answered locally and never fail, so this will not lock you out in development. A key whose organization's quota is spent, or a paid key past its overage cap, fails the lookup too, and so does a server using no key once its own address has used its quota: `internetdata` raises `quota_exceeded`, a `429` that lasts until the quota resets, so the request goes on with no answer attached, and `fail_closed` blocks it like any other failure. The extension logs an error naming `quota_exceeded` on the `internetdata` logger, at most once a minute. An answer whose `cap_reached` is true (none is served today) fails the same way, as a `CappedAnswerError` whose `result` holds the answer, and is logged by the same line.

Other failures are logged too, so a site that checks nobody does not stay quiet, each kind of line at most once a minute. A key the API refuses (`unauthorized`, `forbidden`) is an error on the `internetdata` logger, and a network failure, a server error or a rate limit is a warning, sent through `on_warn` if you set it. A `bad_request` is not logged, since a visitor can cause one, but for a `404`: the API answers no address with one, so your `base_url` names no lookup API, and that is an error on the `internetdata` logger too. An extension given no key, or a blank one, and no `client` of yours warns once when it is built.

## Cost and latency

Answers are cached for an hour, so a returning visitor costs nothing, and private addresses never leave the process. A cache miss is one request to our API, bounded at 2.5 seconds by default and not retried: on a request path, failing open quickly beats holding a visitor while we try again. Both are adjustable with `timeout` and `retries`, and the cache through an `InternetData` client you build yourself and pass as `client`.

Skip what you do not care about:

```python
InternetData(app, skip=lambda request: request.path.startswith("/static"))
```

Beyond a few million distinct visitors a day, stop calling the API per request: look addresses up locally in [our databases](https://internetdata.io/databases?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask) instead.

## Absent is not false

A free key's answers, the basics, leave out `is_vpn`, `is_hosting`, `is_cdn`, the five proxy flags (`is_ispproxy` among them), `is_bot`, `is_place`, `is_carrier`, `is_satellite`, the service flags (`is_ssh`, `is_smtp`, `is_web`, `is_dns_resolver` and `is_bittorrent`), the detail behind them, `bot`, `place`, the company and the abuse contact (`company`, `abuse`), and the paid members inside `location` and `asn`, such as `location.city` and `asn.type`. A field your plan does not include is `None`, which means "not in your plan" rather than "checked, and no". `is_bot`, `is_place`, `is_carrier`, `is_satellite`, the service flags, `asn.type`, `company` and `abuse` read `None` too, never `False`, `""` or an empty object, so `result.raw` is how you tell a member the API sent as `false` from one it left out. `is_place` is on a paid plan, and `place` on a paid plan that includes it.

```python
lookup().result.flagged("is_vpn")  # False rather than None on a plan without it
```

A `block_condition` naming a member your plan does not serve, `location.city` in the basics and `company.type` included, can never match, so the extension warns once instead of failing silently. Pass `on_missing_field="raise"` to make it an error.

## Other Libraries

There are official InternetData client libraries available for many languages including PHP, Python, Go, Java, and Ruby. See our GitHub at https://github.com/internetdata for more.

## About InternetData

Geolocation, anonymity, ownership, network, service and domain data for any IP address, AS or domain, by API or as databases you download.

[<picture><source media="(prefers-color-scheme: dark)" srcset="https://s3.internetdata.io/internetdata-public/brand/logo-dark.svg"><img src="https://s3.internetdata.io/internetdata-public/brand/logo.svg" alt="InternetData" height="40"/></picture>](https://internetdata.io/?utm_source=readme&utm_medium=referral&utm_campaign=sdk-python-flask)

## License

This project is licensed under the [MIT License](LICENSE).
