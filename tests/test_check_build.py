"""Tests for skills/spiced-gg/scripts/check_build.py. Run: python3 -m unittest"""

import importlib.util
import json
import os
import contextlib
import io
import random
import re
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
from unittest import mock
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_DIR = os.path.join(ROOT, "skills", "spiced-gg")
SCRIPT = os.path.join(SKILL_DIR, "scripts", "check_build.py")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
MANIFEST_MD = os.path.join(SKILL_DIR, "references", "remote-config-and-manifest.md")

PASS = "PASSES the documented rules"
FAIL = "WOULD BE REJECTED"

INDEX_HEAD = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Clean fixture game</title>'
    '<script type="application/json" id="fixture-cfg">{"fixtureSetting": true}</script></head>\n'
)
INDEX_BODY = '<body><canvas id="fixture-canvas"></canvas><script src="./main.js"></script>\n'
INDEX_TAIL = '<iframe src="./frame.html" title="fixture frame"></iframe></body></html>\n'

CLEAN = {
    "index.html": INDEX_HEAD + INDEX_BODY + INDEX_TAIL,
    "frame.html": "<!doctype html><html><head><title>Fixture frame page</title></head><body><p>Fixture frame body text</p></body></html>\n",
    "main.js": 'document.getElementById("fixture-canvas").addEventListener("click", function () { return 1; });\n',
    "style.css": "body { margin: 0; background: #101010; }\n",
    "assets/fixture-sprite.png": b"\x89PNG\r\n\x1a\nfixture-not-really-a-png",
    "platform.json": '{"engine": "Fixture Engine", "min_width": 640, "config": {"fixtureSpeed": 3}}\n',
}


def with_index(body_line, head=INDEX_HEAD):
    files = dict(CLEAN)
    files["index.html"] = head + INDEX_BODY + body_line + INDEX_TAIL
    return files


def padded_manifest(size):
    """A valid platform.json of exactly `size` bytes, padded with JSON whitespace.

    The padding mixes all four whitespace characters so it does not compress
    beyond 200:1 in a zip.
    """
    body = '{"engine": "Fixture Engine"}'
    rng = random.Random(size)
    return body + "".join(rng.choice(" \t\r\n") for _ in range(size - len(body)))


