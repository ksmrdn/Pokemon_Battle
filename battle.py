"""Pokemon battle engine (v2): who wins a one-on-one battle, from the game's own rules.

Shared by battle_v2.ipynb (evaluation) and poke_app.py (Flask app).

Game rules used
- Stats at level 50, IV 31, EV 0, neutral nature (the usual level-50 battle setting):
    HP    = floor((2 * base + 31) * 50 / 100) + 60
    other = floor((2 * base + 31) * 50 / 100) + 5
- Damage formula used since Gen 5:
    floor(floor(floor(2 * 50 / 5 + 2) * power * A / D) / 50) + 2,
  then critical hit (x1.5, chance 1/24), random factor 85-100%, STAB (x1.5)
  and type effectiveness (type_chart.csv, 0 / 0.25 / 0.5 / 1 / 2 / 4).
  A / D is Attack / Defense for a physical move, Sp. Atk / Sp. Def for a special one.
  Rounding is simplified to floor after each step; a hit that is not immune does at least 1.
- Speed decides who moves first each turn; a Speed tie is a coin flip, as in the games.

Simplifications (no move, ability or item data)
- Each Pokemon uses its best same-type move: power 80, 100% accuracy, physical or
  special, whichever hurts the opponent more. No coverage moves, so a Normal-type
  cannot touch a Ghost-type.
- No abilities, items, status moves, stat changes or switching.
- Win chance = share of simulated battles won (Monte Carlo over damage rolls and
  critical hits). A battle where neither side can do damage, or that lasts more
  than MAX_TURNS turns, is a draw.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "pokemon_gen1_9.csv"      # Gen 1 to 9, built by scripts/build_dataset.py
LEGACY = BASE / "datasets" / "pokemon.csv"        # 800 rows used to generate combats.csv
CHART = BASE / "data" / "type_chart.csv"
STATS = ["HP", "Attack", "Defense", "Sp. Atk", "Sp. Def", "Speed"]
ARTWORK = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{}.png"

LEVEL, IV, POWER, STAB, CRIT, CRIT_RATE = 50, 31, 80, 1.5, 1.5, 1 / 24
MAX_TURNS = 200
SIMS = 2000


# ---------------------------------------------------------------- data
def load(csv_path: Path | None = None) -> pd.DataFrame:
    """Gen 1-9 data (default) or the original 800-row datasets/pokemon.csv, same columns."""
    path = csv_path or DATA
    df = pd.read_csv(path, keep_default_na=False, na_values=[""])
    if "pokeapi_id" not in df.columns:                    # original Kaggle file
        df = df.set_index("#", drop=False)
        df["Name"] = df["Name"].fillna("Primeape")          # row 63 has no name
        df["display"] = df["Name"]
        df["artwork"] = ""
    else:
        df["display"] = df["Name"]
        df["artwork"] = df["pokeapi_id"].map(ARTWORK.format)
    df["Type 2"] = df["Type 2"].fillna("")
    df["Legendary"] = df["Legendary"].astype(bool)
    return df


def type_chart(path: Path = CHART) -> dict[tuple[str, str], float]:
    t = pd.read_csv(path)
    return {(a, d): float(f) for a, d, f in t[["attacker", "defender", "factor"]].itertuples(index=False)}


def level_stats(df: pd.DataFrame) -> pd.DataFrame:
    core = np.floor((2 * df[STATS].to_numpy(float) + IV) * LEVEL / 100)
    out = pd.DataFrame(core + 5, columns=STATS, index=df.index)
    out["HP"] = core[:, 0] + LEVEL + 10
    return out


# ---------------------------------------------------------------- damage
class Engine:
    def __init__(self, df: pd.DataFrame, chart: dict | None = None):
        self.df = df
        self.chart = chart or type_chart()
        self.lv = level_stats(df)
        self.types = [[t for t in (a, b) if t] for a, b in zip(df["Type 1"], df["Type 2"])]
        self.pos = {k: i for i, k in enumerate(df.index)}

    def effectiveness(self, move_type: str, defender_types: list[str]) -> float:
        f = 1.0
        for d in defender_types:
            f *= self.chart.get((move_type, d), 1.0)
        return f

    def best_move(self, i: int, j: int) -> dict:
        """Best same-type move of row i against row j (positional indices)."""
        a, d = self.lv.iloc[i], self.lv.iloc[j]
        best = None
        for t in self.types[i]:
            eff = self.effectiveness(t, self.types[j])
            for cat, A, D in (("physical", a["Attack"], d["Defense"]), ("special", a["Sp. Atk"], d["Sp. Def"])):
                base = np.floor(np.floor(np.floor(2 * LEVEL / 5 + 2) * POWER * A / D) / 50) + 2
                expected = base * 0.925 * STAB * eff
                if best is None or expected > best["expected"]:
                    best = {"type": t, "category": cat, "base": float(base), "effectiveness": eff, "expected": float(expected)}
        return best

    # vectorised over many pairs (positional index arrays); same choice as best_move
    def best_moves(self, i: np.ndarray, j: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        names = sorted({a for a, _ in self.chart} | {d for _, d in self.chart})
        ti = {t: k for k, t in enumerate(names)}
        M = np.ones((len(names), len(names)))
        for (a, d), f in self.chart.items():
            M[ti[a], ti[d]] = f
        t1 = np.array([ti[ts[0]] for ts in self.types])
        t2 = np.array([ti[ts[1]] if len(ts) > 1 else -1 for ts in self.types])
        lv = self.lv
        eff_of = lambda at: M[at, t1[j]] * np.where(t2[j] >= 0, M[at, np.maximum(t2[j], 0)], 1.0)
        best_e = np.full(len(i), -1.0); best_b = np.zeros(len(i)); best_eff = np.zeros(len(i))
        for at, ok in ((t1[i], np.ones(len(i), bool)), (np.maximum(t2[i], 0), t2[i] >= 0)):
            eff = eff_of(at)
            for A, D in (("Attack", "Defense"), ("Sp. Atk", "Sp. Def")):
                base = np.floor(np.floor(np.floor(2 * LEVEL / 5 + 2) * POWER * lv[A].to_numpy()[i] / lv[D].to_numpy()[j]) / 50) + 2
                exp = base * 0.925 * STAB * eff
                better = ok & (exp > best_e)
                best_e = np.where(better, exp, best_e); best_b = np.where(better, base, best_b); best_eff = np.where(better, eff, best_eff)
        return best_b, best_eff

    # ------------------------------------------------------------ battle
    def simulate(self, i: np.ndarray, j: np.ndarray, sims: int = SIMS, seed: int | None = None) -> dict:
        """Win, loss and draw probability of i against j, plus median hits each side needs."""
        i, j = np.asarray(i), np.asarray(j)
        base_ij, eff_ij = self.best_moves(i, j)
        base_ji, eff_ji = self.best_moves(j, i)
        hp, spe = self.lv["HP"].to_numpy(), self.lv["Speed"].to_numpy()
        rng = np.random.default_rng(seed)
        k_ij = _hits_to_ko(base_ij, eff_ij, hp[j], sims, rng)
        k_ji = _hits_to_ko(base_ji, eff_ji, hp[i], sims, rng)
        first = np.where((spe[i] == spe[j])[:, None], rng.random((len(i), sims)) < 0.5, (spe[i] > spe[j])[:, None])
        draw = (k_ij > MAX_TURNS) & (k_ji > MAX_TURNS)
        win = ~draw & np.where(first, k_ij <= k_ji, k_ij < k_ji)
        lose = ~draw & ~win
        return {"win": win.mean(1), "lose": lose.mean(1), "draw": draw.mean(1),
                "hits_ij": np.median(np.minimum(k_ij, MAX_TURNS + 1), 1),
                "hits_ji": np.median(np.minimum(k_ji, MAX_TURNS + 1), 1),
                "eff_ij": eff_ij, "eff_ji": eff_ji}

    def battle(self, i: int, j: int, sims: int = SIMS) -> dict:
        """One matchup for the app. Symmetric: battle(a, b) mirrors battle(b, a)."""
        lo, hi = sorted((i, j))
        key = f"{self.df['Name'].iloc[lo]}|{self.df['Name'].iloc[hi]}"
        r = self.simulate(np.array([lo]), np.array([hi]), sims, seed=zlib.crc32(key.encode()))
        p_lo, p_hi = float(r["win"][0]), float(r["lose"][0])
        p_i, p_j = (p_lo, p_hi) if i == lo else (p_hi, p_lo)
        h_lo, h_hi = float(r["hits_ij"][0]), float(r["hits_ji"][0])   # hits lo needs, hits hi needs
        h_i, h_j = (h_lo, h_hi) if i == lo else (h_hi, h_lo)
        return {"p_a": p_i, "p_b": p_j, "draw": float(r["draw"][0]),
                "move_a": self.best_move(i, j), "move_b": self.best_move(j, i),
                "hits_a": h_i, "hits_b": h_j,
                "speed_a": float(self.lv["Speed"].iloc[i]), "speed_b": float(self.lv["Speed"].iloc[j]),
                "hp_a": float(self.lv["HP"].iloc[i]), "hp_b": float(self.lv["HP"].iloc[j])}


def _hits_to_ko(base, eff, hp, sims, rng):
    """Number of hits each simulated battle needs to bring hp to 0 (MAX_TURNS + 1 = never)."""
    n = len(base)
    k = np.full((n, sims), MAX_TURNS + 1)
    left = np.repeat(hp[:, None].astype(float), sims, axis=1)
    alive = (eff > 0)[:, None] & np.ones((n, sims), bool)
    for turn in range(1, MAX_TURNS + 1):
        if not alive.any():
            break
        crit = np.where(rng.random((n, sims)) < CRIT_RATE, CRIT, 1.0)
        roll = rng.integers(85, 101, size=(n, sims)) / 100
        d = np.floor(base[:, None] * crit)
        d = np.floor(d * roll)
        d = np.floor(d * STAB)
        d = np.maximum(np.floor(d * eff[:, None]), 1)
        left = np.where(alive, left - d, left)
        done = alive & (left <= 0)
        k[done] = turn
        alive &= ~done
    return k


# ---------------------------------------------------------------- search
def norm(text: str) -> str:
    """'Mr. Mime' -> 'mrmime', 'Flabébé' -> 'flabebe'."""
    text = text.lower().replace("♀", "f").replace("♂", "m")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text)


class Search:
    def __init__(self, df: pd.DataFrame):
        self.index: dict[str, int] = {}
        for col in ["display", "species"]:
            if col in df:
                for i, v in enumerate(df[col]):
                    self.index.setdefault(norm(v), i)
        self.keys = list(self.index)

    def find(self, q: str) -> int | None:
        return self.index.get(norm(q or ""))

    def suggest(self, q: str, n: int = 6) -> list[int]:
        key = norm(q or "")
        if not key:
            return []
        hits = [self.index[k] for k in self.keys if k.startswith(key)]
        hits += [self.index[k] for k in difflib.get_close_matches(key, self.keys, n=n * 2, cutoff=0.6)]
        out: list[int] = []
        for i in hits:
            if i not in out:
                out.append(i)
        return out[:n]
