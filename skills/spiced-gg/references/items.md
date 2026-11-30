## In-game items

Set up items on the Items step when you upload, or on the game's Items tab.
The game refers to each one by the item ID you choose.

- Permanent: bought once, kept for good.
- Consumable: used up in play, and can be bought again.

```js
const { items } = await spiced.getItems();
// [{ id: 'nw_revive', type: 'consumable', quantity: 2, owned: true, purchasable: true, ... },
//  { id: 'nw_district_run', type: 'permanent', owned: false, purchasable: true, ... }]
// Sell only rows with purchasable: true.

spiced.purchaseItem('nw_revive', 'spice'); // or 'cash'
spiced.onItemsChanged(refreshShop);        // after a Spice purchase; read getItems() again

// Grant the benefit, then consume.
revivePlayer();
const { quantity } = await spiced.consumeItem('nw_revive'); // rejects if none left
```
