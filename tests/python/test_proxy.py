"""PROXY: every way of the device to the Internet goes through it, the network of the site does not. A real proxy and
real servers on this computer, reached only by names that the proxy alone knows."""

import http.server
import os
import ssl
import threading
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import fakes
import places
import test_licensing
from license_room import PUBLISH, licence_keys, run
from otr import conf, files, licensing, paths, proxy, repository, signed, stats
from otr.browser import policy
from otr.updates import source
from proxy_room import Proxy

NAMES = ("openthinrdp.com", "eu.i.posthog.com", "github.com", "updates.example.test", "repo.example.test")
PASSWORD = "p@ss/w rd%x"
ENCODED = "p%40ss%2Fw%20rd%25x"


class Origin(http.server.BaseHTTPRequestHandler):
    seen: ClassVar[list[str]] = []
    content: ClassVar[dict[str, bytes]] = {}

    def do_GET(self) -> None:
        Origin.seen.append(f"{self.command} {self.headers['Host']}{self.path}")
        data = Origin.content.get(self.path)
        self.send_response(200 if data is not None else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        self.wfile.write(data or b"")

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()

    def log_message(self, *_: object) -> None:
        pass


def served(test: unittest.TestCase, context: ssl.SSLContext | None) -> int:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Origin)
    server.daemon_threads = True
    if context:
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return server.server_port


