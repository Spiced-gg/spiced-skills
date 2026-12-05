#!/usr/bin/env python3
"""Check a spiced.gg web build against the documented upload rules.

Usage: python3 check_build.py <folder-or-zip> [--json] [--force]

Reads files only. Writes, moves and deletes nothing, follows no symlinks, opens
no network connection and never prints file contents. The platform's own checks
at upload are what count.

Standard library only, Python 3.8 or later.
"""

import argparse
import json
import os
import posixpath
import re
import stat
import sys
import unicodedata
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote

# The commit of Spiced-gg/spiced-skills the rules below were read from.
RULES_SOURCE = "Spiced-gg/spiced-skills@4ef129c4c635c8dd46d916cfd1947aa25a313434"

# ---------------------------------------------------------------------------
# Limits. Each comment quotes the sentence the value comes from.
# ---------------------------------------------------------------------------

# SKILL.md: "The uploaded zip may be up to 1 GiB (1,073,741,824 bytes)."
MAX_ZIP_GIB = 1
# SKILL.md: "At most 10,000 entries in the archive. Every entry counts: folders, and files that are left out of the build."
MAX_ENTRIES = 10000
# SKILL.md: "At most 2 GiB unpacked in total."
MAX_UNPACKED_GIB = 2
# SKILL.md: "At most 1024 MiB for any single file."
MAX_FILE_MIB = 1024
# SKILL.md: "At most 8 MiB for any HTML file."
MAX_HTML_MIB = 8
# SKILL.md: "No file compressed beyond 200:1, which a large mostly-empty engine data file can reach."
MAX_COMPRESSION_RATIO = 200
# SKILL.md: "A path over 1,024 characters, a single name over 255, or a name with a control character."
MAX_PATH_CHARS = 1024
# SKILL.md: "A path over 1,024 characters, a single name over 255, or a name with a control character."
MAX_NAME_CHARS = 255

# references/remote-config-and-manifest.md: "A `platform.json` at the archive root, up to 16 KiB (16,384 bytes), can declare:"
MANIFEST_MAX_KIB = 16
# references/remote-config-and-manifest.md: "The engine you built with, up to 40 characters."
MANIFEST_MAX_ENGINE_CHARS = 40
# references/remote-config-and-manifest.md: "A display name you would prefer, up to 200 characters."
MANIFEST_MAX_NAME_CHARS = 200
# references/remote-config-and-manifest.md: "Whole number from 1 to 7680."
MANIFEST_MAX_MIN_WIDTH = 7680
# references/remote-config-and-manifest.md: "Whole number from 1 to 4320."
MANIFEST_MAX_MIN_HEIGHT = 4320
# references/remote-config-and-manifest.md: "Whole number from 1 to 7680."
MANIFEST_MIN_VIEWPORT = 1
# references/remote-config-and-manifest.md: "Up to 64 settings, with names of 1 to 64 characters."
MANIFEST_MAX_CONFIG_SETTINGS = 64
# references/remote-config-and-manifest.md: "Up to 64 settings, with names of 1 to 64 characters."
MANIFEST_MAX_CONFIG_NAME_CHARS = 64

# Byte values. Every documented size is a binary unit (GiB, MiB, KiB).
_KIB = 1024
_MIB = 1024 * 1024
_GIB = 1024 * 1024 * 1024
_ZIP_BYTES = MAX_ZIP_GIB * _GIB
_UNPACKED_BYTES = MAX_UNPACKED_GIB * _GIB
_FILE_BYTES = MAX_FILE_MIB * _MIB
_HTML_BYTES = MAX_HTML_MIB * _MIB
_MANIFEST_BYTES = MANIFEST_MAX_KIB * _KIB

# Safety caps, not documented limits: stop walking a folder shortly after the
# entry limit.
WALK_FILE_CAP = MAX_ENTRIES + 100
WALK_ENTRY_CAP = MAX_ENTRIES * 5
# Bytes read from a JS or CSS file when looking for references to left-out files.
TEXT_READ_CAP = _HTML_BYTES

# SKILL.md, "File types": "Only files with one of these extensions are served:"
SERVED_EXTENSIONS = frozenset(
    """
    html htm js mjs wasm data symbols mem
    css json txt xml md toml png jpg
    jpeg webp gif avif ico cur mp3 ogg
    wav webm mp4 m4a woff woff2 ttf otf
    pck unityweb bundle bin atlas glb gltf
    """.split()
)
# SKILL.md: "Archives inside the archive (...) are left out the same way and never unpacked."
ARCHIVE_EXTENSIONS = frozenset("zip gz tgz tar bz2 xz 7z rar jar war apk".split())
# SKILL.md: "Common leftovers are left out without being listed: ..."
SILENT_LEFTOVER_NAMES = frozenset([".DS_Store", "Thumbs.db", "desktop.ini", "_headers", "_redirects"])
SILENT_LEFTOVER_SUFFIX = ".import"
SILENT_LEFTOVER_DIR = "__MACOSX"

# references/remote-config-and-manifest.md, the platform.json key table.
MANIFEST_KEYS = frozenset(
    ["engine", "name", "min_width", "min_height", "requires_cross_origin_isolation", "config"]
)
# references/remote-config-and-manifest.md: "Older templates carry keys that are
# no longer read: `connect`, `entry`. Each is rejected by name: put `index.html`
# at the archive root, and list backend origins on the listing's edit page."
MANIFEST_RETIRED_KEYS = frozenset(["connect", "entry"])
MANIFEST_RETIRED_FIX = "Remove it: put index.html at the archive root, and list backend origins on the listing's edit page."

WINDOWS_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + ["COM%d" % i for i in range(1, 10)]
    + ["LPT%d" % i for i in range(1, 10)]
)

