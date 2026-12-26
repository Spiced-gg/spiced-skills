---
name: spiced-gg
description: Build, package and upload browser games for spiced.gg, and use its window.spiced SDK. Use when making or zipping a web build for spiced.gg, working out why an upload was rejected, supporting phones, or adding saves, leaderboards and the Verified anti-cheat tier, achievements, in-game items, remote config, analytics events, player identity tokens or calls to your own backend.
license: MIT
---

# spiced.gg: packaging a browser game for upload

You are helping a developer package a browser game for spiced.gg. Everything
below is enforced by the platform when a build is uploaded. Any single failure
rejects the whole archive -- nothing is partially accepted, and nothing is
fixed up on the developer's behalf. Reasons appear on the developer's Builds
page.

This skill is generated from the same source as https://spiced.gg/developers/docs, which is the canonical, human-readable version.

## Reference files

A plain zip with no SDK calls needs none of these. Open the one the task touches:

- [references/sdk.md](references/sdk.md): read before calling anything on `window.spiced`: every member, error codes, saves, and what signed-out, demo and playtest sessions can do; also when running a playtest (beta) build, inviting testers or reading their feedback.
- [references/leaderboards-and-verified.md](references/leaderboards-and-verified.md): read when submitting or showing scores, the daily board, or opting into the Verified anti-cheat tier.
- [references/player-market.md](references/player-market.md): read when players should buy from and sell to each other.
- [references/achievements.md](references/achievements.md): read when declaring or unlocking achievements.
- [references/items.md](references/items.md): read when selling or consuming in-game items.
- [references/events.md](references/events.md): read when sending analytics events with `track()`.
- [references/remote-config-and-manifest.md](references/remote-config-and-manifest.md): read when adding a manifest, declaring remote config defaults, a minimum viewport or cross-origin isolation.
- [references/own-backend.md](references/own-backend.md): read when the game calls a server the developer runs, verifies player identity tokens, or sends its own analytics.
- [references/mobile.md](references/mobile.md): read when the game should play on phones and tablets.
- [references/godot.md](references/godot.md): read when the game is a Godot 4 web export.
- [references/release-notes.md](references/release-notes.md): read when uploading a new build with a version number or a changelog.

## The build

A build is a `.zip` archive with `index.html` at the archive root. That is the whole
requirement: a plain zip that meets it is a valid build, with no manifest and no
SDK calls. The uploaded zip may be up to 1 GiB (1,073,741,824 bytes).

Larger builds use more bandwidth when players first load them. The monthly
allowance is 2 GB shared across the account's games
(25 GB for a founding developer). One full download of a
1 GB build uses 1 GB of that allowance. Browser
caching can reduce bandwidth on later visits. Code and text files, engine
`.wasm` files and Godot `.pck` files are sent compressed, and only the bytes
sent count. Compress textures and audio and remove unused assets. More bandwidth is available in 25 GB packs at
$5.00/month each.

## What gets a build rejected

### File types

This is not a rejection, but it is the first thing to check. Only files with
one of these extensions are served:

```
html htm js mjs wasm data symbols mem
css json txt xml md toml png jpg
jpeg webp gif avif ico cur mp3 ogg
wav webm mp4 m4a woff woff2 ttf otf
pck unityweb bundle bin atlas glb gltf
```

Any other file is left out of the build and never served. The build still goes
ahead, and the Builds page lists what was left out. A game that loads such a
file at runtime (an `.svg` image, say) gets a 404 for it, so convert it to a
supported type. Archives inside the archive
(`.zip`, `.gz`, `.tgz`, `.tar`, `.bz2`, `.xz`, `.7z`, `.rar`, `.jar`, `.war`, `.apk`) are left out
the same way and never unpacked. Common leftovers are left out without being
listed: `.DS_Store`, `Thumbs.db`, `desktop.ini`, `_headers`, `_redirects`, `*.import`, `__MACOSX/`.

### Size limits

- At most 10,000 entries in the archive. Every entry counts: folders, and files that are left out of the build.
- At most 2 GiB unpacked in total.
- At most 1024 MiB for any single file.
- At most 8 MiB for any HTML file.
- No file compressed beyond 200:1, which a large mostly-empty engine data file can reach.

### Two paths differing only in case

The build is served from a case-insensitive origin, so one would shadow the
other.

