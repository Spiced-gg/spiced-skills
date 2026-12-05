## platform.json (optional)

A build does not need a manifest. A `platform.json` at the archive
root, up to 16 KiB (16,384 bytes), can declare:

| Key | Meaning |
| --- | --- |
| `engine` | The engine you built with, up to 40 characters. A longer value rejects the build. Compared with the engine on the listing; a mismatch is shown to moderators. |
| `name` | A display name you would prefer, up to 200 characters. Validated but not used: players see the listing title. |
| `min_width` | Smallest viewport width your game plays well at, in pixels. Whole number from 1 to 7680. Shown to moderators and on the store page; never enforced against a player's viewport. |
| `min_height` | Smallest viewport height your game plays well at, in pixels. Whole number from 1 to 4320. A display hint, same as above. |
| `requires_cross_origin_isolation` | `true` if your build needs `SharedArrayBuffer` (threaded Godot and Unity web exports). Validated but not used: the play page sends the isolation headers to every game. Safari and every iPhone and iPad browser (all of them run on Safari's engine) do not honour them (no `credentialless` embedder policy), so a build that needs `SharedArrayBuffer` does not run there; a single-threaded export, which is Godot's default, runs everywhere. |
| `config` | The settings `getConfig()` may return, each with a default value that fills the Remote Config editor. `getConfig()` never returns these defaults, so the game keeps its own. Up to 64 settings, with names of 1 to 64 characters. A live config is a JSON object of at most 64 KB. **Required to use remote config at all**: a remote config can only set keys declared here, and a build that declares none cannot be configured. Declaring a setting is what puts it in front of a moderator, so what you can change after approval is fixed by the build that was approved. |

Any key outside that list, or a value in the wrong shape, rejects the whole
manifest -- not just the key that is wrong. A `platform.json` of zero
bytes is rejected too; leave the file out instead.

Older templates carry keys that are no longer read: `connect`, `entry`.
Each is rejected by name: put `index.html` at the archive root, and
list backend origins on the listing's edit page.