HTML_EXTENSIONS = frozenset(["html", "htm"])
REFERENCE_SCAN_EXTENSIONS = frozenset(["html", "htm", "js", "mjs", "css"])

# HTML Standard: JavaScript MIME type essences, plus "module". An empty or
# missing type also means classic script.
JS_MIME_TYPES = frozenset(
    [
        "", "module",
        "application/ecmascript", "application/javascript", "application/x-ecmascript",
        "application/x-javascript", "text/ecmascript", "text/javascript",
        "text/javascript1.0", "text/javascript1.1", "text/javascript1.2",
        "text/javascript1.3", "text/javascript1.4", "text/javascript1.5",
        "text/jscript", "text/livescript", "text/x-ecmascript", "text/x-javascript",
    ]
)
DATA_BLOCK_TYPE = "application/json"

# SKILL.md: "A `javascript:` URL is refused in `href`, `xlink:href`, `action`,
# `formaction` on any element, and in the `src` or `data` of `<iframe>`,
# `<frame>`, `<embed>`, `<object>`."
JS_URL_ATTRS_ANY_ELEMENT = frozenset(["href", "xlink:href", "action", "formaction"])
JS_URL_ELEMENT_ATTRS = frozenset(
    (tag, attr) for tag in ("iframe", "frame", "embed", "object") for attr in ("src", "data")
)
# Not named by the documentation: a javascript: URL here is only a warning.
JS_URL_ATTRS_OTHER = frozenset(["src", "data", "poster", "background", "cite"])

# SKILL.md: "Every `<iframe>` and `<frame>` loads a page from the build by
# relative path; a frame onto another site never loads"
FRAME_TAGS = frozenset(["iframe", "frame"])

# SKILL.md, "Every script must be a FILE in the build": "Event-handler
# attributes are matched by exact name, on any element. An attribute that only
# starts with `on` (`once`, `only`, `onboarding`) is fine. These are the names
# refused:" The list below is that block, copied as published. A test checks
# the two are equal.
EVENT_HANDLER_ATTRS = frozenset(
    """
    onabort onafterprint onanimationcancel onanimationend onanimationiteration
    onanimationstart onauxclick onbeforeinput onbeforematch onbeforeprint
    onbeforetoggle onbeforeunload onblur oncancel oncanplay
    oncanplaythrough onchange onclick onclose oncontextlost
    oncontextmenu oncontextrestored oncopy oncuechange oncut
    ondblclick ondrag ondragend ondragenter ondragleave
    ondragover ondragstart ondrop ondurationchange onemptied
    onended onerror onfocus onformdata onfullscreenchange
    onfullscreenerror ongotpointercapture onhashchange oninput oninvalid
    onkeydown onkeypress onkeyup onlanguagechange onload
    onloadeddata onloadedmetadata onloadstart onlostpointercapture onmessage
    onmessageerror onmousedown onmouseenter onmouseleave onmousemove
    onmouseout onmouseover onmouseup onoffline ononline
    onpagehide onpageshow onpaste onpause onplay
    onplaying onpointercancel onpointerdown onpointerenter onpointerleave
    onpointermove onpointerout onpointerover onpointerup onpopstate
    onprogress onratechange onrejectionhandled onreset onresize
    onscroll onscrollend onsecuritypolicyviolation onseeked onseeking
    onselect onselectionchange onselectstart onslotchange onstalled
    onstorage onsubmit onsuspend ontimeupdate ontoggle
    ontouchcancel ontouchend ontouchmove ontouchstart ontransitioncancel
    ontransitionend ontransitionrun ontransitionstart onunhandledrejection onunload
    onvolumechange onwaiting onwheel
    """.split()
)

VERDICT_PASS = "PASSES the documented rules"
VERDICT_FAIL = "WOULD BE REJECTED"
UPLOAD_URL = "https://spiced.gg/developers/upload"
FOOTER = (
    "The platform's own checks at upload are what count, and uploading on spiced.gg "
    "asks you to confirm the build complies with the developer documentation."
)
NOT_CHECKED_ALWAYS = [
    "Ads from a third-party ad network.",
    "Links to a store or payment page elsewhere (another store, a checkout or a donation page).",
    "Card-details fields.",
    "Crypto miners.",
    "Whether anything in the build assumes a signed-in player.",
    "Parse problems html.parser cannot report reliably, beyond unterminated comments, tags, script elements, CDATA sections and declarations.",
    "Whether content before <head> in the entry document starts a <body> without a <body> tag (only an explicit <body> tag before <head> is checked).",
    "Script, handlers or HTML your code creates at runtime (for example through innerHTML).",
]
EXIT_PASS, EXIT_FAIL, EXIT_REFUSED = 0, 1, 2
LIST_LIMIT = 50


