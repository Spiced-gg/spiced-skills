## Player market

Players can buy from each other with your game's own coins. Turn it on in the
**Market** tab of your game and list your items there: a town price for
everyday items, or odds such as `1 in 12` for rare ones. Coins never become
Spice or money.

```js
const market = await spiced.market.get();
// { enabled, name, coins, shop, listings, sales, inbox, holdings, findable }
if (market.enabled) {
  // An op is your own id for one action, so repeating a call is safe.
  await spiced.market.coins(crypto.randomUUID(), 25);  // earned in play
  await spiced.market.coins(crypto.randomUUID(), -10); // spent in the game
  await spiced.market.sell(crypto.randomUUID(), 'teacup', 14);

  const { listings, next } = await spiced.market.browse({ items: ['teacup'] });
  await spiced.market.buy(listings[0].id, listings[0].price);

  // Bought and taken-back items wait in the inbox. Save them, then say so.
  const { inbox } = await spiced.market.get();
  await spiced.market.received(inbox.map((entry) => entry.id));
}

// Also: setPrice(id, price), takeBack(id), find(item), grow(size)
```

- Players set any price from 1 to 1,000,000 coins and can change it.
- Town customers buy everyday items at random times: soon when the price is
  low, days later when it is high, and never above 4 times the town price.
- A rare item can only be found by the players in `findable`. Finding it gives
  2 copies: one to keep and one to sell. Everybody else has to buy it.
- A new shop starts at your smallest size. Players pay coins for the bigger ones.
- Sellers and buyers appear under made-up shop names. Your game is never told
  who another player is.
- Everyday items live in your save, so Spiced cannot check that a player really
  has one. Rare items, coins and listings are kept by Spiced.
- A refused action resolves with `ok: false` and a `reason`: `gone`, `price`,
  `coins`, `full`, `held`, `own`, `item` or `busy`.
- Demos and playtest (beta) builds have no market.
