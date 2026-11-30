## Your own backend

A build cannot reach the network beyond the platform API by default. To call a
server you run, list its origins on the listing page under **Backend origins**:
plain `https://` origins, up to 4. A moderator admits them at
review, and once admitted the game's policy allows network calls to them, so
`fetch`, `WebSocket` (`wss://` on the same host and port is included) and
`EventSource` to those hosts work. Nothing else in the policy changes: scripts,
images, fonts and frames still come from the archive. Your server has to answer
CORS for the game's origin, which is the `Origin` header on each request.

Third-party ad networks are not allowed on Spiced (Content Policy), so an ad
network's servers are not admitted.

To know which player is calling, send `await window.spiced.getIdentityToken()`
as a bearer token and verify it on the server. It is a JWT signed with
ES256, valid for 5 minutes, with keys published at
`/sdk/jwks` on the API origin. Check `iss` is the API origin,
`aud` is your game id, and `alg` is ES256; `sub` is then the same
game-scoped player id `getUser()` returns. The token grants nothing on the
platform API. With `jose` on Node:

```js
import { createRemoteJWKSet, jwtVerify } from 'jose';
const keys = createRemoteJWKSet(new URL('/sdk/jwks', SPICED_API_ORIGIN));
const { payload } = await jwtVerify(token, keys, {
  issuer: SPICED_API_ORIGIN,
  audience: GAME_ID,
  algorithms: ['ES256'],
});
const playerId = payload.sub;
```

### Seeing your own traffic

You already get traffic without any of this: your game's Analytics tab counts
sessions and store-page loads on its own, and its reports count players and
sessions per day from the `track()` events you add. Reach for a beacon only
when you want that data in an analytics service you already run. Add that service's origin under **Backend origins**,
then send it a small fire-and-forget beacon. Send counts and events, not
players: they have not agreed to a third party profiling them, so keep their
identity and what they do in the game out of the payload.

```js
// In the game: a fire-and-forget beacon to your own service
const body = JSON.stringify({ event: 'play_start', at: Date.now() });
navigator.sendBeacon('https://analytics.example.com/collect', body);
```

This sends data OUT to a host you named. Loading a third party's hosted
analytics tag is the opposite direction and stays blocked.

**Do not load code from your backend.** The game must run only the code in the
reviewed build: fetching script from your own server and running it (with
`eval`, `new Function` or a `blob:` URL) is not allowed. This is a rule
of the platform, not something the policy blocks for you.
