# Value filter and currency display (P2.2, P3.6)

Date: 2026-12-24. Status: approved by the owner on 2026-12-24 ("Cheapest fifth").

## Why
Indian studies find the F-Score works mainly on value stocks (cheap against book value). The app
had no value measure. Money was shown with a sign guessed from the symbol, and the market-cap
cutoff meant rupees for NSE stocks but dollars for US stocks.

## Approaches
- Book value: use Yahoo's `priceToBook` (chosen). It is already in the trading currency: for
  INFY.NS, 1,085 / 240.59 = 4.51, matching Yahoo, though Infosys reports in USD. Computing it from
  the statements would need a currency conversion per stock and was rejected.
- "Value": the cheapest fifth of the current list by P/B (chosen by the owner; Piotroski's own
  book-to-market quintile). A fixed cutoff could catch nothing in a dear market; no label at all
  leaves the judgement to the reader every time.

## Design
1. Save `price_to_book`, `currency` and `financial_currency` per stock from Yahoo's info.
2. Signs come from the saved currency (INR ₹, USD $, EUR €, GBP £, JPY ¥, else the code), falling
   back to the symbol: `.NS`/`.BO` INR, anything else USD.
3. `F1_MCAP_THRESHOLD` is in rupees. Other currencies are converted with Yahoo's `<CUR>INR=X`
   rate, fetched once per process. With no rate the stock is not scored, and its status says so.
4. Value: the cheapest fifth (rounded up, ties at the cutoff included) of stocks with a positive
   P/B, computed on the whole list when results load. Negative or missing P/B is never value.
5. Stocks page: a P/B column, a P/B line in the stock panel, a "Value" chip and a "Max P/B" box
   under More filters (it hides stocks with no P/B).
6. Banks and lenders get P/B and can be value like any stock.

## Left to the builder
Rows saved before this change get the new fields at their next info refresh (24 hours).