class Refused(Exception):
    """The script will not check this path."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def safe(text, limit=200):
    """Make a path or name safe to print: escape anything unprintable, truncate."""
    out = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch.isprintable():
            out.append(ch)
        else:
            out.append("\\u%04x" % ord(ch))
    result = "".join(out)
    if len(result) > limit:
        result = result[:limit] + "... (%d characters)" % len(text)
    return result


def safe_name(name):
    """An attribute or key name: keep it only when it is a plain identifier."""
    if re.fullmatch(r"[A-Za-z0-9_:.\-]{1,64}", name or ""):
        return name
    return "(a name with unusual characters)"


def human(n):
    for unit, size in (("GiB", _GIB), ("MiB", _MIB), ("KiB", _KIB)):
        if n >= size:
            return "%.1f %s" % (n / size, unit)
    return "%d bytes" % n


def extension(name):
    base = name.rsplit("/", 1)[-1]
    root, ext = os.path.splitext(base)
    return ext[1:] if ext else ""


def resolve(raw):
    """The path an entry resolves to: no empty or '.' components, no trailing slash."""
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    return "/".join(parts)


def is_silent_leftover(path):
    parts = path.split("/")
    base = parts[-1]
    return (
        parts[0] == SILENT_LEFTOVER_DIR
        or base in SILENT_LEFTOVER_NAMES
        or base.endswith(SILENT_LEFTOVER_SUFFIX)
    )


def classify_url(value):
    """Classify a URL by kind only. Returns None for a relative path."""
    s = re.sub(r"[\t\n\r]", "", value.strip()).lower()
    if s.startswith(("//", "\\\\", "/\\", "\\/")):
        return "a protocol-relative // URL"
    m = re.match(r"([a-z][a-z0-9+.\-]*):", s)
    if m:
        scheme = m.group(1)
        if scheme == "data":
            return "a data: URL"
        if scheme == "blob":
            return "a blob: URL"
        if scheme == "javascript":
            return "a javascript: URL"
        if scheme in ("http", "https"):
            return "an absolute URL"
        return "a URL with a scheme"
    if s.startswith(("/", "\\")):
        return "a root-absolute path"
    return None


def resolve_relative(html_path, value):
    """Resolve a relative URL against an HTML file. Returns (path, escapes)."""
    v = value.strip().replace("\\", "/")
    v = re.split(r"[?#]", v, maxsplit=1)[0]
    v = unquote(v)
    base = posixpath.dirname(html_path)
    joined = posixpath.normpath(posixpath.join(base, v)) if v else html_path
    escapes = joined == ".." or joined.startswith("../")
    return joined, escapes


# ---------------------------------------------------------------------------
# Reading the build: a folder or a zip, as a list of entries
# ---------------------------------------------------------------------------


class Entry(object):
    __slots__ = ("raw", "path", "kind", "size", "csize", "hardlink", "encrypted", "_info")

    def __init__(self, raw, kind, size=0, csize=None, hardlink=False, encrypted=False, info=None):
        self.raw = raw
        self.path = resolve(raw)
        self.kind = kind  # file, dir, symlink, other
        self.size = size
        self.csize = csize
        self.hardlink = hardlink
        self.encrypted = encrypted
        self._info = info


class FolderSource(object):
    is_zip = False

    def __init__(self, root):
        self.root = root
        self.zip_size = None

    def top_level_marker(self):
        for marker in (".git", ".env"):
            try:
                os.lstat(os.path.join(self.root, marker))
                return marker
            except OSError:
                pass
        return None

    def walk(self, report):
        entries = []
        files = 0
        stack = [""]
        while stack:
            rel = stack.pop()
            full = os.path.join(self.root, rel) if rel else self.root
            try:
                listing = sorted(os.scandir(full), key=lambda d: d.name, reverse=True)
            except OSError:
                report.warn("Unreadable folder", rel or ".", "The folder could not be listed, so nothing inside it was checked.", "Check its permissions and run again.")
                continue
            for de in listing:
                relp = de.name if not rel else rel + "/" + de.name
                try:
                    st = de.stat(follow_symlinks=False)
                except OSError:
                    report.warn("Unreadable entry", relp, "The entry could not be read.", "Check its permissions and run again.")
                    continue
                if stat.S_ISLNK(st.st_mode):
                    entries.append(Entry(relp, "symlink"))
                elif stat.S_ISDIR(st.st_mode):
                    entries.append(Entry(relp, "dir"))
                    stack.append(relp)
                elif stat.S_ISREG(st.st_mode):
                    entries.append(Entry(relp, "file", st.st_size, hardlink=st.st_nlink > 1))
                    files += 1
                else:
                    entries.append(Entry(relp, "other"))
                if files > WALK_FILE_CAP or len(entries) > WALK_ENTRY_CAP:
                    return entries, True
        return entries, False

    def read(self, entry, cap):
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(os.path.join(self.root, entry.raw), flags)
        with os.fdopen(fd, "rb") as fh:
            return fh.read(cap)


class ZipSource(object):
    is_zip = True

    def __init__(self, path):
        try:
            self.zf = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as exc:
            raise Refused("Not a readable zip archive (%s)." % type(exc).__name__)
        self.zip_size = os.path.getsize(path)
        # Every entry in the central directory: files, folders, links, left-out files.
        self.entry_count = len(self.zf.infolist())

    def top_level_marker(self):
        for info in self.zf.infolist():
            path = resolve(info.filename)
            if path == ".env":
                return ".env"
            if path == ".git" or path.startswith(".git/"):
                return ".git"
        return None

    def walk(self, report):
        entries = []
        files = 0
        for info in self.zf.infolist():
            mode = info.external_attr >> 16
            encrypted = bool(info.flag_bits & 0x1)
            if mode and stat.S_ISLNK(mode):
                entries.append(Entry(info.filename, "symlink", info.file_size, info.compress_size, info=info))
            elif info.filename.endswith("/"):
                entries.append(Entry(info.filename, "dir", info=info))
            else:
                entries.append(Entry(info.filename, "file", info.file_size, info.compress_size, encrypted=encrypted, info=info))
                files += 1
            if files > WALK_FILE_CAP or len(entries) > WALK_ENTRY_CAP:
                return entries, True
        return entries, False

    def read(self, entry, cap):
        with self.zf.open(entry._info) as fh:
            return fh.read(cap)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


class Report(object):
    def __init__(self):
        self.findings = []
        self.warnings = []
        self.left_out = []
        self.not_checked = list(NOT_CHECKED_ALWAYS)
        self.stats = {}

    @staticmethod
    def _item(rule, path, why, fix):
        return {"rule": rule, "path": safe(path) if path else "", "why": why, "fix": fix}

    def fail(self, rule, path, why, fix):
        self.findings.append(self._item(rule, path, why, fix))

    def warn(self, rule, path, why, fix):
        self.warnings.append(self._item(rule, path, why, fix))

    def leave_out(self, path, reason):
        self.left_out.append({"path": safe(path), "reason": reason})


# ---------------------------------------------------------------------------
# HTML scanning
# ---------------------------------------------------------------------------


class BuildHTMLParser(HTMLParser):
    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.head_count = 0
        self.body_before_head = False
        self.inline_scripts = 0
        self.unclear_scripts = 0
        self.src_with_body = 0
        self.script_srcs = []
        self.frames = []
        self.event_attrs = []
        self.event_lookalikes = []
        self.js_urls = []
        self.js_urls_other = []
        self._in_src_script = False

    def handle_starttag(self, tag, attrs):
        first = {}
        for name, value in attrs:
            first.setdefault(name, value)
            if name in EVENT_HANDLER_ATTRS:
                self.event_attrs.append((tag, name))
            elif re.fullmatch(r"on[a-z][a-z0-9_\-]*", name):
                self.event_lookalikes.append((tag, name))
            if value and classify_url(value) == "a javascript: URL":
                if name in JS_URL_ATTRS_ANY_ELEMENT or (tag, name) in JS_URL_ELEMENT_ATTRS:
                    self.js_urls.append((tag, name))
                elif name in JS_URL_ATTRS_OTHER:
                    self.js_urls_other.append((tag, name))
        if tag == "head":
            self.head_count += 1
        elif tag == "body":
            if self.head_count == 0:
                self.body_before_head = True
        elif tag == "script":
            self._in_src_script = False
            if "src" in first:
                self.script_srcs.append(first.get("src") or "")
                self._in_src_script = True
            else:
                kind = (first.get("type") or "").split(";", 1)[0].strip().lower()
                if kind in JS_MIME_TYPES:
                    self.inline_scripts += 1
                elif kind != DATA_BLOCK_TYPE:
                    self.unclear_scripts += 1
        elif tag in FRAME_TAGS:
            self.frames.append((tag, first.get("src"), "srcdoc" in first))

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_src_script = False

    def handle_data(self, data):
        if self._in_src_script and data.strip():
            self.src_with_body += 1
            self._in_src_script = False

    def unterminated(self):
        """What is left open at the end of input, or None.

        SKILL.md: "An unterminated comment, tag, script element, CDATA section
        or declaration (`<!...`, `<?...`) is refused rather than guessed at."
        Without close(), html.parser keeps an unfinished construct in rawdata,
        the same way on Python 3.8 and 3.15 (the oldest supported and the
        newest checked).
        """
        if getattr(self, "cdata_elem", None) == "script":
            return "script element"
        rest = self.rawdata
        if rest.startswith("<!--"):
            return "comment"
        if rest.startswith("<![CDATA["):
            return "CDATA section"
        if rest.startswith(("<!", "<?")):
            return "declaration"
        if re.match(r"</?[A-Za-z]", rest):
            return "tag"
        return None


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8", "replace")


def scan_html(source, entry, is_entry, files_by_path, report):
    try:
        text = decode(source.read(entry, _HTML_BYTES))
    except Exception as exc:  # noqa: BLE001 - any read failure is reported, not raised
        report.warn("Unreadable HTML", entry.path, "The file could not be read (%s), so its scripts and attributes were not checked." % type(exc).__name__, "Check it and run again.")
        return None
    p = BuildHTMLParser()
    p.feed(text)
    path = entry.path

    if is_entry:
        if p.head_count != 1:
            report.fail(
                "Entry document must contain exactly one <head>",
                path,
                "Found %d <head> element%s; the SDK is injected into it." % (p.head_count, "" if p.head_count == 1 else "s"),
                "Give index.html exactly one <head>...</head> element.",
            )
        elif p.body_before_head:
            # SKILL.md: "the document must contain exactly one `<head>` element, before any `<body>`"
            report.fail(
                "Entry document <head> must come before <body>",
                path,
                "A <body> tag comes before the <head> element; the SDK is injected into the <head>.",
                "Move the <head>...</head> element above <body>.",
            )
        left_open = p.unterminated()
        if left_open:
            report.fail(
                "Entry document must parse unambiguously",
                path,
                "An unterminated %s runs to the end of the file; the platform refuses this rather than guess." % left_open,
                "Close the %s." % left_open,
            )
    if p.inline_scripts:
        report.fail(
            "No inline <script>",
            path,
            "%d inline <script> block%s; the policy has no 'unsafe-inline', so it never runs and the upload is refused." % (p.inline_scripts, "" if p.inline_scripts == 1 else "s"),
            'Move the code into a .js file in the build and load it with <script src="./main.js">.',
        )
    if p.unclear_scripts:
        report.warn(
            "Inline <script> with another type",
            path,
            "%d inline <script> with a type other than application/json; the documentation names only application/json data blocks as allowed." % p.unclear_scripts,
            "Use type=\"application/json\" for data, or move it to a file.",
        )
    if p.src_with_body:
        report.warn(
            "<script src> with a body",
            path,
            "A <script> has both src and inline content; the documentation does not say how this is treated.",
            "Remove the inline content.",
        )
    for tag, name in p.event_attrs:
        report.fail(
            "No event-handler attributes",
            path,
            "<%s> has an %s attribute; script in an attribute is refused." % (safe_name(tag), safe_name(name)),
            "Attach the handler from a .js file with addEventListener.",
        )
    for tag, name in p.event_lookalikes:
        report.warn(
            "Attribute that looks like an event handler",
            path,
            "<%s> has an %s attribute; the name starts with on but is not on the documentation's list of refused names, so it does not get the upload refused. If it is meant as a handler, the policy will not run it." % (safe_name(tag), safe_name(name)),
            "If it is meant as a handler, attach the behaviour from a .js file with addEventListener.",
        )
    for tag, name in p.js_urls:
        report.fail(
            "No javascript: URLs",
            path,
            "<%s %s> is a javascript: URL; it is inline script to the policy, and the documentation lists this attribute as refused." % (safe_name(tag), safe_name(name)),
            "Use a real link or button and attach behaviour from a .js file.",
        )
    for tag, name in p.js_urls_other:
        report.warn(
            "javascript: URL in another attribute",
            path,
            "<%s %s> is a javascript: URL; the policy blocks it, though the documentation does not list this attribute on this element as refused." % (safe_name(tag), safe_name(name)),
            "Remove it and do the work from a .js file.",
        )
    for src in p.script_srcs:
        if not src.strip():
            continue
        kind = classify_url(src)
        if kind in ("a protocol-relative // URL", "a data: URL", "a blob: URL", "an absolute URL", "a URL with a scheme", "a javascript: URL"):
            report.fail(
                "No <script src> off the build",
                path,
                "A <script src> is %s; only the build's own files are allowed." % kind,
                "Copy the script into the build and load it by relative path.",
            )
        elif kind == "a root-absolute path":
            report.warn(
                "<script src> with a root-absolute path",
                path,
                "A <script src> starts with /; the documentation does not say where the build is served from, so it may not point into the build.",
                'Use a relative path such as "./main.js".',
            )
        else:
            target, escapes = resolve_relative(path, src)
            if escapes:
                report.warn("<script src> outside the build", path, "A <script src> climbs above the build root with ..", "Point it at a file inside the build.")
            elif target not in files_by_path:
                report.warn("<script src> not found", path, "A <script src> points at a file that is not in the build.", "Add the file or fix the path.")
    for tag, src, has_srcdoc in p.frames:
        if src is None or not src.strip():
            if has_srcdoc:
                report.warn("<%s> without a build page" % tag, path, "An <%s> uses srcdoc instead of loading a page from the build by relative path." % tag, "Put the page in the build and load it with a relative src.")
            continue
        kind = classify_url(src)
        why = None
        if kind:
            why = "A <%s> src is %s, not a relative path into the build." % (tag, kind)
        else:
            target, escapes = resolve_relative(path, src)
            if escapes:
                why = "A <%s> src climbs above the build root with .." % tag
            elif target not in files_by_path:
                why = "A <%s> src points at a file that is not in the build." % tag
        if why:
            report.warn(
                "<%s> must load a page from the build" % tag,
                path,
                why + " A frame onto another site never loads; the documentation does not say whether the upload is refused.",
                "Put the page in the build and load it by relative path.",
            )
    return p


# ---------------------------------------------------------------------------
# platform.json
# ---------------------------------------------------------------------------


def check_manifest(source, entry, report):
    rule = "platform.json uses only documented keys and shapes"
    if entry.size > _MANIFEST_BYTES:
        report.fail(rule, entry.path, "It is %d bytes, over %d KiB (%s bytes)." % (entry.size, MANIFEST_MAX_KIB, format(_MANIFEST_BYTES, ",")), "Trim it to the documented keys.")
        return
    # references/remote-config-and-manifest.md: "A `platform.json` of zero bytes is rejected too; leave the file out instead."
    if entry.size == 0:
        report.fail(rule, entry.path, "It is empty; a platform.json of zero bytes is rejected.", "Leave the file out instead.")
        return
    try:
        data = json.loads(source.read(entry, _MANIFEST_BYTES).decode("utf-8"))
    except Exception:  # noqa: BLE001 - any parse failure is a finding
        report.fail(rule, entry.path, "It is not valid UTF-8 JSON; a value in the wrong shape rejects the whole manifest.", "Make it a valid JSON object.")
        return
    if not isinstance(data, dict):
        report.fail(rule, entry.path, "The top level is not a JSON object.", "Make it a JSON object.")
        return
    for key in data:
        if key in MANIFEST_RETIRED_KEYS:
            report.fail(rule, entry.path, "Key %s is no longer read; older templates carry it, and it is rejected by name." % key, MANIFEST_RETIRED_FIX)
        elif key not in MANIFEST_KEYS:
            report.fail(rule, entry.path, "Unknown key %s; any key outside the documented list rejects the whole manifest." % safe_name(key), "Remove it. Allowed keys: %s." % ", ".join(sorted(MANIFEST_KEYS)))

    def bad(key, why):
        report.fail(rule, entry.path, "%s: %s" % (key, why), "Fix the value; a value in the wrong shape rejects the whole manifest.")

    for key, limit in (("engine", MANIFEST_MAX_ENGINE_CHARS), ("name", MANIFEST_MAX_NAME_CHARS)):
        if key in data:
            v = data[key]
            if not isinstance(v, str):
                bad(key, "must be a string.")
            elif len(v) > limit:
                bad(key, "is %d characters, over %d." % (len(v), limit))
    for key, limit in (("min_width", MANIFEST_MAX_MIN_WIDTH), ("min_height", MANIFEST_MAX_MIN_HEIGHT)):
        if key in data:
            v = data[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                bad(key, "must be a whole number.")
            elif isinstance(v, float) and not v.is_integer():
                bad(key, "must be a whole number.")
            elif not MANIFEST_MIN_VIEWPORT <= v <= limit:
                bad(key, "must be a whole number from %d to %d." % (MANIFEST_MIN_VIEWPORT, limit))
            elif isinstance(v, float):
                report.warn(rule, entry.path, "%s is written with a decimal point; the documentation does not say whether that counts as a whole number." % key, "Write it without a decimal point.")
    if "requires_cross_origin_isolation" in data and not isinstance(data["requires_cross_origin_isolation"], bool):
        bad("requires_cross_origin_isolation", "must be true or false.")
    if "config" in data:
        cfg = data["config"]
        if not isinstance(cfg, dict):
            bad("config", "must be an object of settings.")
        else:
            if len(cfg) > MANIFEST_MAX_CONFIG_SETTINGS:
                bad("config", "declares %d settings, over %d." % (len(cfg), MANIFEST_MAX_CONFIG_SETTINGS))
            for name in cfg:
                if not 1 <= len(name) <= MANIFEST_MAX_CONFIG_NAME_CHARS:
                    bad("config", "a setting name is %d characters; names must be 1 to %d." % (len(name), MANIFEST_MAX_CONFIG_NAME_CHARS))
            report.not_checked.append("The shape of each default value in platform.json config (the documentation does not define it).")


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


def check_paths(entries, report):
    """Structural rules on every entry, served or not."""
    seen = {}
    for e in entries:
        raw = e.raw
        if e.kind == "symlink":
            report.fail("No symlinks or hard links", raw, "This entry is a symlink; the script did not follow it.", "Replace it with a copy of the real file.")
        if e.hardlink:
            report.fail("No symlinks or hard links", raw, "This file is a hard link (it has more than one link).", "Replace it with an independent copy.")
        if e.kind == "other":
            report.warn("Not a regular file", raw, "This is a device, pipe or socket; the documentation does not cover it.", "Remove it from the build.")
        if raw.startswith(("/", "\\")) or re.match(r"[A-Za-z]:", raw):
            report.fail("No absolute paths", raw, "The entry has an absolute path.", "Zip from inside the build folder with relative paths.")
        parts = raw.split("/")
        if ".." in parts:
            report.fail("No paths climbing out with ..", raw, "The path contains a .. component.", "Zip from inside the build folder with relative paths.")
        elif ".." in re.split(r"[\\/]", raw):
            report.warn("Backslash .. in a path", raw, "The path contains ..\\; the documentation does not say whether backslash is a separator.", "Rename it.")
        key = e.path
        if key in seen and e.path:
            report.fail("No two entries resolving to the same path", raw, "This resolves to the same path as another entry (%s)." % safe(seen[key]), "Remove the duplicate.")
        else:
            seen[key] = raw

    files = set(e.path for e in entries if e.kind != "dir")
    dirs = set()
    for e in entries:
        parts = e.path.split("/")
        for i in range(1, len(parts) if e.kind != "dir" else len(parts) + 1):
            dirs.add("/".join(parts[:i]))
    for f in sorted(files & dirs):
        report.fail("No two entries resolving to the same path", f, "This is both a file and a folder.", "Rename one of them.")

    all_paths = set(p for p in files | dirs if p)
    for p in sorted(all_paths):
        name = p.rsplit("/", 1)[-1]
        if len(p) > MAX_PATH_CHARS:
            report.fail("Path length", p, "The path is %d characters, over %d." % (len(p), MAX_PATH_CHARS), "Shorten the folder or file names.")
        if len(name) > MAX_NAME_CHARS:
            report.fail("Name length", p, "A name is %d characters, over %d." % (len(name), MAX_NAME_CHARS), "Shorten the name.")
        if any(unicodedata.category(ch) == "Cc" for ch in name):
            report.fail("No control characters in names", p, "The name contains a control character.", "Rename it.")
        if name not in (".", "..") and name.endswith((" ", ".")):
            report.fail("No names ending in a space or a dot", p, "The name ends in a space or a dot.", "Rename it.")
        if name.split(".", 1)[0].rstrip(" ").upper() in WINDOWS_RESERVED:
            report.fail("No Windows reserved names", p, "The name is a Windows reserved name.", "Rename it, for example con.js to console.js.")

    groups = {}
    for p in all_paths:
        groups.setdefault(p.casefold(), []).append(p)
    for members in groups.values():
        if len(members) > 1 and len(set(posixpath.dirname(m) for m in members)) == 1:
            members.sort()
            report.fail(
                "No two paths differing only in case",
                members[0],
                "Differs only in case from %s; the origin is case-insensitive, so one would shadow the other." % ", ".join(safe(m) for m in members[1:]),
                "Rename one of them and update references.",
            )


def classify_served(entries, report):
    """Split files into served and left out. Returns (served, left_out)."""
    served, left = [], []
    for e in entries:
        if e.kind != "file":
            continue
        ext = extension(e.path)
        if is_silent_leftover(e.path):
            report.leave_out(e.path, "a common leftover, left out without being listed on the Builds page")
            left.append(e)
        elif ext.lower() in ARCHIVE_EXTENSIONS:
            report.leave_out(e.path, "an archive inside the archive, left out and never unpacked")
            left.append(e)
        elif ext.lower() in SERVED_EXTENSIONS:
            if ext != ext.lower():
                report.warn("Extension case", e.path, "The extension is not lower case; the documentation does not say whether matching ignores case.", "Rename it with a lower-case extension.")
            served.append(e)
        else:
            report.leave_out(e.path, "extension not on the served list" if ext else "no extension")
            left.append(e)
    return served, left


def check_entry_count(source, entries, truncated, report):
    """SKILL.md: "At most 10,000 entries in the archive. Every entry counts:
    folders, and files that are left out of the build." Returns the count."""
    rule = "At most %s entries" % format(MAX_ENTRIES, ",")
    fix = "Remove unused files and folders, including ones that are left out of the build."
    if source.is_zip:
        n = source.entry_count
        if n > MAX_ENTRIES:
            report.fail(rule, "", "The zip has %d entries, counting folders and left-out files." % n, fix)
        if truncated:
            report.not_checked.append("Entries after the first %d (the walk stopped there)." % len(entries))
        return n
    # A folder is not an archive yet: whether folders become entries depends on
    # the zip tool, so only the files alone are certain to count.
    n_files = sum(1 for e in entries if e.kind != "dir")
    n_dirs = len(entries) - n_files
    more = " at least" if truncated else ""
    if n_files > MAX_ENTRIES:
        report.fail(rule, "", "There are%s %d files, counting left-out ones, before any folder entries." % (more, n_files), fix)
    elif n_files + n_dirs > MAX_ENTRIES:
        report.warn(
            rule,
            "",
            "There are%s %d files and %d folders. The files alone are under the limit, but the zip goes over it if the zip tool writes an entry for each folder." % (more, n_files, n_dirs),
            "Remove unused files and folders, or run this on the zip you will upload to count its actual entries.",
        )
    if truncated:
        report.not_checked.append("Entries after the first %d (the walk stopped there)." % len(entries))
    return n_files + n_dirs


