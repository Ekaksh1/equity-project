# Second paper portfolio: waits for an uptrend

Status: approved in chat on 28 December 2026, built the same day.

## Why
The first paper portfolio buys main picks at the next open whichever way they are heading. The question is whether waiting
for an uptrend, with a limit on losses, does better on the main picks. Past F-Scores do not exist, so only a live test can tell.

## Approaches
1. **A second portfolio beside the first (chosen).** Same picks and dates, so the gap shows what the rules add.
2. Change the first portfolio. Simpler, but its record would mix two sets of rules.
3. Only show an "uptrend" mark on Stocks. Nothing would be measured.

## Rules
- Uptrend: 20-day average above the 50-day one, and the price above its 50 and 200-day averages, at the close before ordering.
- A pick that is not rising is passed over and looked at again each day while it stays a main pick. The chat said "wait up
  to 10 trading days"; the list of picks is made anew every day, so a separate count would only drop good picks still in the queue.
- Sell 20% below the entry price, at that price or at the open if lower, on any session including the day of purchase and
  days the PC was off. Money from such a sale cannot pay for that morning's purchases.
- An overnight fall of 30% or more with no split listed may be a split Yahoo lists late: wait 5 sessions before believing it.
- Everything else as in the first portfolio: 2 buys a day, 20 stocks, 60 sessions, the same costs.

## Parts
- `src/paper.py`: a `Rules` value per portfolio names its tables. The first keeps its tables, so its record is untouched.
- `src/history.py` updates both after a full analysis; a problem in one does not stop the other.
- The Paper portfolio tab shows one chart, then each portfolio. The WhatsApp message gains two lines.
