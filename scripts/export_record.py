"""Export the public track record from the picks engine's picks.db to data/record.json.

Only picks that were posted AND have been graded are exported, so no live
(subscriber-only) pick ever reaches the public site.

    python scripts/export_record.py path/to/picks.db
"""
import json
import os
import sqlite3
import sys
from collections import OrderedDict
from datetime import datetime, timezone

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "record.json")


def main(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT * FROM picks WHERE status='posted' AND kind IN ('straight','parlay') "
        "AND result IS NOT NULL ORDER BY commence_time").fetchall()
    w = sum(r["result"] == "win" for r in rows)
    l = sum(r["result"] == "loss" for r in rows)
    p = sum(r["result"] == "push" for r in rows)
    staked = sum(r["units"] for r in rows if r["result"] in ("win", "loss"))
    profit = sum(r["profit"] or 0 for r in rows)
    clvs = [r["clv"] for r in rows if r["clv"] is not None]
    months = OrderedDict()
    for r in rows:
        m = (r["commence_time"] or r["created_at"])[:7]
        months[m] = months.get(m, 0) + (r["profit"] or 0)
    recent = [{
        "date": (r["commence_time"] or r["created_at"])[:10],
        "sport": r["sport_title"] or "Parlay", "game": f'{r["away"]} @ {r["home"]}' if r["home"] else "Parlay",
        "pick": r["selection"] + (f' {r["point"]:+g}' if r["point"] is not None and r["market"] == "spreads"
                                  else f' {r["point"]:g}' if r["point"] is not None else ""),
        "market": r["market"] or "parlay", "price": r["price"], "units": r["units"],
        "result": r["result"], "profit": round(r["profit"] or 0, 2), "clv": r["clv"],
    } for r in rows[-25:]][::-1]
    out = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {"wins": w, "losses": l, "pushes": p, "units": round(profit, 2),
                    "roi": round(profit / staked, 4) if staked else 0,
                    "clv": round(sum(clvs) / len(clvs), 4) if clvs else None, "picks": len(rows)},
        "months": [{"month": k, "units": round(v, 2)} for k, v in months.items()],
        "recent": recent,
    }
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    print(f"Wrote {len(rows)} graded picks to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "picks.db")