def load_module():
    spec = importlib.util.spec_from_file_location("check_build_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def published_handler_names():
    """The names in the fenced block after "These are the names refused:" in SKILL.md."""
    with open(SKILL_MD, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"These are the names refused:\s*```\n(.*?)```", text, re.S)
    if m is None:
        raise AssertionError("SKILL.md has no published list of refused event-handler names")
    return set(m.group(1).split())


def write_tree(root, files):
    for rel, content in files.items():
        full = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(content.encode("utf-8") if isinstance(content, str) else content)


def write_zip(path, files, prefix="", extra=None):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, content in files.items():
                zf.writestr(prefix + rel, content)
            for info, content in (extra or []):
                zf.writestr(info, content)


def run_cli(path, *args, timeout=120):
    proc = subprocess.run(
        [sys.executable, "-I", SCRIPT, path] + list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def page(x):
    return "<!doctype html><html><head><title>t</title></head><body>" + x + "</body></html>\n"


def patch_central(path, name, flag_or=0, version_needed=None, crc_xor=0, new_name=None):
    """Patch one central-directory record of a zip in place (zip format, APPNOTE 4.3.12)."""
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    eocd = data.rfind(b"PK\x05\x06")
    count, _, offset = struct.unpack_from("<HII", data, eocd + 10)
    i = offset
    for _ in range(count):
        assert data[i:i + 4] == b"PK\x01\x02"
        nlen, elen, clen = struct.unpack_from("<HHH", data, i + 28)
        if bytes(data[i + 46:i + 46 + nlen]) == name.encode("utf-8"):
            if flag_or:
                struct.pack_into("<H", data, i + 8, struct.unpack_from("<H", data, i + 8)[0] | flag_or)
            if version_needed is not None:
                struct.pack_into("<H", data, i + 6, version_needed)
            if crc_xor:
                struct.pack_into("<I", data, i + 16, struct.unpack_from("<I", data, i + 16)[0] ^ crc_xor)
            if new_name is not None:
                assert len(new_name) == nlen
                data[i + 46:i + 46 + nlen] = new_name
            with open(path, "wb") as fh:
                fh.write(bytes(data))
            return
        i += 46 + nlen + elen + clen
    raise AssertionError("no central-directory record for %r" % name)


def case_sensitive_fs(directory):
    probe = os.path.join(directory, "CaseProbe")
    open(probe, "w").close()
    sensitive = not os.path.exists(os.path.join(directory, "caseprobe"))
    os.remove(probe)
    return sensitive


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.outputs = []
        self.fixture_files = []

    def tearDown(self):
        self._tmp.cleanup()

    def folder(self, files, name="build"):
        d = os.path.join(self.tmp, name)
        write_tree(d, files)
        self.fixture_files.append(files)
        return d

    def zip(self, files, name="build.zip", prefix="", extra=None):
        p = os.path.join(self.tmp, name)
        write_zip(p, files, prefix, extra)
        self.fixture_files.append(files)
        return p

    def check(self, path, *args):
        code, out, err = run_cli(path, "--json", *args)
        self.outputs.append(out + err)
        text_code, text_out, text_err = run_cli(path, *args)
        self.outputs.append(text_out + text_err)
        self.assertEqual(code, text_code, "JSON and text runs disagree on the exit code")
        return code, (json.loads(out) if out.strip() else None), text_out

    def assert_only_rule(self, path, rule):
        code, data, text = self.check(path)
        rules = sorted(set(f["rule"] for f in data["findings"]))
        self.assertEqual(rules, [rule], json.dumps(data["findings"], indent=2))
        self.assertEqual(code, 1)
        self.assertEqual(text.splitlines()[0], FAIL)
        return data

    def both(self, files, rule, folder_ok=True):
        """Run the same fixture as a folder and as a zip; both must fail only `rule`."""
        results = []
        if folder_ok:
            with self.subTest(kind="folder"):
                results.append(self.assert_only_rule(self.folder(files), rule))
        with self.subTest(kind="zip"):
            results.append(self.assert_only_rule(self.zip(files), rule))
        return results


class CleanBuild(Base):
    def test_clean_folder_passes(self):
        code, data, text = self.check(self.folder(CLEAN))
        self.assertEqual(code, 0, json.dumps(data, indent=2))
        self.assertEqual(data["findings"], [])
        self.assertEqual(text.splitlines()[0], PASS)

    def test_clean_zip_passes(self):
        code, data, text = self.check(self.zip(CLEAN))
        self.assertEqual(code, 0, json.dumps(data, indent=2))
        self.assertEqual(text.splitlines()[0], PASS)
        self.assertEqual(data["warnings"], [])

    def test_json_data_block_passes(self):
        # CLEAN carries a <script type="application/json"> block in the entry document.
        self.assertIn('type="application/json"', CLEAN["index.html"])
        for path in (self.folder(CLEAN), self.zip(CLEAN)):
            code, data, _ = self.check(path)
            self.assertEqual(code, 0)

    def test_footer_next_steps_and_wording(self):
        code, data, text = self.check(self.folder(CLEAN))
        lines = text.rstrip("\n").splitlines()
        self.assertTrue(lines[-1].startswith("The platform's own checks at upload are what count"))
        self.assertIn("uploading on spiced.gg asks you to confirm the build complies with the developer documentation", lines[-1])
        self.assertIn("https://spiced.gg/developers/upload", text)
        self.assertIn("zip from inside the build folder so index.html is at the root", text.lower())
        self.assertIn("Not checked by this script: confirm yourself", text)
        self.assertIn("Left out, not a rejection", text)
        for item in ("ad network", "store or payment page", "Card-details", "Crypto miners", "signed-in player"):
            self.assertIn(item, text)
        self.assertIn("Spiced-gg/spiced-skills@", data["rules_source"])
        self.assertIn(data["rules_source"], text)


class Rejections(Base):
    def test_wrapper_folder_zip(self):
        p = self.zip(CLEAN, prefix="mygame/")
        data = self.assert_only_rule(p, "index.html at the archive root")
        self.assertIn("single wrapper folder", data["findings"][0]["why"])

    def test_inline_script(self):
        self.both(with_index("<script>window.fixtureInline = 1;</script>\n"), "No inline <script>")

    def test_inline_script_in_other_html(self):
        files = dict(CLEAN)
        files["frame.html"] = "<html><head><title>Fixture frame two</title></head><body><script>fixtureFrame();</script></body></html>\n"
        self.both(files, "No inline <script>")

    def test_inline_module_script(self):
        self.both(with_index('<script type="module">import "./main.js";</script>\n'), "No inline <script>")

    def test_body_onload(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY.replace("<body>", '<body onload="fixtureInit()">') + INDEX_TAIL
        data = self.both(files, "No event-handler attributes")
        self.assertIn("onload", data[0]["findings"][0]["why"])

    def test_javascript_href(self):
        self.both(with_index('<a href="javascript:fixtureGo()">Fixture link</a>\n'), "No javascript: URLs")

    def test_javascript_form_action(self):
        self.both(with_index('<form action=" JavaScript:fixtureSubmit()"><button>Fixture send</button></form>\n'), "No javascript: URLs")

    def test_off_build_script_src(self):
        for src in ("https://cdn.example.com/fixture-lib.js", "//cdn.example.com/fixture-lib.js", "data:text/javascript,fixture()", "blob:https://example.com/fixture-blob"):
            with self.subTest(src=src.split(":")[0]):
                self.both(with_index('<script src="%s"></script>\n' % src), "No <script src> off the build")

    def test_case_collision(self):
        files = dict(CLEAN)
        files["Main.js"] = "console.log('fixture upper case twin');\n"
        folder_ok = case_sensitive_fs(self.tmp)
        self.both(files, "No two paths differing only in case", folder_ok=folder_ok)

    def test_symlink_folder(self):
        d = self.folder(CLEAN)
        os.symlink("main.js", os.path.join(d, "fixture-link.js"))
        self.assert_only_rule(d, "No symlinks or hard links")

    def test_symlink_zip(self):
        info = zipfile.ZipInfo("fixture-link.js")
        info.create_system = 3
        info.external_attr = (0o120777 << 16)
        self.assert_only_rule(self.zip(CLEAN, extra=[(info, "main.js")]), "No symlinks or hard links")

    def test_over_limit_html(self):
        files = dict(CLEAN)
        files["big.html"] = os.urandom(8 * 1024 * 1024 + 1)
        self.both(files, "At most 8 MiB per HTML file")

    def test_unknown_manifest_key(self):
        files = dict(CLEAN)
        files["platform.json"] = '{"engine": "Fixture Engine", "fixture_unknown_key": 1}\n'
        self.both(files, "platform.json uses only documented keys and shapes")

    def test_manifest_engine_too_long(self):
        files = dict(CLEAN)
        files["platform.json"] = json.dumps({"engine": "E" * 41}) + "\n"
        self.both(files, "platform.json uses only documented keys and shapes")

    def test_missing_head(self):
        files = dict(CLEAN)
        files["index.html"] = "<!doctype html><title>Fixture headless</title>\n" + INDEX_BODY + INDEX_TAIL
        self.both(files, "Entry document must contain exactly one <head>")

    def test_two_heads(self):
        files = with_index("<head><title>Fixture second head</title></head>\n")
        self.both(files, "Entry document must contain exactly one <head>")

    def test_unterminated_comment(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + INDEX_TAIL + "<!-- fixture comment never closed\n"
        self.both(files, "Entry document must parse unambiguously")

    def test_unterminated_tag(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + INDEX_TAIL + '<div class="fixture-unclosed\n'
        self.both(files, "Entry document must parse unambiguously")

    def test_windows_reserved_name(self):
        files = dict(CLEAN)
        files["con.js"] = "console.log('fixture reserved');\n"
        self.both(files, "No Windows reserved names")

    def test_name_ending_in_dot_zip(self):
        files = dict(CLEAN)
        files["fixture-trailing."] = "fixture trailing dot\n"
        self.assert_only_rule(self.zip(files), "No names ending in a space or a dot")

    def test_control_character_zip(self):
        files = dict(CLEAN)
        files["fixture\x01ctl.js"] = "console.log('fixture control');\n"
        self.assert_only_rule(self.zip(files), "No control characters in names")

    def test_absolute_path_zip(self):
        self.assert_only_rule(self.zip(CLEAN, extra=[(zipfile.ZipInfo("/fixture-abs.js"), "x")]), "No absolute paths")

    def test_dotdot_zip(self):
        self.assert_only_rule(self.zip(CLEAN, extra=[(zipfile.ZipInfo("../fixture-up.js"), "x")]), "No paths climbing out with ..")

    def test_duplicate_zip(self):
        self.assert_only_rule(self.zip(CLEAN, extra=[(zipfile.ZipInfo("./main.js"), "x")]), "No two entries resolving to the same path")

    def test_long_name_zip(self):
        files = dict(CLEAN)
        files["n" * 256 + ".js"] = "x"
        self.assert_only_rule(self.zip(files), "Name length")

    def test_compression_ratio_zip(self):
        files = dict(CLEAN)
        files["fixture-empty.bin"] = b"\x00" * (2 * 1024 * 1024)
        self.assert_only_rule(self.zip(files), "No file compressed beyond 200:1")

    def test_body_before_head(self):
        files = dict(CLEAN)
        files["index.html"] = '<!doctype html><html lang="en">' + INDEX_BODY + '<head><title>Fixture late head</title></head>\n' + INDEX_TAIL
        self.both(files, "Entry document <head> must come before <body>")

    def test_unterminated_cdata_and_declarations(self):
        for tail, kind in (
            ("<![CDATA[ fixture cdata never closed\n", "CDATA section"),
            ("<!fixture-declaration never closed\n", "declaration"),
            ("<?fixture-instruction never closed\n", "declaration"),
        ):
            with self.subTest(kind=kind, tail=tail[:3]):
                files = dict(CLEAN)
                files["index.html"] = INDEX_HEAD + INDEX_BODY + INDEX_TAIL + tail
                data = self.both(files, "Entry document must parse unambiguously")
                self.assertIn(kind, data[0]["findings"][0]["why"])

    def test_javascript_url_documented_attributes(self):
        for line in (
            '<svg><a xlink:href="javascript:fixtureGo()"><text>Fixture</text></a></svg>\n',
            '<form><button formaction="javascript:fixtureSend()">Fixture send</button></form>\n',
            '<iframe src="javascript:fixtureFrame()" title="fixture js frame"></iframe>\n',
            '<frameset><frame src="javascript:fixtureFrame()"></frameset>\n',
            '<embed src="javascript:fixtureEmbed()">\n',
            '<object data="javascript:fixtureObject()"></object>\n',
        ):
            with self.subTest(line=line[:12]):
                self.both(with_index(line), "No javascript: URLs")

    def test_manifest_zero_bytes(self):
        files = dict(CLEAN)
        files["platform.json"] = ""
        data = self.both(files, "platform.json uses only documented keys and shapes")
        self.assertIn("zero bytes", data[0]["findings"][0]["why"])
        self.assertIn("Leave the file out", data[0]["findings"][0]["fix"])

    def test_manifest_one_byte_over_16_kib(self):
        files = dict(CLEAN)
        files["platform.json"] = padded_manifest(16 * 1024 + 1)
        self.both(files, "platform.json uses only documented keys and shapes")

    def test_manifest_retired_keys(self):
        for key, value in (("connect", ["https://api.example.com"]), ("entry", "index.html")):
            with self.subTest(key=key):
                files = dict(CLEAN)
                files["platform.json"] = json.dumps({"engine": "Fixture Engine", key: value}) + "\n"
                data = self.both(files, "platform.json uses only documented keys and shapes")
                findings = data[0]["findings"]
                self.assertEqual(len(findings), 1, json.dumps(findings, indent=2))
                self.assertIn("rejected by name", findings[0]["why"])
                self.assertIn("put index.html at the archive root", findings[0]["fix"])
                self.assertIn("list backend origins on the listing's edit page", findings[0]["fix"])

    def test_manifest_viewport_out_of_range(self):
        for key, value in (("min_width", 0), ("min_width", -1), ("min_width", 7681), ("min_height", 0), ("min_height", 4321)):
            with self.subTest(key=key, value=value):
                files = dict(CLEAN)
                files["platform.json"] = json.dumps({key: value}) + "\n"
                self.both(files, "platform.json uses only documented keys and shapes")


class EventHandlers(Base):
    def results(self, files):
        for path in (self.folder(files), self.zip(files)):
            code, data, text = self.check(path)
            yield code, data, text

    def test_on_words_that_are_not_handlers_pass(self):
        files = with_index('<div once only onboarding>Fixture words</div>\n')
        for code, data, text in self.results(files):
            self.assertEqual(code, 0, json.dumps(data, indent=2))
            self.assertEqual(data["findings"], [])
            self.assertEqual(text.splitlines()[0], PASS)

    def test_listed_handlers_fail(self):
        # onclick, onload and ontoggle were already refused; the rest are new on the published list.
        for name in ("onclick", "onload", "ontoggle", "onpointerdown", "ontouchstart", "onanimationend", "onfullscreenchange", "onselectstart"):
            with self.subTest(name=name):
                data = self.both(with_index('<div %s="fixtureGo()">Fixture</div>\n' % name), "No event-handler attributes")
                self.assertIn(name, data[0]["findings"][0]["why"])

    def test_unlisted_on_names_pass_without_warnings(self):
        # SKILL.md: "An attribute that only starts with `on` (`once`, `only`,
        # `onboarding`) is fine." That covers made-up names and HTML Standard
        # handlers that are not on the published list.
        for name in ("onfoo", "oncommand", "onpagereveal"):
            with self.subTest(name=name):
                for code, data, text in self.results(with_index('<div %s="fixtureGo()">Fixture</div>\n' % name)):
                    self.assertEqual(code, 0, json.dumps(data, indent=2))
                    self.assertEqual(data["findings"], [])
                    self.assertEqual(data["warnings"], [])

    def test_event_handler_set(self):
        attrs = load_module().EVENT_HANDLER_ATTRS
        self.assertIsInstance(attrs, frozenset)
        self.assertIn("onclick", attrs)
        self.assertIn("onload", attrs)
        for name in attrs:
            self.assertTrue(name.startswith("on"), name)
        for name in ("once", "only", "onboarding"):
            self.assertNotIn(name, attrs)

    def test_event_handler_set_matches_published_list(self):
        published = published_handler_names()
        attrs = load_module().EVENT_HANDLER_ATTRS
        self.assertEqual(
            set(attrs),
            published,
            "only in check_build.py: %s; only in SKILL.md: %s" % (sorted(set(attrs) - published), sorted(published - set(attrs))),
        )


class LeftOut(Base):
    def test_unserved_file_is_left_out_with_reference_warning(self):
        files = dict(CLEAN)
        files["assets/fixture-logo.svg"] = "<svg xmlns='http://www.w3.org/2000/svg'></svg>\n"
        files["main.js"] = CLEAN["main.js"] + 'var fixtureImg = "assets/fixture-logo.svg";\n'
        for path in (self.folder(files), self.zip(files)):
            code, data, text = self.check(path)
            self.assertEqual(code, 0, json.dumps(data["findings"]))
            self.assertIn("assets/fixture-logo.svg", [r["path"] for r in data["left_out"]])
            self.assertIn("Reference to a left-out file", [w["rule"] for w in data["warnings"]])

    def test_nested_archive_left_out(self):
        files = dict(CLEAN)
        files["fixture-extra.zip"] = b"PK fixture"
        code, data, _ = self.check(self.zip(files))
        self.assertEqual(code, 0)
        self.assertIn("archive inside the archive", data["left_out"][0]["reason"])

    def test_off_site_iframe_is_a_warning(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + '<iframe src="https://example.com/fixture-embed"></iframe></body></html>\n'
        code, data, _ = self.check(self.folder(files))
        self.assertEqual(code, 0)
        self.assertIn("<iframe> must load a page from the build", [w["rule"] for w in data["warnings"]])

    def test_off_site_frame_is_a_warning(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + '<frameset><frame src="https://example.com/fixture-embed"></frameset></body></html>\n'
        for path in (self.folder(files), self.zip(files)):
            code, data, _ = self.check(path)
            self.assertEqual(code, 0, json.dumps(data["findings"]))
            self.assertIn("<frame> must load a page from the build", [w["rule"] for w in data["warnings"]])


class Passing(Base):
    """The passing side of each rule the documentation changed."""

    def assert_clean(self, files, kinds=("folder", "zip")):
        for kind in kinds:
            with self.subTest(kind=kind):
                path = self.folder(files) if kind == "folder" else self.zip(files)
                code, data, text = self.check(path)
                self.assertEqual(code, 0, json.dumps(data, indent=2))
                self.assertEqual(data["findings"], [])
                self.assertEqual(text.splitlines()[0], PASS)
                yield data

    def test_manifest_exactly_16_kib(self):
        files = dict(CLEAN)
        files["platform.json"] = padded_manifest(16 * 1024)
        self.assertEqual(len(files["platform.json"].encode("utf-8")), 16384)
        for data in self.assert_clean(files):
            self.assertEqual(data["warnings"], [])

    def test_manifest_viewport_bounds(self):
        for key, value in (("min_width", 1), ("min_width", 7680), ("min_height", 1), ("min_height", 4320)):
            with self.subTest(key=key, value=value):
                files = dict(CLEAN)
                files["platform.json"] = json.dumps({key: value}) + "\n"
                list(self.assert_clean(files, kinds=("zip",)))

    def test_once_only_onboarding_do_not_fail(self):
        list(self.assert_clean(with_index('<div once only onboarding>Fixture words</div>\n')))

    def test_javascript_url_elsewhere_is_a_warning(self):
        for line in ('<img src="javascript:fixtureImg()" alt="fixture">\n', '<video poster="javascript:fixturePoster()"></video>\n'):
            with self.subTest(line=line[:8]):
                for data in self.assert_clean(with_index(line), kinds=("zip",)):
                    self.assertIn("javascript: URL in another attribute", [w["rule"] for w in data["warnings"]])

    def test_frame_into_the_build(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + '<frameset><frame src="./frame.html"></frameset></body></html>\n'
        for data in self.assert_clean(files):
            self.assertEqual(data["warnings"], [])

    def test_terminated_cdata_and_declarations(self):
        files = dict(CLEAN)
        files["index.html"] = INDEX_HEAD + INDEX_BODY + INDEX_TAIL + "<![CDATA[ fixture cdata closed ]]>\n<?fixture-instruction closed ?>\n<!fixture-declaration closed>\n"
        list(self.assert_clean(files))


class Counts(unittest.TestCase):
    """Entry count and zip size at their limits. Separate from Base to run the CLI once per fixture."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def run_json(self, path):
        code, out, err = run_cli(path, "--json")
        return code, json.loads(out)

    @staticmethod
    def filled(total_files):
        files = dict(CLEAN)
        for i in range(total_files - len(CLEAN)):
            files["fill-%05d.txt" % i] = "f"
        return files

    def rules(self, data):
        return sorted(set(f["rule"] for f in data["findings"]))

    def test_zip_exactly_10000_entries_passes(self):
        p = os.path.join(self.tmp, "b.zip")
        write_zip(p, self.filled(10000))
        code, data = self.run_json(p)
        self.assertEqual(data["stats"]["entries"], 10000)
        self.assertEqual(code, 0, json.dumps(data["findings"]))

    def test_zip_folder_entry_is_one_over(self):
        p = os.path.join(self.tmp, "b.zip")
        write_zip(p, self.filled(10000), extra=[(zipfile.ZipInfo("assets/"), "")])
        code, data = self.run_json(p)
        self.assertEqual(data["stats"]["entries"], 10001)
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(data), ["At most 10,000 entries"])

    def test_zip_left_out_file_is_one_over(self):
        p = os.path.join(self.tmp, "b.zip")
        files = self.filled(10000)
        files[".DS_Store"] = "fixture leftover"
        write_zip(p, files)
        code, data = self.run_json(p)
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(data), ["At most 10,000 entries"])

    def test_folder_10000_files_with_a_folder_warns(self):
        # CLEAN has one subfolder (assets/), so 10,000 files make 10,001 with it.
        d = os.path.join(self.tmp, "b")
        write_tree(d, self.filled(10000))
        code, data = self.run_json(d)
        self.assertEqual(code, 0, json.dumps(data["findings"]))
        hits = [w for w in data["warnings"] if w["rule"] == "At most 10,000 entries"]
        self.assertEqual(len(hits), 1, json.dumps(data["warnings"], indent=2))
        self.assertIn("writes an entry for each folder", hits[0]["why"])

    def test_folder_10001_files_fails(self):
        d = os.path.join(self.tmp, "b")
        write_tree(d, self.filled(10001))
        code, data = self.run_json(d)
        self.assertEqual(code, 1)
        self.assertEqual(self.rules(data), ["At most 10,000 entries"])

    def test_zip_size_boundary(self):
        module = load_module()
        p = os.path.join(self.tmp, "b.zip")
        write_zip(p, CLEAN)
        limit = 1024 ** 3
        self.assertEqual(module._ZIP_BYTES, 1073741824)
        for size, expect in ((limit, []), (limit + 1, ["Zip at most 1 GiB"])):
            with self.subTest(size=size):
                with mock.patch.object(module.os.path, "getsize", return_value=size):
                    report = module.run(p, False)
                self.assertEqual(sorted(set(f["rule"] for f in report.findings)), expect)
                self.assertEqual([w for w in report.warnings if "Zip" in w["rule"]], [])


class Refusals(Base):
    def test_project_root_with_git(self):
        files = dict(CLEAN)
        files[".git/HEAD"] = "ref: refs/heads/fixture\n"
        d = self.folder(files)
        code, out, err = run_cli(d)
        self.assertEqual(code, 2)
        self.assertIn("exported build", err)
        code, _, _ = run_cli(d, "--force")
        self.assertIn(code, (0, 1))

    def test_project_root_with_env_zip(self):
        files = dict(CLEAN)
        files[".env"] = "FIXTURE_VALUE=placeholder\n"
        code, out, err = run_cli(self.zip(files))
        self.assertEqual(code, 2)

    def test_no_index_anywhere(self):
        files = {"main.js": "console.log('fixture no index');\n"}
        code, out, err = run_cli(self.folder(files))
        self.assertEqual(code, 2)
        code, out, _ = run_cli(self.folder(files, "b2"), "--force")
        self.assertEqual(code, 1)

    def test_usage_errors(self):
        self.assertEqual(run_cli(os.path.join(self.tmp, "missing"))[0], 2)
        bad = os.path.join(self.tmp, "notazip.zip")
        with open(bad, "w") as fh:
            fh.write("fixture not a zip\n")
        self.assertEqual(run_cli(bad)[0], 2)

    def test_read_only(self):
        d = self.folder(CLEAN)
        before = sorted((r, sorted(f)) for r, _, f in os.walk(d))
        self.check(d)
        self.assertEqual(before, sorted((r, sorted(f)) for r, _, f in os.walk(d)))


class Adversarial(Base):
    """Fixtures from an adversarial review. Each has a timeout so a hang counts as a failure."""

    def timed(self, path, *args, limit=2.0):
        start = time.monotonic()
        code, out, err = run_cli(path, "--json", *args, timeout=max(30, limit * 5))
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, limit, "took %.1f s" % elapsed)
        self.assertNotIn("Traceback", err)
        return code, out, err

    def rules(self, out):
        data = json.loads(out)
        return sorted(set(f["rule"] for f in data["findings"])), data

    # 1. Long unbroken runs in scanned text must not hang the reference scan.
    def test_long_run_does_not_hang(self):
        run = "var d='" + "0123456789abcdef" * 18750 + "';"
        for name in ("big.js", "big.css", "big.html"):
            with self.subTest(name=name):
                files = dict(CLEAN)
                files[name] = run
                files["LICENSE"] = "fixture licence text"
                code, out, err = self.timed(self.folder(files, name="b-" + name.replace(".", "-")))
                self.assertEqual(code, 0, out + err)

    # 2. No pass verdict when a page or the manifest cannot be read.
    def assert_unread(self, path, name):
        code, out, err = self.timed(path)
        self.assertEqual(code, 2, out + err)
        data = json.loads(out)
        self.assertTrue(data.get("refused"), out)
        self.assertIn(name, data["message"])
        self.assertNotIn(PASS, out)
        code, out, err = run_cli(path)
        self.assertEqual(code, 2)
        self.assertNotIn(PASS, out + err)
        self.assertIn(name, err)

    def test_encrypted_index_is_not_a_pass(self):
        p = self.zip(CLEAN)
        patch_central(p, "index.html", flag_or=0x1)
        self.assert_unread(p, "index.html")

    def test_bad_crc_index_is_not_a_pass(self):
        p = self.zip(CLEAN)
        patch_central(p, "index.html", crc_xor=0xFFFFFFFF)
        self.assert_unread(p, "index.html")

    def test_encrypted_manifest_is_not_a_pass(self):
        p = self.zip(CLEAN)
        patch_central(p, "platform.json", flag_or=0x1)
        self.assert_unread(p, "platform.json")

    # 3. No tracebacks.
    def test_bad_utf8_name_is_unreadable_archive(self):
        files = dict(CLEAN)
        files["abcd"] = "fixture"
        p = self.zip(files)
        patch_central(p, "abcd", flag_or=0x800, new_name=b"\xff\xfe\xfd\xfc")
        code, out, err = self.timed(p)
        self.assertEqual(code, 2, out + err)
        self.assertIn("Not a readable zip archive", json.loads(out)["message"])

    def test_version_needed_99_is_unreadable_archive(self):
        p = self.zip(CLEAN)
        patch_central(p, "main.js", version_needed=99)
        code, out, err = self.timed(p)
        self.assertEqual(code, 2, out + err)
        self.assertIn("Not a readable zip archive", json.loads(out)["message"])

    def test_unexpected_exception_is_one_line_and_exit_3(self):
        module = load_module()
        p = self.zip(CLEAN)
        for args in ([p, "--json"], [p]):
            with self.subTest(args=args[1:]):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(module, "run", side_effect=ValueError("fixture boom")):
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = module.main(args)
                self.assertEqual(code, 3)
                text = out.getvalue() + err.getvalue()
                self.assertNotIn("Traceback", text)
                self.assertEqual(len(text.strip().splitlines()), 1, text)
                if "--json" in args:
                    self.assertTrue(json.loads(out.getvalue())["error"])

    def test_help_states_exit_codes(self):
        code, out, err = run_cli("--help")
        self.assertEqual(code, 0)
        for line in ("0", "1", "2", "3"):
            self.assertRegex(out, r"(?m)^\s*%s\b" % line)
        doc = load_module().__doc__
        for word in ("Exit codes", "WOULD BE REJECTED"):
            self.assertIn(word, doc)

    # 4. Deep paths finish quickly with bounded output.
    def test_deep_path(self):
        p = self.zip(CLEAN, extra=[(zipfile.ZipInfo("a/" * 32000 + "x.js"), "x")])
        code, out, err = self.timed(p)
        self.assertEqual(code, 1, out[:2000] + err)
        rules, data = self.rules(out)
        self.assertEqual(rules, ["Path length"])
        self.assertLess(len(out), 20000)

    # 5. Empty comments per the HTML Standard, on every Python.
    def test_abrupt_empty_comments_do_not_hide_script(self):
        for form in ("<!-->", "<!--->"):
            with self.subTest(form=form):
                files = dict(CLEAN)
                files["index.html"] = page(form + "<script>alert(1)</script><!-- -->")
                code, out, err = self.timed(self.zip(files))
                self.assertEqual(code, 1, out + err)
                self.assertEqual(self.rules(out)[0], ["No inline <script>"])

    def test_parser_differences_between_python_versions(self):
        # Each of these got a different verdict on Python 3.8 and 3.9 than on
        # 3.10 and later before the parser applied the HTML Standard itself.
        fail = (
            "<!-- x --!><script>alert(1)</script><!-- -->",
            '<script src="./main.js"></script x><script>alert(1)</script>',
            '<script src="./main.js"></script/><script>alert(1)</script>',
            '<style></style x="y>"><script>alert(1)</script>',
        )
        hidden = (
            "<!---!><script>alert(1)</script><!-- -->",
            "<title><script>alert(1)</script></title>",
            "<textarea><script>alert(1)</script></textarea>",
            "<xmp><script>alert(1)</script></xmp>",
            "<iframe><script>alert(1)</script></iframe>",
            "<noembed><script>alert(1)</script></noembed>",
            "<noframes><script>alert(1)</script></noframes>",
            "<plaintext></plaintext><script>alert(1)</script>",
        )
        for x, expect in [(x, 1) for x in fail] + [(x, 0) for x in hidden]:
            with self.subTest(x=x[:24]):
                files = dict(CLEAN)
                files["index.html"] = page(x)
                code, out, err = self.timed(self.zip(files))
                self.assertEqual(code, expect, out + err)
                if expect:
                    self.assertEqual(self.rules(out)[0], ["No inline <script>"])

    # 6. URL stripping per the URL Standard.
    def test_c0_control_before_url_is_stripped(self):
        for x, rule in (
            ('<a href="\x01javascript:alert(1)">t</a>', "No javascript: URLs"),
            ('<script src="\x01https://cdn.example.com/x.js"></script>', "No <script src> off the build"),
        ):
            with self.subTest(rule=rule):
                files = dict(CLEAN)
                files["index.html"] = page(x)
                code, out, err = self.timed(self.zip(files))
                self.assertEqual(code, 1, out + err)
                self.assertEqual(self.rules(out)[0], [rule])

    def test_no_break_space_before_url_is_not_stripped(self):
        files = dict(CLEAN)
        files["index.html"] = page('<a href=" javascript:x()">t</a>')
        code, out, err = self.timed(self.zip(files))
        self.assertEqual(code, 0, out + err)

    # 7. ".." that stays inside the archive is a warning.
    def test_dotdot_inside_archive_warns(self):
        p = self.zip(CLEAN, extra=[(zipfile.ZipInfo("a/b/../c.js"), "x")])
        code, out, err = self.timed(p)
        self.assertEqual(code, 0, out + err)
        data = json.loads(out)
        hits = [w for w in data["warnings"] if w["rule"] == "A .. component inside the archive"]
        self.assertEqual(len(hits), 1, json.dumps(data["warnings"], indent=2))
        self.assertIn("stays inside the archive", hits[0]["why"])

    def test_dotdot_climbing_out_still_fails(self):
        for name in ("../x.js", "a/../../x.js"):
            with self.subTest(name=name):
                p = self.zip(CLEAN, name="d.zip", extra=[(zipfile.ZipInfo(name), "x")])
                code, out, err = self.timed(p)
                self.assertEqual(code, 1, out + err)
                self.assertEqual(self.rules(out)[0], ["No paths climbing out with .."])

    # 8. A hard link in a folder is a warning; a symlink still fails.
    def test_hard_link_in_folder_warns(self):
        d = self.folder(CLEAN)
        os.link(os.path.join(d, "main.js"), os.path.join(d, "fixture-hard.js"))
        code, out, err = self.timed(d)
        self.assertEqual(code, 0, out + err)
        self.assertIn("Hard link in the folder", [w["rule"] for w in json.loads(out)["warnings"]])

    # 9. A zip with no index.html anywhere is rejected, not refused.
    def test_zip_without_index_is_rejected(self):
        p = self.zip({"main.js": "console.log('fixture no index');\n"})
        code, out, err = self.timed(p)
        self.assertEqual(code, 1, out + err)
        self.assertEqual(self.rules(out)[0], ["index.html at the archive root"])
        code, out, err = run_cli(p)
        self.assertEqual(out.splitlines()[0], FAIL)

    # 10a. The real ratio, to one decimal.
    def test_ratio_has_one_decimal(self):
        files = dict(CLEAN)
        files["fixture-empty.bin"] = b"\x00" * (2 * 1024 * 1024)
        code, out, err = self.timed(self.zip(files))
        why = [f["why"] for f in json.loads(out)["findings"] if f["rule"] == "No file compressed beyond 200:1"][0]
        self.assertRegex(why, r"about \d+\.\d:1")

    # 10b. Unclosed RCDATA and raw-text elements are a warning naming the element.
    def test_unclosed_text_elements_warn(self):
        for name, html in (
            ("title", "<!doctype html><html><head><title></head><body></body></html>\n"),
            ("textarea", page("<textarea>")),
            ("style", page("<style>")),
        ):
            with self.subTest(name=name):
                files = dict(CLEAN)
                files["index.html"] = html
                code, out, err = self.timed(self.zip(files, name=name + ".zip"))
                data = json.loads(out)
                self.assertEqual(code, 0, out + err)
                hits = [w for w in data["warnings"] if w["rule"] == "Unclosed <%s>" % name]
                self.assertEqual(len(hits), 1, json.dumps(data["warnings"], indent=2))

    # 10c. Names that only start with "on" get no warning at all.
    def test_on_words_get_no_warning(self):
        for x in ("<div once only onboarding>t</div>", '<div onfoo="x()">t</div>'):
            with self.subTest(x=x[:12]):
                files = dict(CLEAN)
                files["index.html"] = page(x)
                for path in (self.folder(files, name="f%d" % len(x)), self.zip(files, name="z%d.zip" % len(x))):
                    code, out, err = self.timed(path)
                    data = json.loads(out)
                    self.assertEqual(code, 0, out + err)
                    self.assertEqual(data["warnings"], [])

    # 11. <base href> that leaves the build.
    def test_base_href_off_build_warns(self):
        for href in ("https://cdn.example.com/", "//cdn.example.com/", "/", "../"):
            with self.subTest(href=href):
                files = dict(CLEAN)
                files["index.html"] = page('<base href="%s">' % href)
                code, out, err = self.timed(self.zip(files, name="b.zip"))
                self.assertEqual(code, 0, out + err)
                self.assertIn("<base href> outside the build", [w["rule"] for w in json.loads(out)["warnings"]])

    def test_base_href_inside_build_passes(self):
        files = dict(CLEAN)
        files["index.html"] = page('<base href="./">')
        code, out, err = self.timed(self.zip(files))
        self.assertEqual(code, 0, out + err)
        self.assertEqual(json.loads(out)["warnings"], [])

    # 12. What this parser cannot see.
    def test_not_checked_names_parser_blind_spots(self):
        code, out, err = self.timed(self.zip(CLEAN))
        text = " ".join(json.loads(out)["not_checked"])
        for words in ("CDATA marker", "<svg> or <math>", "<!--<script>"):
            self.assertIn(words, text)


class OutputSafety(unittest.TestCase):
    def test_no_output_line_contains_fixture_content(self):
        """Run every Rejections and LeftOut test, then look for fixture lines in their output."""
        outputs, fixtures = [], []
        loader = unittest.TestLoader()
        for cls in (CleanBuild, Rejections, LeftOut):
            for name in loader.getTestCaseNames(cls):
                case = cls(name)
                case.setUp()
                try:
                    getattr(case, name)()
                finally:
                    outputs.extend(case.outputs)
                    fixtures.extend(case.fixture_files)
                    case.tearDown()
        content_lines = set()
        for files in fixtures:
            for content in files.values():
                if isinstance(content, bytes):
                    continue
                for line in content.splitlines():
                    if len(line.strip()) >= 6:
                        content_lines.add(line.strip())
        self.assertTrue(content_lines)
        self.assertTrue(outputs)
        for out in outputs:
            for out_line in out.splitlines():
                for line in content_lines:
                    self.assertNotIn(line, out_line)

    def test_forbidden_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_tree(tmp, CLEAN)
            for args in ((), ("--json",)):
                _, out, _ = run_cli(tmp, *args)
                for word in ("approved", "compliant", "will pass upload"):
                    self.assertNotIn(word, out.lower())


class Constants(unittest.TestCase):
    SOURCES = {"SKILL.md": SKILL_MD, "references/remote-config-and-manifest.md": MANIFEST_MD}

    @staticmethod
    def rendering(name, value):
        for suffix, fmt in (("_GIB", "%d GiB"), ("_MIB", "%d MiB"), ("_KIB", "%d KiB"), ("_RATIO", "%d:1")):
            if name.endswith(suffix):
                return [fmt % value]
        return ["{:,}".format(value), str(value)]

    def test_every_limit_constant_matches_its_document(self):
        """Every MAX_ and MIN_ constant quotes a sentence that is in the docs and holds its value.

        All problems are collected and reported together, not just the first.
        """
        with open(SCRIPT, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        docs = {}
        for key, path in self.SOURCES.items():
            with open(path, encoding="utf-8") as fh:
                docs[key] = " ".join(fh.read().split())
        found = {}
        problems = []
        for i, line in enumerate(lines):
            m = re.match(r"((?:MANIFEST_)?M(?:AX|IN)_[A-Z_]+) = (\d+)$", line)
            if not m:
                continue
            name, value = m.group(1), int(m.group(2))
            c = re.match(r'# (SKILL\.md|references/remote-config-and-manifest\.md): "(.*)"$', lines[i - 1])
            if c is None:
                problems.append("%s has no quoted source comment" % name)
                continue
            source, quote = c.group(1), c.group(2)
            if name.startswith("MAX_") and source != "SKILL.md":
                problems.append("%s should quote SKILL.md, not %s" % (name, source))
            if " ".join(quote.split()) not in docs[source]:
                problems.append("%s: quote not found in %s: %r" % (name, source, quote))
            hits = [r for r in self.rendering(name, value) if re.search(r"(?<![\d,.])%s(?!,?\d)" % re.escape(r), quote)]
            if not hits:
                problems.append("%s = %d does not appear in its quote" % (name, value))
            found[name] = value
        self.assertEqual(problems, [], "\n".join(problems))
        self.assertGreaterEqual(len([n for n in found if n.startswith("MAX_")]), 8)

    def test_no_em_dashes(self):
        for path in (SCRIPT, __file__, SKILL_MD):
            with open(path, encoding="utf-8") as fh:
                self.assertNotIn(chr(0x2014), fh.read(), path)


if __name__ == "__main__":
    unittest.main()