def check_limits(source, served, left, report):
    all_files = served + left
    n_served, n_all = len(served), len(all_files)

    t_served = sum(e.size for e in served)
    t_all = sum(e.size for e in all_files)
    rule = "At most %d GiB unpacked" % MAX_UNPACKED_GIB
    if t_served > _UNPACKED_BYTES:
        report.fail(rule, "", "Served files total %s." % human(t_served), "Compress textures and audio and remove unused assets.")
    elif t_all > _UNPACKED_BYTES:
        report.warn(rule, "", "%s counting left-out files, %s served; the documentation does not say whether left-out files count." % (human(t_all), human(t_served)), "Remove the left-out files.")

    served_ids = set(id(e) for e in served)
    for e in all_files:
        is_served = id(e) in served_ids
        if e.size > _FILE_BYTES:
            (report.fail if is_served else report.warn)(
                "At most %d MiB per file" % MAX_FILE_MIB, e.path, "The file is %s." % human(e.size) + ("" if is_served else " It is left out; the documentation does not say whether the limit still applies."), "Split or compress it.")
        if is_served and extension(e.path).lower() in HTML_EXTENSIONS and e.size > _HTML_BYTES:
            report.fail("At most %d MiB per HTML file" % MAX_HTML_MIB, e.path, "The file is %s; it was not scanned." % human(e.size), "Move inline data and code out into separate files.")
        if source.is_zip and e.size:
            ratio = (e.size / e.csize) if e.csize else float("inf")
            if ratio > MAX_COMPRESSION_RATIO:
                (report.fail if is_served else report.warn)(
                    "No file compressed beyond %d:1" % MAX_COMPRESSION_RATIO, e.path, "Compressed about %s:1." % ("inf" if e.csize == 0 else "%d" % ratio) + ("" if is_served else " It is left out; the documentation does not say whether the limit still applies."), "Trim the empty space from the file, or store it uncompressed.")

    if source.is_zip:
        z = source.zip_size
        rule = "Zip at most %d GiB" % MAX_ZIP_GIB
        if z > _ZIP_BYTES:
            report.fail(rule, "", "The zip is %d bytes, over %d GiB (%s bytes)." % (z, MAX_ZIP_GIB, format(_ZIP_BYTES, ",")), "Compress textures and audio and remove unused assets.")
    else:
        report.not_checked.append("Zipped size and per-file compression ratio: run this on the zip you will upload to check them.")
    return n_served, n_all, t_served, t_all


