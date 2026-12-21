# scripts/

Hand-maintained. The skill's publish job regenerates `SKILL.md` and
`references/` and keeps this folder as it is.

## preflight.py: check a build before uploading

```sh
python3 scripts/preflight.py <folder-or-zip>
```

Run it from this skill's folder. With Node 22 or later on PATH it runs the
official build checker, `npx -y @spiced-gg/dev-tools@0.1.0 preflight`, and
passes on its findings (each with its rule ID) and its exit code: 0 when nothing
would be refused, 1 when spiced.gg would refuse the build, 2 when the input is
not a readable build. The first run downloads the pinned package from npm.

Without Node, or when npx cannot run the checker (for example offline), it falls
back to `check_build.py` and says so on stderr.

**`check_build.py` is kept for one skill release only.** It and the fallback
will be removed in the next release, and the check will then need Node.

## check_build.py: the Python fallback

```sh
python3 scripts/check_build.py <folder-or-zip> [--json]
```

The earlier checker, Python 3.8 or later, standard library only. Use
`preflight.py` instead; this one is removed in the next release.
