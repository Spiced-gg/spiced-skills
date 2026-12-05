## Leaderboards and the Verified tier

Contents:

- Wiring it up

`submitScore` and `getScores` work for every game with no setup.

Anything submitted also appears on a leaderboard on the game's store page,
built by the platform, drawn once 3 players have scored.
You do not have to call `getScores` or draw a board to get one. It shows the top 25 players by Spiced display
name, one row each at their best score. Call `getScores` when you also want a
board inside the game; it resolves to `{ entries }` holding the same top
25, one row per player at their best score, with
game-scoped player ids instead of names:

```js
const { entries } = await spiced.getScores();
for (const row of entries) {
  draw(row.rank, row.score, row.playerId);
}

// Today's board instead, resetting at midnight UTC.
const today = await spiced.getScores({ period: 'daily' });
```

The store page grows a **Today** tab beside the all-time board as soon as a
score is submitted today, and drops it again when the day turns over. Both
boards hold the same scores; the daily one is the current UTC day of them. The
day is the platform's, not the player's device's, so every player sees the same
board and the same reset. Nothing needs turning on, and a game that never asks
for the daily board is unaffected by it.

A board is not a roster of named players. A player can take their name off
leaderboards in their profile settings, and their rows then appear under an
anonymous label; a score set while nobody was signed in appears the same way.
Their scores still count and are still stored. Do not treat a missing or
anonymous player as an error or as a reason to resubmit.

Scores sort highest-first and that cannot be reversed, so a game where lower is
better (a lap time, a stroke count) should submit a negative number; the range
runs to -1,000,000,000,000 for exactly this. The store-page board renders
whatever integer you send, so a negative score displays as one.

### Wiring it up

Submit on the *transition* into your end state, not while your game sits in it.
A game loop that calls `submitScore` because `phase === 'over'` submits once
per frame, because the game-over screen stays up until the player leaves it:

```js
// Wrong: posts every frame the end screen is up.
if (world.phase === 'over') spiced.submitScore(world.score);

// Right: posts once, on the frame the run actually ended.
const wasPlaying = world.phase === 'playing';
update(world, step);
if (wasPlaying && world.phase === 'over') spiced.submitScore(world.score);
```

Rules the server actually enforces, all of which fail quietly rather than
loudly:

- **`submitScore` rejects when nobody is signed in**, unlike `track()`. Attach
  a `.catch()` so it doesn't surface as an unhandled rejection. The platform
  still sees the number: on a free listing's full build, a signed-out score is
  posted to the board at once as "Anon #NNNN", and if the player then makes an
  account their name goes on it. A signed-out score in a demo is dropped. Your
  game does nothing extra and is not told either way.
- **Whole numbers only.** A fractional score is refused outright, not rounded;
  send `Math.round(score)`.
- **At most 60 submissions per player per game per hour**, counted across
  all of that player's sessions, and a refused score counts too. Past that the
  call fails with 429. A per-frame submitter hits this in a second.
- **A score from a session younger than 10 seconds is rejected**, and a rejected
  entry is stored but kept off the public board. If your rounds are genuinely
  shorter than that, your board will look empty while every submission returns
  success.
- **The account that publishes the game cannot compete on it.** `submitScore`
  from that account fails with 403, and it never appears on the board. Use a
  second account to check the board during play-testing.
- **Accepted is not the same as visible.** The call resolves whenever the score
  was stored; the platform deliberately never tells your game which check a
  submission tripped, so do not treat a resolved promise as "it is on the
  board".

Submit as often as you like otherwise. The board keeps one row per player at
their best score, so there is no need to track a personal best yourself and
only submit improvements.

Verified is opt-in per game: set an anti-cheat manifest on the Anti-cheat page
of the developer dashboard, declaring the max reachable score and, per action,
`maxCount`, `maxValue` and `minIntervalMs`. A manifest holds at most
50 rules. The max score applies to every submission once
saved: a score above it is flagged and kept off the public board whether or
not a log came with it. The per-action rules apply only to submissions that
carry a log, and a log is checked after the score is stored, so a score can
be on the board briefly before the replay flags it.

```js
spiced.reportEvent('coin.collect', 10);
spiced.reportEvent('level.finish');
// later
spiced.submitScore(4200);
```

Action names are lowercase dotted form, at most 64 characters, and must match
the manifest; an undeclared action fails replay. A round's log holds at most
2,000 entries and 64 KB. Past either limit the SDK drops the log
for that round and the score still submits, unverified rather than refused.
Timestamps are stamped by the SDK, not the game. Submitting consumes the round's
log.