def check_entry_location(entries, files_by_path, report):
    """Find the entry document. Returns its Entry or None."""
    if "index.html" in files_by_path:
        return files_by_path["index.html"]
    tops = set(e.path.split("/", 1)[0] for e in entries if e.path and not is_silent_leftover(e.path))
    if len(tops) == 1:
        top = next(iter(tops))
        candidate = top + "/index.html"
        if candidate in files_by_path:
            report.fail(
                "index.html at the archive root",
                candidate,
                "index.html is inside a single wrapper folder (%s/), not at the root." % safe(top),
                "Zip the contents of %s/ from inside it, not the folder itself." % safe(top),
            )
            return files_by_path[candidate]
    others = sorted(p for p in files_by_path if p.rsplit("/", 1)[-1] == "index.html")
    report.fail(
        "index.html at the archive root",
        "",
        "There is no index.html at the root." + (" Found: %s." % ", ".join(safe(o) for o in others[:5]) if others else ""),
        "Zip from inside the build folder so index.html is at the top of the archive.",
    )
    return None


def scan_references(source, served, left, report):
    names = {}
    for e in left:
        if not is_silent_leftover(e.path):
            names.setdefault(e.path.rsplit("/", 1)[-1], e.path)
    if not names:
        return
    token = re.compile(r"[\w.\-]+\.[A-Za-z0-9]+")
    for e in served:
        if extension(e.path).lower() not in REFERENCE_SCAN_EXTENSIONS or e.encrypted:
            continue
        try:
            text = decode(source.read(e, TEXT_READ_CAP))
        except Exception:  # noqa: BLE001 - skip unreadable files here; HTML ones are reported elsewhere
            continue
        hits = sorted(set(t for t in token.findall(text) if t in names))
        for hit in hits:
            report.warn(
                "Reference to a left-out file",
                e.path,
                "Appears to reference %s by name, which is left out and would 404." % safe(names[hit]),
                "Convert it to a served type and update the reference.",
            )
    report.not_checked.append("References to left-out files beyond the first %d MiB of a JS, CSS or HTML file." % MAX_HTML_MIB)


