# Paper portfolio and daily WhatsApp message (approved 2026-12-26)

**Why:** the track record tests signals one by one. This tests the project as a portfolio: cash, sizes, costs, overall profit.

**Rules**
- Starts with ₹10 lakh of pretend money at the first full analysis after it is built. Nothing is backdated.
- After each new trading session's full analysis, orders at most 2 main picks not already held: highest F-Score, then highest
  traded value. NSE stocks only, at most 20 held, 1/20 of the portfolio's value each, whole shares.
- Buys at the first open after the order. Sells at the open once held 60 sessions. No stop-loss.
- Costs: 0.1% transaction tax and 0.1% assumed slippage each way, 0.015% stamp duty on buys, 0.0035% exchange fees,
  ₹16 per sale. About 0.45% a round trip at ₹50,000.
- Splits and bonus issues change the share count. Dividends are left out, for the Nifty 50 too.
  A split Yahoo lists late is still applied, once.
- An order with no price for 5 sessions is cancelled.
- A holding with no price for 20 sessions (delisted or suspended) is sold at its last price less costs, marked "stopped
  trading" and not bought again. A real delisting can lose more. Added 2026-12-28.

**Storage:** three tables of its own in `history.db`, made on first use, so the shared schema version does not change.
"Clear data" leaves them alone.

**Message:** the scheduled run sends the latest day once through CallMeBot. A failed send is tried again at the next hourly
check; a failed run, or a portfolio that should have moved on but did not, is reported once a day. Problems sending never fail the run. The phone number and key live in
`data/whatsapp.json`, which git ignores, and are never logged.

**Approaches:** CallMeBot (picked: free, quick, unofficial, sees the number and text) or Meta's official service (sturdier,
needs a developer account and message template, small fee per message).
