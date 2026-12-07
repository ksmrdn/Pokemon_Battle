# Pokémon Battle Arena

Pick any two Pokémon from Gen 1 to Gen 9 (1,025 species plus Mega, regional and other forms) and see who wins a one-on-one battle, how likely it is, and why. A small Flask app on top of a battle engine that follows the game's own rules.

<p align="center">
  <img src="https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/445.png" width="150" alt="Garchomp">
  &nbsp;&nbsp;<b>VS</b>&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/10051.png" width="150" alt="Mega Gardevoir">
</p>
<p align="center"><sub>Garchomp 73% · Mega Gardevoir 27%. Garchomp moves first; both need two hits, and damage rolls decide the rest.</sub></p>

**Headline:** the first version scored 92.0% on the recorded battles, but it had mostly learned "the faster Pokémon wins": Speed carried 95% of the model's weight, and that one rule alone scores 94.0%. Version 2 predicts from the game's battle rules instead. It agrees with 69.7% of the recorded winners, and the gap is in the data: in 1,572 recorded battles where one side's moves could not affect the other at all, the side that could not hit is still listed as the winner 36.9% of the time.

![battle page](./images/app_battle.png)

## How v2 decides a battle

Everything is in [`battle.py`](./battle.py):

| Step | Rule (as in the games) |
|---|---|
| Stats | Level 50, IV 31, EV 0, neutral nature. HP = ⌊(2·base + 31)·50/100⌋ + 60, other stats = ⌊(2·base + 31)·50/100⌋ + 5 |
| Move | Each Pokémon uses its best move of its own type: power 80, physical (Attack vs Defense) or special (Sp. Atk vs Sp. Def), whichever hurts more |
| Damage | Damage formula used since Gen 5, then critical hit (×1.5, chance 1/24), random roll 85–100%, same-type bonus ×1.5, type chart (×0 to ×4) |
| Turn order | The faster Pokémon moves first each turn; equal Speed is a coin flip |
| Result | 2,000 simulated battles per matchup; win chance = share won. If neither side can do damage, it is a draw |

Speed matters here only as it does in the game: it decides who attacks first. A slower Pokémon that knocks the opponent out in fewer hits still wins. Across 19,987 random Gen 1 to 9 matchups, the faster Pokémon wins 68.0% of the time under these rules.

The result is the same whichever side you put each Pokémon on, by construction.

## v1 vs v2

Both checked on `datasets/combats.csv` (50,000 recorded battles, 784 Pokémon), in [`battle_v2.ipynb`](./battle_v2.ipynb), run 2026-12-07.

| | v1 (Gradient Boosting on 12 base stats) | v2 (game rules) |
|---|---|---|
| Learns from the recorded winners | yes | no, uses them only as a check |
| Agreement with the recorded winners | 92.0% (test split) | 69.7% (all 50,000) |
| Share of the decision that is Speed | 95.2% of feature importance | Speed sets move order only |
| Swapping the two inputs changes the winner | 5.7% of test battles | never |
| Explains the result | no | move, effectiveness, hits to knock out, who moves first |
| Pokémon covered | 800 (Gen 1 to 6), exact capitalisation | 1,245 (Gen 1 to 9), any capitalisation, suggestions on typos |
| Runs today | no: the saved model does not load in current scikit-learn | yes |

Baseline: the second Pokémon wins 52.8% of recorded battles.

## What the recorded battles say

The winners in `combats.csv` follow Speed much more than the game does:

- The faster Pokémon wins 93.9% of recorded battles (68.0% under the game rules).
- A Pokémon that is faster but has a base-stat total at least 150 lower still wins 82.7% of 3,260 such battles.
- Type immunity is ignored often: Mega Manectric (Electric) is recorded beating Swampert (Water/Ground), although Electric moves have no effect on Ground types. Across 1,572 battles of this kind, the side that cannot hit is recorded as the winner 36.9% of the time.
- In all 1,328 battles where both Pokémon have the same Speed, the second one wins, so input order decides the result.
- 110 pairs met more than once with different winners.

Where the game rules leave no doubt (99 to 100 points between the two win chances, 38,659 battles), agreement is 74.2%. The notebook lists more examples.

## The app

- Home: two search boxes with autocomplete and a random matchup to start from.
- Battle page: both Pokémon in a split arena, the win-chance meter, a plain-language account of the battle, each side's best move and hits to knock out, and mirrored base stats. Links are shareable (`/battle?a=Charizard&b=Mewtwo`).
- Not-found page: suggestions for each misspelled name, keeping the other one.
- Works on phones.

<p>
  <img src="./images/app_home.png" width="62%" alt="home page">
  <img src="./images/app_mobile.png" width="30%" alt="mobile: Swampert vs Mega Manectric">
</p>

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python poke_app.py           # http://127.0.0.1:2070
```

Artwork loads from PokeAPI's GitHub sprite repository, so the app needs internet access to show images.

## Data

- `data/pokemon_gen1_9.csv`: 1,245 Pokémon and forms (1,025 species), with current types and base stats. Used by the app.
- `data/type_chart.csv`: 324 attacking × defending type multipliers.
- Both are built by `scripts/build_dataset.py` from the CSV tables PokeAPI is generated from ([PokeAPI/pokeapi](https://github.com/PokeAPI/pokeapi), `data/v2/csv`). Cosmetic duplicates with identical types and stats (Gigantamax, Pikachu caps) are dropped.
- `datasets/pokemon.csv` and `datasets/combats.csv`: the original 800 Pokémon and 50,000 recorded battles ([Kaggle](https://www.kaggle.com/sekarmg/pokemon)), used only to evaluate. Row 63 has no name; it is Primeape. `datasets/tests.csv` has no winners, so it cannot be used for evaluation.

## Files

| Path | What |
|---|---|
| `battle.py` | battle engine (stats, damage, simulation) and name search |
| `battle_v2.ipynb` | v1 rebuilt, v2 checked against the recorded battles, Gen 1 to 9 run |
| `analysis/results_v2.json` | every number quoted above |
| `poke_app.py`, `templates/`, `static/` | Flask app |
| `data/`, `scripts/build_dataset.py` | Gen 1 to 9 data and type chart, and the script that builds them |
| `datasets/` | original Kaggle files |
| `poke_battle.ipynb` | the first version, kept as it was |

## Limitations

- No real move sets, abilities, items, natures or status moves. Each Pokémon only uses an 80-power move of its own type, so a Normal-type cannot touch a Ghost-type even where a real set would carry a coverage move. Abilities such as Levitate or Wonder Guard are not modelled.
- One Pokémon each, no switching: this is a one-on-one damage race, not a full battle.
- There are no real battle logs to measure v2 against; the recorded battles do not follow the game's rules, so agreement with them is a check, not an accuracy score.
- The data is a snapshot of PokeAPI; new games need `scripts/build_dataset.py` to be run again.

---

Pokémon and Pokémon character names are trademarks of Nintendo, Creatures Inc. and Game Freak. Data and artwork from [PokeAPI](https://pokeapi.co/). Personal fan project, not affiliated with or endorsed by them.