def run(target, force):
    if os.path.isdir(target):
        source = FolderSource(target)
    elif os.path.isfile(target):
        source = ZipSource(target)
    else:
        raise Refused("No such folder or file: %s" % safe(target))

    marker = source.top_level_marker()
    if marker and not force:
        raise Refused(
            "This looks like a project folder (it has %s at the top). Point the script at the exported build, "
            "the folder or zip that holds index.html, or pass --force to check it anyway." % marker
        )

    report = Report()
    entries, truncated = source.walk(report)
    files_by_path = {}
    for e in entries:
        if e.kind == "file":
            files_by_path.setdefault(e.path, e)
    if not any(p.rsplit("/", 1)[-1] == "index.html" for p in files_by_path) and not force:
        raise Refused(
            "There is no index.html anywhere in it. Point the script at the exported build, "
            "or pass --force to check it anyway."
        )

    check_paths(entries, report)
    served, left = classify_served(entries, report)
    n_entries = check_entry_count(source, entries, truncated, report)
    n_served, n_all, t_served, t_all = check_limits(source, served, left, report)

    entry_doc = check_entry_location(entries, files_by_path, report)
    for e in served:
        if extension(e.path).lower() not in HTML_EXTENSIONS or e.size > _HTML_BYTES:
            continue
        if e.encrypted:
            report.warn("Encrypted entry", e.path, "The file is encrypted in the zip, so it was not checked.", "Upload an unencrypted zip.")
            continue
        scan_html(source, e, e is entry_doc, files_by_path, report)
    scan_references(source, served, left, report)

    manifest = files_by_path.get("platform.json")
    if manifest is not None and not manifest.encrypted:
        check_manifest(source, manifest, report)

    if source.is_zip:
        report.not_checked.append("A NUL character in a zip entry name (Python's zipfile cuts the name there).")
    report.stats = {
        "kind": "zip" if source.is_zip else "folder",
        "entries": n_entries,
        "files": n_all,
        "served_files": n_served,
        "unpacked_bytes": t_all,
        "served_bytes": t_served,
        "zip_bytes": source.zip_size,
    }
    return report


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def next_steps(passed):
    steps = []
    if not passed:
        steps.append("Fix the findings above and run this again.")
    steps.append("Zip from inside the build folder so index.html is at the root, for example: cd build && zip -r ../game.zip .")
    steps.append("Upload at %s" % UPLOAD_URL)
    return steps


