## The SDK

Contents:

  - Errors
  - Signed-out players
  - The player id
- Playtest builds

Everything from here down is optional. A game that never touches
`window.spiced` is a complete game on this platform; the SDK is how a game
opts into player identity, saves, leaderboards, analytics events and remote
config.

The SDK is injected into the entry document automatically when a build is
uploaded. **Do not add a `<script>` tag for it** -- an external script src is
a rejection, and there is nothing to self-host. It is pinned to the build it was
injected into, so a game gets a newer SDK only when the build is uploaded again.

It is not a security control: it runs same-origin with the game code and can be
replaced by it. Every check that matters happens on the server.

| Member | Description |
| --- | --- |
| `version` | The SDK version number, currently 1. |
| `ready()` | Promise resolving to `true` once the handshake settles, signed in or not. Every call that talks to the platform waits for the handshake itself, so awaiting `ready()` first is optional. |
| `isSignedIn()` | Promise resolving to `true` when a signed-in player is behind the session. |
| `getUser()` | Promise for `{ id, displayName, avatarUrl? }`. Rejects when the player is signed out. |
| `track(name, attributes)` | Records a play event. Fire-and-forget; resolves either way. |
| `load()` | Promise for this player's save for this game as a string, or `null`. Returned exactly as stored, never parsed, so JSON you saved comes back as text; parsing is the game's job. |
| `save(data)` | Stores the save, up to 256 KB: a string, or any JSON-serialisable value, which is stored as its JSON text. An empty save is refused. Last write wins. Promise for `{ version }`, which increases on every write. At most 120 writes per session per hour; more fail with HTTP 429. |
| `getIdentityToken()` | Promise for a short-lived signed JWT naming this player to the game's own backend. See "Your own backend". |
| `reportEvent(action, value?)` | Records one action locally for the Verified replay check. Sent with the next `submitScore`. |
| `submitScore(score)` | Submits a whole-number score, plus any actions recorded since the last submission. Promise for `{ accepted, score, submittedAt }`; the platform never reports what it made of the submission beyond taking it. |
| `getScores(options?)` | Promise for `{ entries }`, the top of the leaderboard, highest first, one row per player as `{ rank, score, playerId, verified, submittedAt }`, with game-scoped player ids. `{ period: 'daily' }` narrows it to the current UTC day; omitted or `'all'` is the all-time board. |
| `getConfig()` | Promise for this game's remote config as `{ version, config }`. `{}` and version `0` when unset; the defaults in `platform.json` are never returned. A change takes up to a minute to reach new sessions. |
| `getItems()` | Promise for `{ items }` -- this game's in-game items, each with its `id` (the item ID you chose), `type` (`'permanent'` or `'consumable'`), `owned` for the current player, `quantity` on a consumable (units left; `owned` is `quantity > 0`), and `purchasable`. Only approved items on a published listing are purchasable, so your own drafts are absent. An item the player owns or holds stays listed while it is off sale, with `purchasable: false`; sell only rows with `purchasable: true`. |
| `purchaseItem(itemId, currency?)` | Asks the platform to sell the player an item. `currency` is 'cash' (default) or 'spice'. The platform shows the price and asks the player; a game cannot complete a purchase itself. Promise resolving once the request is handed over, not when it finishes. **A cash purchase leaves the page for Stripe**: the game is unloaded, starts from scratch when the player returns, and `onItemsChanged` does not fire. Save before calling it and read `getItems()` at startup. |
| `onItemsChanged(fn)` | Registers a callback for "the player's items may have changed", after a Spice purchase. Carries no detail: call `getItems()` again when it fires. Returns an unsubscribe function. |
| `consumeItem(itemId)` | Uses up one unit of a consumable item. Promise for `{ quantity }`, the units left. Rejects if the player has none, or if the item is permanent. Grant the benefit, then consume. |
| `getAchievements()` | Promise for `{ achievements }`, each `{ key, name, description, hidden, earned, earnedAt? }` for the current player. Approved achievements only, so your own drafts are absent. |
| `unlockAchievement(key)` | Unlocks one of your approved achievements for this player. Safe to call every time the moment happens: only the first call unlocks it. Promise for `{ unlocked, achievement? }`, where `unlocked` is true only that first time. Never rejects. The platform shows the player its own unlock notice. |
| `market` | The player market: `get()`, `browse()`, `coins()`, `sell()`, `buy()`, `setPrice()`, `takeBack()`, `received()`, `find()` and `grow()`. See Player market. |
| `signalReady()` | Tells the shell the game finished loading so it can drop its spinner. Cosmetic, safe to never call. |
| `openExternal(url)` | Asks the shell to open an external link; the iframe has no popup permission of its own. |

