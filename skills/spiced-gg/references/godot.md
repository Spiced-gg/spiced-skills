## Godot starter kit

https://github.com/Spiced-gg/spiced-godot-kit (MIT) holds, for Godot 4 web exports:

- the platform's web shell, with no inline script, and an editor export plugin
  that copies its `boot.js` next to `index.html` (Godot's export does not);
- an example project that calls saves, leaderboards, the daily board, remote
  config and events from GDScript, with an `await` helper for JavaScript
  promises and a self-test mode;
- a local server that serves an export with this policy, the isolation headers
  and a mock `window.spiced`, and warns about inline scripts and a missing
  `boot.js`;
- a packer that zips a build with `index.html` at the root, plus example
  `platform.json` and anti-cheat manifests.

The mock SDK is for local testing only. The platform injects the real SDK at
upload; a build must not ship the mock.