def print_text(target, report, out):
    passed = not report.findings
    w = out.write
    w((VERDICT_PASS if passed else VERDICT_FAIL) + "\n\n")
    s = report.stats
    entries = "%d entries" % s["entries"] if s["kind"] == "zip" else "%d files and folders" % s["entries"]
    detail = "%s, %s, %d files (%d served), %s unpacked" % (s["kind"], entries, s["files"], s["served_files"], human(s["unpacked_bytes"]))
    if s["zip_bytes"] is not None:
        detail += ", %s zipped" % human(s["zip_bytes"])
    w("Checked: %s (%s)\n\n" % (safe(target), detail))

    def items(title, rows):
        w(title + "\n")
        if not rows:
            w("  None.\n\n")
            return
        for i, r in enumerate(rows[:LIST_LIMIT], 1):
            w("  %d. [%s]%s\n" % (i, r["rule"], (" " + r["path"]) if r["path"] else ""))
            w("     Why: %s\n" % r["why"])
            w("     Fix: %s\n" % r["fix"])
        if len(rows) > LIST_LIMIT:
            w("  ... and %d more (use --json for all).\n" % (len(rows) - LIST_LIMIT))
        w("\n")

    items("Findings (each would get the upload refused):", report.findings)
    items("Warnings (ambiguous in the documentation or worth a look; they do not change the verdict):", report.warnings)

    w("Left out, not a rejection:\n")
    if not report.left_out:
        w("  None.\n")
    for r in report.left_out[:LIST_LIMIT]:
        w("  - %s (%s)\n" % (r["path"], r["reason"]))
    if len(report.left_out) > LIST_LIMIT:
        w("  ... and %d more (use --json for all).\n" % (len(report.left_out) - LIST_LIMIT))
    w("\nNot checked by this script: confirm yourself\n")
    for line in report.not_checked:
        w("  - %s\n" % line)
    w("\nNext steps:\n")
    for i, step in enumerate(next_steps(passed), 1):
        w("  %d. %s\n" % (i, step))
    w("\nRules read from %s.\n" % RULES_SOURCE)
    w(FOOTER + "\n")


