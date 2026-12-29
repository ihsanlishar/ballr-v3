# Ballr

[ballr-app.com](https://ballr-app.com) · [Performance](https://ballr-app.com/performance)

Ballr estimates the chances of a home win, draw and away win for upcoming Premier League, La Liga and Champions League matches. I built it to compare football forecasts with the results that follow. The project is under active development.

Match pages show recent form, possible scores and Polymarket prices when fresh quotes are available. The Performance page compares forecasts saved before kickoff with completed matches.

## Run locally

Use Python 3.14 and a [football-data.org](https://www.football-data.org/) API key with access to the three competitions. From the repository root, run the following commands.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Skip the copy if you already have a local `.env`. Set `FOOTBALL_DATA_API_KEY` in that file, then run `python api.py` and open [localhost:5051](http://localhost:5051).

The first run creates a SQLite database and fetches match history in the background. Predictions can return HTTP 503 until the selected league has completed matches and a recent successful sync. See [.env.example](.env.example) for optional settings.

## How the app fits together

Flask serves the JSON API and plain HTML, CSS and JavaScript from `static/`. There is no frontend build step. Gunicorn starts the app through `wsgi.py`. One worker owns the background jobs so additional processes don't duplicate the feeds.

| Code | Responsibility |
| --- | --- |
| `data/`, `results_refresh.py` | Fetch football-data.org fixtures and results using Requests and update SQLite |
| `database.py`, `db_maintenance.py`, `storage_guard.py` | Initialize tables, prune old quotes and limit optional writes under storage pressure |
| `models/`, `predictions.py` | Build team ratings and goal profiles, run simulations with NumPy and cache predictions by results revision |
| `markets/` | Match Polymarket events to fixtures and read recent bid/ask midpoints from the WebSocket feed |
| `performance.py`, `diagnostics.py` | Save pre-match forecasts and compare them with final results |
| `analysis/`, `scripts/` | Run offline backtests, team name diagnostics and operations checks |

Railway uses `gunicorn --config gunicorn.conf.py wsgi:app` and checks `/ready`. Mount storage at `/data` and set `BALLR_DB_PATH=/data/ballr.db`. The local and Railway entry points use the same application.

## Prediction method

The default model is `elo-mc-v1`. Teams start at 1,500 Elo points. The home team gets a 50-point adjustment when computing the expected result. Each completed game updates the ratings using a K-factor of 20.

For an Elo expectation E, the simulator draws 50,000 margins from a normal distribution with mean 4 × (E − 0.5) and standard deviation 1.3. A margin within 0.55 of zero counts as a draw. The sign of the remaining margins determines the winner. The API seeds the simulation from the ratings and model version so identical inputs give repeatable forecasts.

A separate Poisson model estimates scorelines from past goals, venue, opponent strength and form. Its expected goals come from match results, without shot-level data. The low-score correction defaults to zero. Neither the score grid nor market prices determine the default win probabilities.

## Evaluation and limitations

Every five minutes the archive checks for matches starting within 24 hours. It keeps the first eligible forecast per match. Performance scores the active model version and excludes finished fixtures whose teams or kickoff changed. The archive can cover only part of a season.

Accuracy measures how often the most likely result happened. Brier score and log loss measure the probabilities assigned to outcomes. The [diagnostics guide](docs/prediction-diagnostics.md) explains the baselines and saved inputs.

Lineups and injuries are absent. Missing history limits estimates for new teams. The weights are hand-selected. Historical backtests can use results that would have been unavailable at forecast time, especially for overlapping games.

## Checks

Use the activated Python environment and Node.js 22 for the frontend tests.

```sh
python -m unittest discover -s tests
node --test tests/frontend.test.cjs
```

The tests use temporary databases and mocked providers. Frontend tests use a simulated DOM. For historical runs, point `BALLR_DB_PATH` at a copy of the dataset and run `python backtest.py` or `python backtest_scoreline.py`.
