#!/usr/bin/env python3
"""Check a spiced.gg web build before uploading it.

Usage: python3 preflight.py <folder-or-zip>

A thin wrapper. With Node 22 or later on PATH it runs the official build
checker, `npx -y @spiced-gg/dev-tools@<PINNED> preflight <folder-or-zip>`, and
passes on its output and exit code. That checker is the one implementation of
the upload rules that can be checked locally.

Without Node it falls back to check_build.py in this folder and says so on
stderr. The fallback is kept for one skill release only: check_build.py and
this fallback will be removed in the next release, after which the check needs
Node.

Exit codes (the same from either checker):
  0  nothing would be refused
  1  spiced.gg would refuse the build; each finding is printed with its rule
  2  refused to check: not a build, or a file that could not be read
  3  internal error; no verdict is given (fallback only)

Standard library only, Python 3.8 or later. Reads files only; the npx run
downloads the pinned package from the npm registry the first time.
"""

import os
import re
import shutil
import subprocess
import sys

# The published @spiced-gg/dev-tools version this wrapper runs. Change it only
# to another published version.
PINNED = "0.1.0"
PACKAGE = "@spiced-gg/dev-tools@" + PINNED
NODE_MAJOR_MIN = 22
# npx may download the package on first use; a check never takes this long.
TIMEOUT_S = 600

HERE = os.path.dirname(os.path.abspath(__file__))
FALLBACK = os.path.join(HERE, "check_build.py")
REMOVAL_NOTE = (
    "check_build.py is a fallback kept for one skill release and will be removed in the next "
    "release. Install Node %d or later (https://nodejs.org) to use the official checker." % NODE_MAJOR_MIN
)


def note(msg):
    print("preflight.py: " + msg, file=sys.stderr)


def node_major(node):
    """The major version of `node`, or None if it cannot be read."""
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r"v(\d+)\.", out.strip())
    return int(m.group(1)) if m else None


def run_node(npx, path):
    """Run dev-tools preflight. Returns its exit code, or None when it did not run."""
    try:
        proc = subprocess.run(
            [npx, "-y", PACKAGE, "preflight", path],
            stdout=sys.stdout, stderr=subprocess.PIPE, text=True, timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        note("npx %s did not finish within %d s" % (PACKAGE, TIMEOUT_S))
        return None
    except OSError as exc:
        note("could not start npx (%s)" % type(exc).__name__)
        return None
    sys.stderr.write(proc.stderr)
    # dev-tools always ends a check with a "preflight:" line on stderr. Without
    # it, npx failed before the checker ran (offline, registry error), and its
    # exit code says nothing about the build.
    ran = any(line.startswith("preflight:") for line in proc.stderr.splitlines())
    if proc.returncode in (0, 1, 2) and ran:
        return proc.returncode
    note("%s did not run (npx exit %d)" % (PACKAGE, proc.returncode))
    return None


def run_fallback(path, why):
    note("falling back to check_build.py: %s." % why)
    note(REMOVAL_NOTE)
    try:
        return subprocess.run([sys.executable, FALLBACK, path]).returncode
    except OSError as exc:
        note("could not run check_build.py (%s); no verdict was given" % type(exc).__name__)
        return 3


def main(argv):
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: python3 preflight.py <folder-or-zip>", file=sys.stderr)
        return 2
    path = argv[0]
    node = shutil.which("node")
    npx = shutil.which("npx")
    if node is None or npx is None:
        return run_fallback(path, "Node (node and npx) is not on PATH")
    major = node_major(node)
    if major is None or major < NODE_MAJOR_MIN:
        return run_fallback(path, "Node %s is older than %d" % (major if major is not None else "of unknown version", NODE_MAJOR_MIN))
    code = run_node(npx, path)
    if code is None:
        return run_fallback(path, "the official checker could not run")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