def as_json(target, report):
    passed = not report.findings
    return {
        "verdict": VERDICT_PASS if passed else VERDICT_FAIL,
        "passes": passed,
        "target": safe(target),
        "rules_source": RULES_SOURCE,
        "stats": report.stats,
        "findings": report.findings,
        "warnings": report.warnings,
        "left_out": report.left_out,
        "not_checked": report.not_checked,
        "next_steps": next_steps(passed),
        "footer": FOOTER,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="check_build.py",
        description="Check a spiced.gg web build (a folder or a zip) against the documented upload rules. Reads files only.",
    )
    ap.add_argument("path", help="the exported build folder or the zip you will upload")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--force", action="store_true", help="check even if it looks like a project folder or has no index.html")
    args = ap.parse_args(argv)

    try:
        report = run(args.path, args.force)
    except Refused as exc:
        if args.json:
            print(json.dumps({"refused": True, "message": str(exc), "rules_source": RULES_SOURCE}, indent=2))
        else:
            print("Refused to check: %s" % exc, file=sys.stderr)
        return EXIT_REFUSED

    if args.json:
        print(json.dumps(as_json(args.path, report), indent=2))
    else:
        print_text(args.path, report, sys.stdout)
    return EXIT_FAIL if report.findings else EXIT_PASS


if __name__ == "__main__":
    sys.exit(main())
