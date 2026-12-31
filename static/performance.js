'use strict';
const byId = id => document.getElementById(id);
let controller;
let generation = 0;
let currentReport = null;
const pct = value => value == null ? '—' : `${(value * 100).toFixed(1)}%`;
const wholePct = new Intl.NumberFormat(undefined, {style: 'percent'});
function renderAccuracy(valueId, barId, accuracy) {
  byId(valueId).textContent = pct(accuracy);
  const bar = byId(barId);
  bar.hidden = accuracy == null;
  bar.value = accuracy ?? 0;
}
function pickCount(accuracy, count, emptyMessage) {
  return accuracy == null ? emptyMessage : `${Math.round(accuracy * count)} correct out of ${count}`;
}
function renderOverview(data) {
  const confident = data.confidence_at_least_50;
  renderAccuracy('accuracy', 'accuracy-bar', data.accuracy);
  renderAccuracy('confident-accuracy', 'confident-accuracy-bar', confident?.accuracy);
  byId('evaluated').textContent = pickCount(data.accuracy, data.evaluated, 'No picks evaluated yet');
  byId('confident-evaluated').textContent = pickCount(confident?.accuracy, confident?.count,
    confident ? 'No evaluated picks reached 50% confidence' : 'Confidence breakdown unavailable');
  byId('confidence-coverage').textContent = confident?.count > 0 && data.evaluated > 0
    ? `${wholePct.format(confident.count / data.evaluated)} of all evaluated picks` : '';
  byId('baseline-match-count').textContent = data.evaluated
    ? `Correct picks on the same ${data.evaluated} ${data.evaluated === 1 ? 'match' : 'matches'}`
    : 'The comparison will appear once matches are evaluated.';
  renderAccuracy('baseline-ballr-accuracy', 'baseline-ballr-bar', data.accuracy);
  renderAccuracy('baseline-home-accuracy', 'baseline-home-bar', data.home_baseline_accuracy);
}
async function loadPerformance() {
  const current = ++generation;
  if (controller) controller.abort();
  controller = new AbortController();
  const activeController = controller;
  const timer = setTimeout(() => activeController.abort(), 30000);
  byId('performance-content').hidden = true;
  byId('performance-retry').hidden = true;
  byId('performance-message').textContent = 'Loading performance…';
  try {
    const response = await fetch(`/api/performance?league=${encodeURIComponent(byId('performance-league').value)}`, {signal: activeController.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Performance is temporarily unavailable.');
    if (current !== generation) return;
    byId('performance-message').textContent = data.evaluated
      ? `${data.pending} forecasts awaiting results; ${data.excluded} excluded. ${data.evaluated < 100 ? 'Early sample — too small to draw strong conclusions.' : ''}`
      : `No completed predictions to evaluate yet. ${data.pending} forecasts awaiting results. This page will fill in as matches finish.`;
    renderOverview(data);
    byId('brier').textContent = data.brier == null ? '—' : data.brier.toFixed(3);
    byId('baseline').textContent = data.baseline_brier == null ? '—' : data.baseline_brier.toFixed(3);
    byId('model-version').textContent = `Model version: ${data.model_version}. Scores on this page apply only to this version.`;
    byId('performance-range').textContent = data.first_recorded ? `Forecasts recorded ${new Date(data.first_recorded).toLocaleDateString()} – ${new Date(data.last_recorded).toLocaleDateString()}.` : '';
    const table = byId('calibration');
    table.replaceChildren();
    for (const bucket of data.calibration) {
      const row = document.createElement('tr');
      for (const value of [bucket.range, bucket.count, pct(bucket.predicted), pct(bucket.observed)]) {
        const cell = document.createElement('td');
        cell.textContent = value;
        row.appendChild(cell);
      }
      table.appendChild(row);
    }
    currentReport = data;
    renderDiagnostics(data);
    byId('performance-content').hidden = false;
  } catch (error) {
    if (current !== generation) return;
    byId('performance-message').textContent = error.name === 'AbortError' ? 'Request timed out. Please retry.' : error.message;
    byId('performance-retry').hidden = false;
  } finally { clearTimeout(timer); }
}
const number = value => value == null ? '—' : value.toFixed(3);
function fillTable(id, rows) {
  const body = byId(id);
  body.replaceChildren();
  for (const values of rows) {
    const row = document.createElement('tr');
    for (const value of values) {
      const cell = document.createElement('td');
      cell.textContent = value;
      row.appendChild(cell);
    }
    body.appendChild(row);
  }
}
function renderDiagnostics(data) {
  fillTable('baseline-comparison', [
    ['Ballr', pct(data.accuracy), number(data.brier), number(data.log_loss)],
    ['Past league results', pct(data.baseline_accuracy), number(data.baseline_brier), number(data.baseline_log_loss)],
    ['Always home win', pct(data.home_baseline_accuracy), '—', '—'],
  ]);
  fillTable('monthly-results', (data.monthly || []).map(v => [v.month, v.count, v.correct, pct(v.accuracy), number(v.brier)]));
  fillTable('outcome-results', (data.outcomes || []).map(v => [v.outcome, v.actual, v.predicted, v.correct, pct(v.recall)]));
  fillTable('confusion-results', (data.confusion || []).map((v, i) => [['Home win', 'Draw', 'Away win'][i], ...v]));
  fillTable('confidence-results', (data.confidence || []).map(v => [v.range, v.count, pct(v.confidence), pct(v.accuracy)]));
  renderAudits();
}
function renderAudits() {
  const container = byId('match-audits');
  container.replaceChildren();
  const matches = (byId('audit-filter').value === 'all' ? currentReport?.recent_matches : currentReport?.recent_misses) || [];
  if (!matches.length) {
    const empty = document.createElement('p');
    empty.textContent = 'No evaluated matches in this view.';
    container.appendChild(empty);
  }
  for (const match of matches) {
    const item = document.createElement('details');
    item.className = 'audit-match';
    const heading = document.createElement('summary');
    heading.textContent = `${match.home} ${match.score} ${match.away} · ${match.correct ? 'Correct' : 'Miss'}`;
    item.appendChild(heading);
    const add = text => {
      const p = document.createElement('p');
      p.textContent = text;
      item.appendChild(p);
    };
    add(`Kickoff: ${new Date(match.kickoff).toLocaleString()} · Saved: ${new Date(match.recorded_at).toLocaleString()}`);
    add(`Pick: ${match.pick} · Result: ${match.actual} · Model: ${match.model_version}`);
    add(`Home ${pct(match.probabilities[0])} · Draw ${pct(match.probabilities[1])} · Away ${pct(match.probabilities[2])}`);
    add(`Brier: ${number(match.brier)} · Log loss: ${number(match.log_loss)}`);
    const snap = match.snapshot;
    if (snap) {
      add(`Saved Elo: ${snap.home_rating ?? '—'} / ${snap.away_rating ?? '—'} · Ratings known: ${snap.home_rating_known ? 'home yes' : 'home no'}, ${snap.away_rating_known ? 'away yes' : 'away no'}`);
      add(`Recent form: ${snap.home_form ?? '—'} / ${snap.away_form ?? '—'} · Projected goals: ${snap.home_xg ?? '—'} / ${snap.away_xg ?? '—'}`);
      add(`Results last synced: ${snap.last_results_sync ? new Date(snap.last_results_sync).toLocaleString() : 'Unavailable'} · Stale at capture: ${snap.results_stale == null ? 'unknown' : snap.results_stale ? 'yes' : 'no'}`);
      add(snap.input_note);
    } else {
      add('Input snapshot unavailable: captured before diagnostics began, or outside snapshot retention. The original probabilities are preserved.');
    }
    container.appendChild(item);
  }
}
byId('audit-filter').addEventListener('change', renderAudits);
byId('performance-league').addEventListener('change', loadPerformance);
byId('performance-retry').addEventListener('click', loadPerformance);
loadPerformance();
