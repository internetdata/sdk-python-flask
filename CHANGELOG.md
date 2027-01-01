# Changelog

What each release changed for you, newest first. Each line is a commit's summary, linked to its full description and diff.

## 2.0.18 - 2027-01-01

### Fixes

- Require internetdata 3.8.3 to reject ambiguous base URLs at startup ([`927b317`](https://github.com/internetdata/sdk-python-flask/commit/927b3176365485b2b29cf205ba0df0af5a6352c8))

## 2.0.17 - 2026-12-30

### Fixes

- Require internetdata 3.8.2: a negative depth or an @ past a base_url's host is refused ([`7ed2254`](https://github.com/internetdata/sdk-python-flask/commit/7ed22544a6ad581de31b70ddf7638554920cf6c2))

## 2.0.16 - 2026-12-29

### Fixes

- Require internetdata 3.8.1: an address with its port is checked, not let through ([`2c95c1f`](https://github.com/internetdata/sdk-python-flask/commit/2c95c1f5fd0921318c2457499c7011596e021be1))

## 2.0.15 - 2026-12-28

### Features

- Require internetdata 3.8.0: an async skip or ip_selector no longer lets visitors in ([`3ca5247`](https://github.com/internetdata/sdk-python-flask/commit/3ca52477aace15d7e5cb9a978781c575bb0bc2f9))

### Fixes

- An async on_blocked answers inside a running event loop too ([`ed5128a`](https://github.com/internetdata/sdk-python-flask/commit/ed5128a06dfb59779f62b75be9ad8260f439a836))
- block_if raises on a request the extension never saw, instead of letting it in ([`dc53455`](https://github.com/internetdata/sdk-python-flask/commit/dc53455840a849e357d303fa476e65e3d55ec8aa))

## 2.0.14 - 2026-12-27

### Fixes

- An async def on_blocked answers a refused visitor ([`b2c220e`](https://github.com/internetdata/sdk-python-flask/commit/b2c220e8fa8ddc386773762b75907c2721c5fa12))
- Require internetdata 3.7.1: the key is no longer printed, and a bad base_url stops the app at startup ([`d7fcb06`](https://github.com/internetdata/sdk-python-flask/commit/d7fcb06df90ce8141edb9c97abe748394aef4aeb))

## 2.0.13 - 2026-12-26

### Features

- Require internetdata 3.7.0: a wrong base URL is logged, and a base_url password is never printed ([`b0db40b`](https://github.com/internetdata/sdk-python-flask/commit/b0db40bdd45700c31c488c9dc347b7e673218d9a))

## 2.0.12 - 2026-12-24

### Fixes

- A refused visitor stays refused when on_blocked returns nothing ([`25b3d40`](https://github.com/internetdata/sdk-python-flask/commit/25b3d404b79e0a32a307fc20eb84d586de9fff45))
- An on_blocked that cannot be called is refused where it is set ([`0a2665c`](https://github.com/internetdata/sdk-python-flask/commit/0a2665c78f0eb67b0019c4337b955894cc637cc5))

## 2.0.11 - 2026-12-24

### Features

- Require internetdata 3.6.0: a refused key and a failed lookup are logged, and a long User-Agent no longer gets past a block ([`1e52a3b`](https://github.com/internetdata/sdk-python-flask/commit/1e52a3b3666271aa642cb493a6fd583201713986))

## 2.0.10 - 2026-12-23

### Fixes

- Require internetdata 3.5.1: the middleware warns once of a non-public client address, whatever the address ([`8a1be39`](https://github.com/internetdata/sdk-python-flask/commit/8a1be39606682b56f4fb8cf5beddc0718f5fbc31))
- README: a server using no key has a quota of its own ([`9e517e1`](https://github.com/internetdata/sdk-python-flask/commit/9e517e16e9a3567a935b76653f71d3e6dbf07cee))

## 2.0.9 - 2026-12-16

### Features

- Require internetdata 3.5.0: IP Place's is_place and place, and the capped answer's new message ([`16a39dd`](https://github.com/internetdata/sdk-python-flask/commit/16a39ddbb72c1bc2c8436466f86f09472cab026e))

## 2.0.8 - 2026-12-13

### Fixes

- Require internetdata 3.4.3: an optional member sent as null reads as absent, and a skip or selector that cannot be called is refused where the middleware is built ([`6ca5b77`](https://github.com/internetdata/sdk-python-flask/commit/6ca5b77ee28ae0194c42b25b5555ed2921e08e0e))

## 2.0.7 - 2026-12-12

### Fixes

- Require internetdata 3.4.2: a cache size or TTL no cache can keep is refused where the client is built ([`e86565a`](https://github.com/internetdata/sdk-python-flask/commit/e86565a8eccb7cf6a140d8dbf22200056235605d))

## 2.0.6 - 2026-12-12

### Fixes

- Require internetdata 3.4.1: the middleware refuses a bad retry count and block condition where it is built ([`05ade05`](https://github.com/internetdata/sdk-python-flask/commit/05ade053dbe20c63c75b3294016bd21fba43e61b))

## 2.0.5 - 2026-12-11

### Features

- Require internetdata 3.4.0: allow_bots sends the User-Agent of 19 more named crawlers ([`2e0f275`](https://github.com/internetdata/sdk-python-flask/commit/2e0f275a80aa808cdaf7a46d41a24fecb9be67cf))

## 2.0.4 - 2026-12-08

### Fixes

- Require internetdata 3.3.1: allow_bots sends the User-Agent of 36 more named crawlers ([`cf338ae`](https://github.com/internetdata/sdk-python-flask/commit/cf338ae5396e62b8b7e5fa7989beac368216da5e))

## 2.0.3 - 2026-12-07

### Features

- Require internetdata 3.3.0: a spent quota's 429 is logged once a minute ([`0ea1c13`](https://github.com/internetdata/sdk-python-flask/commit/0ea1c13136e352038b15288a91c28e8a1235a8ae))

## 2.0.2 - 2026-12-05

### Features

- Require internetdata 3.2.0: is_ispproxy and ispproxy ([`7d819f1`](https://github.com/internetdata/sdk-python-flask/commit/7d819f103dfef948075edb4518aa39c9f2ec1cfd))

### Fixes

- Docs: a free key answers the basics on its quota ([`7b1845b`](https://github.com/internetdata/sdk-python-flask/commit/7b1845b871ca0491732eec693d09f6871a3d75f1))

## 2.0.1 - 2026-12-03

### Features

- Require internetdata 3.1.0: reverse_ip, reverse_asn, reverse_ns, reverse_mx and a domain's company ([`6ad8ce9`](https://github.com/internetdata/sdk-python-flask/commit/6ad8ce9dea104474ebe4fc5df6905a40791f230a))

## 2.0.0 - 2026-11-29

### Breaking changes

- Require internetdata 3.0.0: a capped answer fails the lookup, logged once a minute ([`c91f356`](https://github.com/internetdata/sdk-python-flask/commit/c91f356675c199c15c949740e684634a8d683e1d))

## 1.1.4 - 2026-11-29

### Features

- Require internetdata 2.24.0: a lookup answer without company and abuse reads ([`400aca4`](https://github.com/internetdata/sdk-python-flask/commit/400aca46c6e8e4dfc110348d5c3a4aa0a8417ebb))

## 1.1.3 - 2026-11-28

### Features

- Require internetdata 2.23.0: allow_bots sends only a crawler's User-Agent, at most four an address ([`9aa4ac1`](https://github.com/internetdata/sdk-python-flask/commit/9aa4ac1bb8e7062485a6a73cf9054b64bbf97be6))

## 1.1.2 - 2026-11-27

### Features

- Require internetdata 2.22.0: a keyless answer without the AS's type reads ([`6172554`](https://github.com/internetdata/sdk-python-flask/commit/6172554bc6127b8d63f914fede9ddf3950b95647))

## 1.1.1 - 2026-11-26

### Features

- Require internetdata 2.21.0: a keyless answer without the bot, carrier, satellite and service flags reads ([`a916d96`](https://github.com/internetdata/sdk-python-flask/commit/a916d9647c46b1bb76e099f1b61c15a13388318b))

## 1.1.0 - 2026-11-25

### Features

- Require internetdata 2.20.0: a user agent with a lookup, and allow_bots in the middleware core ([`3a3db45`](https://github.com/internetdata/sdk-python-flask/commit/3a3db458e7ac8aed7a5f24d6b524c093bdd0cf0e))
- Let a verified crawler through with allow_bots ([`cc29280`](https://github.com/internetdata/sdk-python-flask/commit/cc29280d4babb0b9031a301fff2a409d6d6bfd8c))

## 1.0.8 - 2026-11-24

### Features

- Require internetdata 2.19.0: a block condition matches any element of a list member ([`751ce38`](https://github.com/internetdata/sdk-python-flask/commit/751ce3851859943472d00b5437b356b790529adf))

## 1.0.7 - 2026-11-23

### Fixes

- Require internetdata 2.18.1: whose operator an unverified bot names ([`e3eceb1`](https://github.com/internetdata/sdk-python-flask/commit/e3eceb16c7d0f571621ec1ac1e63ad6324d0f257))

## 1.0.6 - 2026-11-22

### Features

- Require internetdata 2.18.0: whether a bot uses an address, and whose ([`4d0324d`](https://github.com/internetdata/sdk-python-flask/commit/4d0324d1c682b2f903a865867d32bc344fc06bc8))

## 1.0.5 - 2026-11-20

### Features

- Require internetdata 2.17.0: a paid domain answer's hosting, co-hosted domains, home page, redirects and backlinks ([`aed52f5`](https://github.com/internetdata/sdk-python-flask/commit/aed52f5d22873f38429fb14ecc0b0fc12d0a2836))

## 1.0.4 - 2026-11-20

### Features

- Require internetdata 2.16.0: a tier, standing, license type, format or outcome the API adds reads as served ([`32dda09`](https://github.com/internetdata/sdk-python-flask/commit/32dda091ae1ab690b860ff93d06aeb2bc35d7f51))

## 1.0.3 - 2026-11-19

### Fixes

- Require internetdata 2.15.2: a reduced answer is cached a minute at most ([`f786263`](https://github.com/internetdata/sdk-python-flask/commit/f786263e3953a28c33419d962a3999a026ffa3a3))

## 1.0.2 - 2026-11-19

### Fixes

- Require internetdata 2.15.1: cap_reached on a paid answer past its overage cap ([`714a9eb`](https://github.com/internetdata/sdk-python-flask/commit/714a9ebe0b038d7ad7eb9cb09560ae901bd7c174))

## 1.0.1 - 2026-11-14

### Fixes

- Require internetdata 2.12.1: a 403 can mean the key lacks the ip.lookup scope ([`e084a6e`](https://github.com/internetdata/sdk-python-flask/commit/e084a6ef78e157babf8ec301f184bbfb4d297864))

## 1.0.0 - 2026-11-14

### Features

- Attach the visitor's InternetData record to every request, read with `lookup()`: the location, the network and the company behind the address, and the anonymity and hosting flags your plan serves ([`c4884fd`](https://github.com/internetdata/sdk-python-flask/commit/c4884fd4f098a724145f92abed8b722df2cb95a6))
- Refuse a request with a `block_condition` written in the shape of a result, by country, network type, anonymity or any other member, with 403 or an `on_blocked` of your own ([`c4884fd`](https://github.com/internetdata/sdk-python-flask/commit/c4884fd4f098a724145f92abed8b722df2cb95a6))
- Refuse one view with the `block_if` decorator, sync or async, judging the answer the extension already attached ([`c4884fd`](https://github.com/internetdata/sdk-python-flask/commit/c4884fd4f098a724145f92abed8b722df2cb95a6))
- Choose where the client address comes from: `request.remote_addr` by default, `xff_ip_selector`, `header_ip_selector` for a header your edge writes, or a callable of your own ([`c4884fd`](https://github.com/internetdata/sdk-python-flask/commit/c4884fd4f098a724145f92abed8b722df2cb95a6))
- Fail open on any lookup failure unless `fail_closed` is set, with a 2.5 s bound, no retry and a cache by default ([`c4884fd`](https://github.com/internetdata/sdk-python-flask/commit/c4884fd4f098a724145f92abed8b722df2cb95a6))
