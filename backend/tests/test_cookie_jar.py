"""Cookie rules of the run cookie jar (ADR 0046): pure parsing / matching, no database."""

from runs import cookie_jar as cj

HTTPS = "https://vc.example.org/sdk"
NOW = 1_000_000.0


def one(line, url=HTTPS, now=NOW):
    return cj.parse_set_cookie(line, url, now)


def test_a_session_cookie_is_parsed_with_its_defaults():
    c = one("sid=abc; Path=/; HttpOnly")
    assert (c["name"], c["value"], c["path"], c["secure"], c["expires"]) == ("sid", "abc", "/", False, None)
    assert c["origin"] == "https://vc.example.org:443" and c["host_only"] is True


def test_the_default_path_is_the_directory_of_the_url():
    assert one("a=1", "https://h.test/api/v1/login")["path"] == "/api/v1"
    assert one("a=1", "https://h.test/login")["path"] == "/"


def test_max_age_wins_over_expires_and_zero_deletes():
    c = one("a=1; Max-Age=60; Expires=Thu, 01 Jan 1970 00:00:00 GMT")
    assert c["expires"] == NOW + 60
    jar = cj.merge([], [c], NOW)
    gone = one("a=; Max-Age=0")
    assert cj.merge(jar, [gone], NOW) == []


def test_a_past_expires_deletes_the_stored_cookie():
    jar = cj.merge([], [one("a=1")], NOW)
    assert cj.merge(jar, [one("a=x; Expires=Thu, 01 Jan 1970 00:00:00 GMT")], NOW) == []


def test_an_expired_cookie_is_not_sent():
    jar = cj.merge([], [one("a=1; Max-Age=10")], NOW)
    assert cj.header_for(jar, HTTPS, NOW + 5) == "a=1"
    assert cj.header_for(jar, HTTPS, NOW + 11) is None


def test_a_secure_cookie_is_never_sent_over_plain_http():
    secure = cj.parse_set_cookie("s=1; Secure", "https://h.test:8443/x", NOW)
    jar = cj.merge([], [secure], NOW)
    assert cj.header_for(jar, "https://h.test:8443/y", NOW) == "s=1"
    plain = cj.parse_set_cookie("p=1; Secure", "http://h.test/x", NOW)  # issued over http: still never sent in clear
    assert cj.header_for(cj.merge([], [plain], NOW), "http://h.test/y", NOW) is None


def test_the_cookie_goes_back_to_its_origin_only():
    jar = cj.merge([], [one("a=1; Domain=example.org")], NOW)
    assert cj.header_for(jar, "https://vc.example.org/x", NOW) == "a=1"
    assert cj.header_for(jar, "https://other.example.org/x", NOW) is None  # sibling host, even covered by Domain
    assert cj.header_for(jar, "https://vc.example.org:8443/x", NOW) is None  # another port
    assert cj.header_for(jar, "http://vc.example.org/x", NOW) is None  # another scheme
    assert cj.header_for(jar, "https://example.org/x", NOW) is None


def test_a_domain_that_does_not_cover_the_issuing_host_is_refused():
    assert one("a=1; Domain=evil.test") is None
    assert one("a=1; Domain=ample.org") is None  # a suffix of the text is not a parent domain
    assert cj.parse_set_cookie("a=1; Domain=10.0.0.2", "http://10.0.0.1/", NOW) is None


def test_path_is_a_prefix_match_on_segments():
    jar = cj.merge([], [one("a=1; Path=/sdk")], NOW)
    assert cj.header_for(jar, "https://vc.example.org/sdk", NOW) == "a=1"
    assert cj.header_for(jar, "https://vc.example.org/sdk/x", NOW) == "a=1"
    assert cj.header_for(jar, "https://vc.example.org/sdkx", NOW) is None
    assert cj.header_for(jar, "https://vc.example.org/", NOW) is None


def test_a_new_value_replaces_the_old_one_and_names_coexist():
    jar = cj.merge([], [one("a=1"), one("b=2")], NOW)
    jar = cj.merge(jar, [one("a=3")], NOW + 1)
    assert sorted(cj.values(jar)) == ["2", "3"]
    assert cj.header_for(jar, HTTPS, NOW + 1) in ("b=2; a=3", "a=3; b=2")


def test_malformed_or_oversized_lines_are_ignored():
    for bad in ("", "novalue", "=x", "a b=1", "a=1\r\nSet-Cookie: b=2", "a=" + "x" * 5000):
        assert one(bad) is None
    assert cj.parse_set_cookie("a=1", "ftp://h.test/", NOW) is None


def test_the_jar_and_the_header_are_bounded():
    jar = []
    for i in range(30):
        jar = cj.merge(jar, [one(f"c{i}=v", now=NOW + i)], NOW + 30)
    assert len(jar) == cj.MAX_COOKIES and jar[0]["name"] == "c10"  # the oldest left first
    big = [one(f"k{i}=" + "v" * 1000, now=NOW + i) for i in range(10)]
    header = cj.header_for(cj.merge([], big, NOW + 10), HTTPS, NOW + 10)
    assert header is not None and len(header) <= cj.MAX_HEADER_CHARS and not header.endswith("v" * 1001)


def test_the_cookie_jar_setting_is_parsed():
    assert cj.parse_jar_setting(None) == ("none", "") and cj.parse_jar_setting("none") == ("none", "")
    assert cj.parse_jar_setting("run") == ("run", "") and cj.parse_jar_setting("run:a-b_1") == ("run", "a-b_1")
    for bad in ("", "run:", "run:A", "run:a b", "run:" + "x" * 33, "forever", 1, ["run"]):
        assert cj.parse_jar_setting(bad) is None
