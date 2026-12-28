"""Save the finally tested model (learned on 2016-2022) as plain numbers for the app.

Run from this folder:  python research/export_weights.py <price cache .pkl> <output .json> [<check .pkl>]

The optional check file gets the model's opinions on 2023 onwards, to compare with the app's.
"""

import json
import sys

import pandas as pd
from ml_trend import examples, models, period

d = examples(pd.read_pickle(sys.argv[1]), pd.Timestamp("2026-12-31"))
names = [c for c in d.columns if c not in ("day", "symbol", "entry", "exit", "net", "average", "fell10", "edge")]
learn = period(d, "2016-01-01", "2022-12-31")
model = models("linear")[0].fit(learn[names], learn["edge"].clip(-0.5, 0.5))
scale, line = model[0], model[-1]
weights = {"learned": "2016-2022", "examples": len(learn), "intercept": float(line.intercept_),
           "clues": {n: {"mean": float(m), "scale": float(s), "weight": float(w)}
                     for n, m, s, w in zip(names, scale.mean_, scale.scale_, line.coef_)}}
with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as out:
    out.write(json.dumps(weights, indent=1) + "\n")
if len(sys.argv) > 3:
    test = period(d, "2023-01-01", "2026-12-31")
    test.assign(likes=model.predict(test[names]))[["day", "symbol", "likes", *names]].to_pickle(sys.argv[3])
