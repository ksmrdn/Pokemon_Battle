"""Pokemon Battle Arena: pick two Pokemon, see who wins and why.

The battle rules live in battle.py; evaluation in battle_v2.ipynb.
Run:  python poke_app.py   then open http://127.0.0.1:2070
"""
import json
import random
from pathlib import Path

from flask import Flask, redirect, render_template, request, url_for

from battle import MAX_TURNS, SIMS, STATS, Engine, Search, load

BASE = Path(__file__).resolve().parent
DF = load()
ENGINE = Engine(DF)
SEARCH = Search(DF)
RESULTS = json.loads((BASE / "analysis" / "results_v2.json").read_text())
STAT_MAX = {s: int(DF[s].max()) for s in STATS}
NAMES = sorted(DF["display"])

app = Flask(__name__)


@app.context_processor
def globals_():
    return {"names": NAMES, "sims": SIMS}


def card(i):
    r = DF.iloc[i]
    return {"name": r["display"], "dex": int(r["#"]), "types": [t for t in (r["Type 1"], r["Type 2"]) if t],
            "gen": int(r["Generation"]), "legendary": bool(r["Legendary"]), "mythical": bool(r["Mythical"]),
            "artwork": r["artwork"], "total": int(r["Total"]),
            "stats": [{"label": s, "value": int(r[s]), "pct": round(100 * r[s] / STAT_MAX[s])} for s in STATS]}


def effect_label(e):
    if e == 0:
        return "no effect"
    if e >= 2:
        return f"super effective ×{e:g}"
    if e < 1:
        return f"not very effective ×{e:g}"
    return "normal damage ×1"


def story(a, b, o):
    """Plain-language account of the simulated battle."""
    lines = []
    can_a, can_b = o["move_a"]["effectiveness"] > 0, o["move_b"]["effectiveness"] > 0
    if not can_a and not can_b:
        return [f"Neither can hurt the other with its own type: {a['name']}'s {o['move_a']['type']} moves and "
                f"{b['name']}'s {o['move_b']['type']} moves have no effect. The battle is a draw."]
    for x, y, m, can in ((a, b, o["move_a"], can_a), (b, a, o["move_b"], can_b)):
        if not can:
            lines.append(f"{x['name']}'s {m['type']} moves have no effect on {y['name']}.")
    if o["speed_a"] == o["speed_b"]:
        lines.append(f"Both have {o['speed_a']:g} Speed at level 50, so who moves first is a coin flip each turn.")
    else:
        f, s, fs, ss = (a, b, o["speed_a"], o["speed_b"]) if o["speed_a"] > o["speed_b"] else (b, a, o["speed_b"], o["speed_a"])
        lines.append(f"{f['name']} moves first: Speed {fs:g} against {ss:g} at level 50.")
    if can_a != can_b:
        x, y, h = (a, b, o["hits_a"]) if can_a else (b, a, o["hits_b"])
        lines.append(f"{x['name']} needs {h:g} hit{'s' if h != 1 else ''} to knock out {y['name']}, who cannot hit back.")
    if can_a and can_b:
        lines.append(f"Typical battle: {a['name']} needs {o['hits_a']:g} hit{'s' if o['hits_a'] != 1 else ''} to knock out "
                     f"{b['name']}; {b['name']} needs {o['hits_b']:g}.")
    p = max(o["p_a"], o["p_b"])
    if 0.02 < p < 0.98 and can_a and can_b:
        lines.append("Damage rolls and critical hits decide how often each side gets there first.")
    return lines


@app.route("/")
def home():
    a, b = random.sample(range(len(DF)), 2)
    return render_template("home.html", a=card(a), b=card(b), results=RESULTS)


@app.route("/battle")
def battle():
    qa, qb = (request.args.get("a") or "").strip(), (request.args.get("b") or "").strip()
    if not qa or not qb:
        return redirect(url_for("home"))
    ia, ib = SEARCH.find(qa), SEARCH.find(qb)
    if ia is None or ib is None:
        miss = {"a": None if ia is not None else {"query": qa, "suggestions": [card(k) for k in SEARCH.suggest(qa)]},
                "b": None if ib is not None else {"query": qb, "suggestions": [card(k) for k in SEARCH.suggest(qb)]}}
        return render_template("notfound.html", qa=qa, qb=qb, miss=miss), 404
    a, b = card(ia), card(ib)
    if ia == ib:
        return render_template("battle.html", a=a, b=b, same=True)
    o = ENGINE.battle(ia, ib)
    side = lambda m, hits: {**m, "label": effect_label(m["effectiveness"]),
                            "hits": None if hits > MAX_TURNS else int(hits)}
    return render_template("battle.html", a=a, b=b, same=False, o=o,
                           move_a=side(o["move_a"], o["hits_a"]), move_b=side(o["move_b"], o["hits_b"]),
                           story=story(a, b, o),
                           pa=round(o["p_a"] * 100), pb=round(o["p_b"] * 100), pd=round(o["draw"] * 100))


@app.route("/random")
def surprise():
    a, b = random.sample(range(len(DF)), 2)
    return redirect(url_for("battle", a=DF["display"].iloc[a], b=DF["display"].iloc[b]))


@app.route("/result", methods=["GET", "POST"])
def legacy():
    """v1 URL: keep old links working."""
    return redirect(url_for("battle", a=request.values.get("pokemon1", ""), b=request.values.get("pokemon2", "")))


@app.errorhandler(404)
def not_found(_):
    return render_template("notfound.html", qa="", qb="", miss=None), 404


if __name__ == "__main__":
    app.run(debug=False, port=2070)