### Errors

A call that fails rejects with an `Error` carrying `status`, the HTTP status
(`0` when no response came back), and `code`. Branch on `code`, not the
message:

| code | status | When |
| --- | --- | --- |
| `rate_limited` | 429 | Too many calls; try again later. |
| `request_failed` | the HTTP status | The platform refused the call, such as 403 for a score from the developer's own account. |
| `network` | 0 | The request could not be completed. |
| `no_session` | 0 | Nobody is signed in. |
| `save_too_large` | 0 | A save over 256 KB, refused before it is sent. |
| `config_unavailable` | 0 | A signed-out `getConfig()` got no answer. |

### Signed-out players

Most players who reach the game are signed in, but not all of them: Spiced
opens a free game, or the demo build of any listing, so anyone can play it
without an account, and those sessions have no account behind them. Handle the
no-session case rather than hang or throw. With no session:

- `track()` silently does nothing.
- `getUser`, `getIdentityToken`, `save`, `load`, `submitScore`,
  `getScores`, `getItems` and `getAchievements` reject.
- `unlockAchievement` resolves with `unlocked: false`.
- `getConfig` works as usual.
- `purchaseItem` resolves, and the platform shows the player a notice with
  links to create an account or sign in (in a demo, a notice that items cannot
  be bought there). No purchase starts and `onItemsChanged` does not fire.
- `ready`, `isSignedIn`, `reportEvent`, `signalReady` and `openExternal`
  work as usual.

Check `isSignedIn()` first if the game needs to branch on it.

A signed-in demo session is different from no session: it has an account behind
it, but cannot write. `getUser()` and `getScores()` still succeed, `load()` resolves
`null` as if the player had no save yet, and only `submitScore()` and
`save()` are refused.

A playtest (beta) build session has its own saves: `save()` and `load()`
work, but never reach the released game's. `submitScore()` rejects,
`purchaseItem()` starts no purchase, `unlockAchievement()` unlocks nothing,
and `track()` records events but earns the player no Spice.

### The player id

The `id` from `getUser()` is scoped to this game specifically. It is not an
account identifier, the same person playing a different game gets a different id
there, and it cannot be resolved to an email address or any other account
detail.

## Playtest builds

A playtest build (a beta) is your unreleased game, open to a limited audience
until a date you choose. There is no separate upload: it plays the listing's
current build and uses your account's bandwidth pool.

Open one by ticking **is a beta** when you create the listing, or in the
**Beta** section of the game's **Listing** tab. The listing must not be
published yet. Pick a closing date between 1 hour and 90 days away; you can move it
later. One playtest per developer account at a time. Publishing the game ends
it.

Who can play:

- Spiced Plus members, from the Beta Zone.
- Founding developers.
- Developers running a playtest of their own.
- Testers you invite. **Create an invite** on the Listing tab gives a code and
  a link for one person, who needs a free Spiced account but not Plus. The code
  is shown once and expires after 30 days if unused. Up to 50 invites may
  be outstanding per game. Invited testers are emailed when a new build goes
  live, at most once a day.

After a short time playing, a tester can send feedback from the play page: what
broke, where they stopped, whether they would pay for it, and an optional note
of up to 2,000 characters. One per session, within 7 days of playing. You read
it on the game's **Feedback** tab, each note beside the time that tester
actually played, measured by the platform. Testers are not named.

A playtest has no leaderboard and does not affect ratings, votes or charts. Its
saves never reach the released game's; see "Signed-out players" for what
each SDK call does in a playtest session.