### Also rejected

- Symlinks and hard links.
- Windows reserved names as a file or folder name (`con.js`, `aux.png`), and names ending in a space or a dot.
- Two entries that resolve to the same path.
- A path over 1,024 characters, a single name over 255, or a name with a control character.
- Absolute paths and paths that climb out of the archive with `..`.

### An entry document without a `<head>`

The SDK is injected into it, so the document must contain exactly one `<head>`
element, before any `<body>`, and parse unambiguously. An unterminated comment,
tag, script element, CDATA section or declaration (`<!...`, `<?...`) is refused
rather than guessed at.

### Every script must be a FILE in the build

The game runs under this Content Security Policy, served with every build. The
one per-game exception is the backend allowlist described under "Your own
backend", which admits network calls to named hosts and nothing else:

```
script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval' blob:
```

`'self'` means a file inside the archive, so every script must be its own file
loaded with `<script src="./main.js">`.

**There is no `'unsafe-inline'`, so an inline `<script>` block never runs.** An
upload containing one is refused. This is the trap worth stating plainly,
because "bundle it into the build" reads as though inlining were the safest
option and it is the one thing that cannot work: some engines inline their boot
code by default (Godot's stock web shell does, and single-file exports inline
the whole game), so check the entry document and move that code into a `.js`
file referenced with `src`.

**Script in an attribute is refused for the same reason.** An event-handler
attribute (`onclick`, `<body onload="init()">`) and a `javascript:` URL are
both inline script to the policy, and no directive permits them: there is no
`'unsafe-hashes'` either. `<body onload="init()">`
is an ordinary shape in engine export templates, so check for it. Attach the
handler from a `.js` file with `addEventListener` instead.

Event-handler attributes are matched by exact name, on any element. An
attribute that only starts with `on` (`once`, `only`, `onboarding`) is fine.
These are the names refused:

```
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
```

A `javascript:` URL is refused in `href`, `xlink:href`, `action`, `formaction` on any
element, and in the `src` or `data` of `<iframe>`, `<frame>`, `<embed>`, `<object>`.

A `<script type="application/json">` data block is fine -- it is not
executable, so the policy does not apply. That is how the platform's own Godot
shell hands its engine configuration to its boot file.
That shell is in the Godot starter kit.

No `<script src="...">` pointing anywhere but the build's own files either.
Absolute URLs, protocol-relative `//` URLs, `data:` and `blob:` sources in a
`<script>` tag all count, and the upload is rejected. At play time the policy
blocks scripts from other origins and `data:` URLs; a `blob:` URL your code
creates at runtime is allowed.

## Check the build before uploading

Run `python3 scripts/check_build.py <folder or zip>` from this skill's folder. It checks the rules above that can be checked mechanically and lists what it cannot check. It reads files only and sends nothing anywhere. The platform's own checks at upload are what count.

## Checklist before uploading

- [ ] `index.html` is at the zip root, not inside a wrapper folder.
- [ ] Every file the game loads at runtime has an extension on the list above; anything else is left out of the build.
- [ ] No inline `<script>` in any HTML file; every script is a separate `.js` file in the archive, loaded with `src`.
- [ ] No event-handler attributes (`onclick`, `onload`, the list under "What gets a build rejected") and no `javascript:` URLs; attach handlers with `addEventListener` from a `.js` file.
- [ ] No `<script src>` pointing off the build.
- [ ] No ads from a third-party ad network.
- [ ] Every `<iframe>` and `<frame>` loads a page from the build by relative path; a frame onto another site never loads, and the archive holds the game itself, not a page embedding one hosted elsewhere.
- [ ] No link to a store or payment page elsewhere (another store, a checkout or a donation page), no third-party ad network, no card-details field, no crypto miner and no wording that offers players an ad (a "Watch ad" button, for example), in any file; the build is rejected at upload otherwise. A build that calls a game portal's ad SDK is held for review.
- [ ] The entry document has exactly one `<head>`, before `<body>`, and parses cleanly.
- [ ] No two paths differ only in case.
- [ ] Under 10,000 files, 2 GiB unpacked, 1024 MiB per file, 8 MiB per HTML file, 1 GiB zipped.
- [ ] Any `platform.json` uses only the keys listed under "platform.json (optional)".
- [ ] Nothing in the build assumes a signed-in player.
