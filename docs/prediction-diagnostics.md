# Prediction diagnostics

The Performance page evaluates retained forecasts for the active model version, per league. It does not claim full-season coverage or add forecasts retroactively. Dates describe recording coverage; monthly results use kickoff month. Each sample count is shown. Exact probability ties retain the original home/draw/away tie-break rule.

- Accuracy: highest-probability result matched the final home/draw/away outcome.
- Brier: sum of squared errors over the three outcomes, averaged over matches; lower is better (0–2).
- Log loss: negative natural log of the probability given to the result, clipped at 1e-15 to keep zero-probability losses finite; lower is better.
- Baselines: historical league frequencies saved with each forecast, and always choosing home. Comparisons use the same evaluated matches. No market baseline is claimed because historical market snapshots were not saved.
- Outcome table: actual counts, picks, correct picks, and recall (correct / actual). Confusion rows are actual results; columns are predictions.
- Confidence groups: one top pick per match. Calibration: three outcome probabilities per match. These are distinct denominators.

Diagnostics expose associations, not causal explanations. The outcome model is unchanged. In elo-mc-v1, Elo ratings drive outcomes; form and projected goals are context rather than independent outcome inputs. The projected goals are model estimates, not observed shot-based xG.

## Storage and compatibility

Startup adds `prediction_snapshots` idempotently without altering `prediction_archive`. One compact snapshot is saved in the same transaction as a new forecast, never backfilled or overwritten. It contains exact cached input ratings where available, known-rating flags, form, projected goals, data revision and results sync metadata. No provider payloads or credentials are saved. Keep the existing archive and volume; no reset is needed.

Payloads are limited to 2,048 bytes and snapshots to the latest 5,000 across leagues (up to ~10 MB of payload, plus SQLite overhead). Pruning removes only diagnostic snapshots, not predictions. Existing optional-write storage guards still apply. Reports stream database rows and return at most 50 recent evaluated matches and 50 recent misses. Backup export includes snapshots, accepts pre-upgrade databases, and verifies table copies row by row instead of holding two full copies in RAM.

The first historical reports appear immediately on deployment. Input audits become available as new pre-kickoff forecasts are captured. Existing forecasts correctly show missing snapshots.

## Validation

Use `python -m unittest discover -s tests` and `node --test tests/frontend.test.cjs`. The shared test environment selects temporary storage before importing app configuration. Tests cover hand-calculated metrics, missing data, exclusions, zero probabilities, confidence boundaries, retention, immutable snapshots, new/legacy backups, and safe frontend rendering.

The next modeling step is a separate chronological evaluation with a frozen baseline and an untouched later period. This update does not activate a candidate model, alter probabilities, or guarantee higher accuracy.