def certificate(folder: Path) -> Path:
    """One certificate for every name, which the device trusts for the test (SSL_CERT_FILE)."""
    made = folder / "server.pem"
    alternative = "subjectAltName=" + ",".join(f"DNS:{name}" for name in NAMES)
    run(
        *("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "2"),
        *("-subj", "/CN=test", "-addext", alternative, "-keyout", folder / "server.key", "-out", made),
    )
    return made


class Behind(unittest.TestCase):
    """A device behind a proxy that asks for a user and a password."""

    login: ClassVar[str] = f"otr:{PASSWORD}"

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        Origin.seen.clear()
        Origin.content.clear()
        fakes.patch_all(self, [(paths, "STATE", self.dir / "state"), (paths, "EVENTS", self.dir / "events.log")])
        (self.dir / "state").mkdir()
        cert = certificate(self.dir)
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(cert, self.dir / "server.key")
        secure, plain = served(self, context), served(self, None)
        names = {name: secure for name in NAMES}
        self.proxy = Proxy(names | {"plain.example.test": plain}, self.login)
        self.port = self.proxy.start()
        self.addCleanup(self.proxy.server_close)
        self.addCleanup(self.proxy.shutdown)
        environment = {"SSL_CERT_FILE": str(cert)}
        patched = mock.patch.dict(os.environ, environment)
        patched.start()
        self.addCleanup(patched.stop)
        for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY"):
            os.environ.pop(name, None)
        self.settings = self.dir / "openthinrdp.conf"
        fakes.read_only_from(self, self.settings)
        # (the tests of the device send updates and counts to files and to this computer, tests/run-tests.sh)
        real = [(source, "SERVER", "https://github.com"), (stats, "URL", "https://eu.i.posthog.com/batch/")]
        fakes.patch_all(self, real)
        self.set(PROXY=f"http://otr:{ENCODED}@127.0.0.1:{self.port}")

    def set(self, **values: str) -> None:
        self.settings.write_text("".join(f"{k}={v}\n" for k, v in values.items()))

    def said(self) -> str:
        return files.read(paths.EVENTS) or ""


class EveryWayOut(Behind):
    def test_updates_go_through_the_proxy_with_its_password(self) -> None:
        Origin.content["/o/r/releases/latest/download/LATEST.txt"] = b"version=1.0.0\n"
        target = self.dir / "LATEST.txt"
        self.assertTrue(source.Release("o/r").get("LATEST.txt", target))
        self.assertEqual(target.read_bytes(), b"version=1.0.0\n")
        self.assertEqual(self.proxy.seen, ["CONNECT github.com:443"])
        self.assertEqual(Origin.seen, ["GET github.com/o/r/releases/latest/download/LATEST.txt"])

    def test_the_list_of_licences_is_fetched_through_the_proxy(self) -> None:
        """At its real address, reached only by the proxy: a list signed with a key made here is taken and counts."""
        key = licence_keys(self.dir / "keys")
        listed = self.dir / "active.txt"
        lines = sorted([licensing.entry("AA", "signin"), test_licensing.server.moment_line(int(time.time()))])
        listed.write_text("\n".join([licensing.HEADER, *lines, ""]))
        gpg = ("gpg", "--homedir", self.dir / "keys/gnupg", "--batch", "--armor", "--detach-sign")
        run(*gpg, "-o", f"{listed}.sig", listed)
        run(PUBLISH / "sign-mldsa.sh", self.dir / "keys/license-mldsa.key", listed)
        for suffix in ("", *signed.SUFFIXES):
            Origin.content[f"/licenses/active.txt{suffix}"] = Path(f"{listed}{suffix}").read_bytes()
        self.set(PROXY=f"otr:{ENCODED}@127.0.0.1:{self.port}", SIGNIN="pin")
        replaced = [(licensing, "key", lambda: key), (licensing, "site_id", lambda: "AA")]
        fakes.patch_all(self, [*replaced, (paths, "ETC", self.dir / "etc"), (licensing, "BUILT", self.dir / "BUILT")])
        (self.dir / "etc").mkdir()
        self.assertFalse(licensing.allowed())
        licensing.fetch()
        self.assertTrue(licensing.allowed())
        self.assertEqual(set(self.proxy.seen), {"CONNECT openthinrdp.com:443"})

    def test_the_anonymous_counts_and_the_hardware_report(self) -> None:
        Origin.content["/batch/"] = b"{}"
        self.assertTrue(stats.post([("otr_week", "version", "1")], "00000000-0000-4000-8000-000000000000"))
        self.assertEqual(self.proxy.seen, ["CONNECT eu.i.posthog.com:443"])
        self.assertEqual(Origin.seen, ["POST eu.i.posthog.com/batch/"])

    def test_the_key_of_a_repository_of_a_maker(self) -> None:
        key = licence_keys(self.dir / "repo-keys")
        Origin.content["/key.gpg"] = key.openpgp.read_bytes()
        made = repository.Repository(
            "https://repo.example.test/debian stable main", "https://repo.example.test/key.gpg",
            (signed.openpgp_fingerprints(key.openpgp.read_bytes())[0],), "k.gpg", "l", "54test",
        )  # fmt: skip
        self.assertEqual(made._fetched(), key.openpgp.read_bytes())
        self.assertEqual(self.proxy.seen, ["CONNECT repo.example.test:443"])

    def test_apt_asks_which_way_to_go(self) -> None:
        self.set(PROXY=f"http://otr:{ENCODED}@127.0.0.1:{self.port}", PROXY_EXCEPT=".example.local 192.0.2.0/24")
        url = f"http://otr:{ENCODED}@127.0.0.1:{self.port}"
        cases = {
            "http://deb.debian.org/debian": url,
            "https://packages.microsoft.com/repos": url,
            "http://mirror.example.local/debian": "DIRECT",
            "http://192.0.2.10/debian": "DIRECT",
            "http://10.1.2.3/debian": "DIRECT",
            "http://aptserver/debian": "DIRECT",
        }
        for address, way in cases.items():
            with self.subTest(address):
                self.assertEqual(proxy.answer_apt(conf.Layers(), address), way)
        self.set()
        self.assertEqual(proxy.answer_apt(conf.Layers(), "http://deb.debian.org/"), "")


class NotThroughTheProxy(Behind):
    def test_the_network_of_the_site_is_reached_straight(self) -> None:
        port = served(self, None)
        Origin.content["/file"] = b"here"
        with proxy.urlopen(f"http://127.0.0.1:{port}/file", timeout=10) as answer:
            self.assertEqual(answer.read(), b"here")
        self.assertEqual(self.proxy.seen, [])

    def test_what_is_excepted_is_reached_straight(self) -> None:
        self.set(PROXY=f"otr:{ENCODED}@127.0.0.1:{self.port}", PROXY_EXCEPT="example.test")
        with self.assertRaises(OSError):  # its name does not resolve: nothing but the proxy knows it
            proxy.urlopen("https://updates.example.test/x", timeout=5)
        self.assertEqual(self.proxy.seen, [])

    def test_the_rules(self) -> None:
        cases = {
            "localhost": True, "nas": True, "printer.local": True, "172.20.1.1": True, "169.254.3.4": True,
            "[fd00::1]": True, "8.8.8.8": False, "github.com": False, "a.corp.example": True,
            "corp.example": True, "notcorp.example": False, "198.51.100.7": True, "x.sub.net.test": True,
        }  # fmt: skip
        self.set(PROXY_EXCEPT="corp.example, 198.51.100.0/24; *.sub.net.test")
        for host, straight in cases.items():
            with self.subTest(host):
                self.assertEqual(proxy.direct(host, conf.Layers()), straight)
        self.set(PROXY_EXCEPT="*")
        self.assertTrue(proxy.direct("github.com", conf.Layers()))

    def test_without_a_proxy_nothing_changes(self) -> None:
        self.set()
        self.assertIsNone(proxy.read(conf.Layers().get("PROXY")))
        self.assertIsNone(proxy.rdp(conf.Layers(), "pc.example.test"))


class WhatGoesWrong(Behind):
    def test_a_wrong_password_is_said_once_without_it(self) -> None:
        self.set(PROXY=f"http://otr:wrong-secret@127.0.0.1:{self.port}")
        target = self.dir / "file"
        for _ in range(3):
            with self.assertRaises(source.Silent):
                source.Release("o/r").get("LATEST.txt", target)
        self.assertEqual(self.said().count("asks for a user name and a password"), 1)
        self.assertNotIn("wrong-secret", self.said())
        self.assertNotIn("github", self.said())  # nothing of what was asked for
        self.assertTrue(any(line.startswith("407 CONNECT") for line in self.proxy.seen))
        self.assertEqual(proxy.reach(conf.Layers(), "github.com"), proxy.AUTH)

    def test_no_password_at_all(self) -> None:
        self.set(PROXY=f"127.0.0.1:{self.port}")
        self.assertFalse(stats.post([("otr_week", "a", "1")], "00000000-0000-4000-8000-000000000000"))
        self.assertIn("asks for a user name and a password", self.said())

    def test_a_proxy_that_does_not_answer_and_then_does(self) -> None:
        self.set(PROXY="127.0.0.1:1")
        with self.assertRaises(source.Silent):
            source.Release("o/r").get("LATEST.txt", self.dir / "file")
        self.assertIn("proxy 127.0.0.1:1 does not answer", self.said())
        self.assertEqual(proxy.reach(conf.Layers(), "github.com"), proxy.DOWN)
        self.set(PROXY=f"otr:{ENCODED}@127.0.0.1:{self.port}")
        self.assertEqual(proxy.reach(conf.Layers(), "github.com"), proxy.YES)
        self.assertEqual(proxy.reach(conf.Layers(), "nowhere.example.test"), proxy.NO)
        self.assertEqual(Origin.seen, [])  # nothing is sent to look

    def test_the_line_of_the_diagnostics_writes_no_event(self) -> None:
        self.set(PROXY="127.0.0.1:1")
        self.assertEqual(proxy.reach(conf.Layers(), "github.com", quiet=True), proxy.DOWN)
        self.assertEqual(self.said(), "")


class Freerdp(unittest.TestCase):
    def test_takes_the_login_as_it_is(self) -> None:
        site = proxy.read("an%20na:s%40x%2Fy@proxy.example.com:3128")
        assert site
        self.assertEqual("http://an na:s@x/y@proxy.example.com:3128", site.freerdp)


class Written(unittest.TestCase):
    def test_the_password_is_never_shown(self) -> None:
        shown = proxy.hidden("otr:secret@proxy.example.test:3128")
        self.assertEqual(shown, "http://otr:****@proxy.example.test:3128")
        for value in ("", "proxy.example.test:3128", "http://otr@proxy.example.test:3128"):
            self.assertEqual(proxy.hidden(value), value)

    def test_reading_the_value(self) -> None:
        read = proxy.read(f"http://otr:{ENCODED}@[fd00::1]:8080/")
        assert read
        self.assertEqual((read.user, read.password, read.host, read.port), ("otr", PASSWORD, "[fd00::1]", 8080))
        self.assertEqual(read.url, f"http://otr:{ENCODED}@[fd00::1]:8080")
        for value in ("", "proxy.example.test", "host:0", "host:99999", "https://host:1"):
            with self.subTest(value):
                self.assertIsNone(proxy.read(value))

    def test_the_browsers_get_the_proxy_without_the_password(self) -> None:
        settings = fakes.layers(PROXY="otr:secret@proxy.example.test:3128", PROXY_EXCEPT="example.local")
        chromium, firefox = policy.chromium(settings), policy.firefox(settings)
        self.assertEqual(chromium["ProxySettings"]["ProxyServer"], "proxy.example.test:3128")
        self.assertIn(".example.local", chromium["ProxySettings"]["ProxyBypassList"])
        self.assertEqual(firefox["Proxy"]["HTTPProxy"], "proxy.example.test:3128")
        self.assertNotIn("secret", str(chromium) + str(firefox))
        self.assertNotIn("ProxySettings", policy.chromium(fakes.layers()))


if __name__ == "__main__":
    unittest.main()
