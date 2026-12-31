# This file checks saved predictions against the results supplied by performance.py.
# It sets aside unfinished matches and excludes fixtures whose teams or kickoff changed.
# Accuracy is the share of matches where the most likely outcome was correct.
# The Brier score adds up squared errors across all three probabilities per match.
# Log loss penalizes giving the actual result a very low probability.
# We also group probabilities in 10-point percentage bands to see how often
# each outcome happened compared with how often we expected it.
# The report includes overall scores and keeps only the latest 50 matches
# and 50 misses for review so the lists stay small.
"""Streaming evaluation of immutable forecasts; no provider calls or model fitting."""
import json
import math
from collections import deque

LABELS = ('Home win', 'Draw', 'Away win')
AUDIT_LIMIT = 50


def group():
    return {'count': 0, 'correct': 0, 'confidence_sum': 0., 'brier_sum': 0.}


def finish(value):
    n = value['count']
    return {'count': n, 'correct': value['correct'],
            'accuracy': value['correct'] / n if n else None,
            'confidence': value['confidence_sum'] / n if n else None,
            'brier': value['brier_sum'] / n if n else None}


def evaluate(rows, league, version):
    """Rows are ordered by kickoff; only the latest 50 audits are retained in RAM."""
    total = group()
    confident_count = confident_correct = 0
    recorded = excluded = pending = 0
    first = last = None
    log_loss = baseline_brier = baseline_loss = baseline_correct = home_correct = 0
    months = {}
    confidence = [group() for _ in range(10)]
    calibration = [dict(count=0, predicted_sum=0., observed_sum=0) for _ in range(10)]
    matrix = [[0] * 3 for _ in range(3)]
    audits = deque(maxlen=AUDIT_LIMIT)
    misses = deque(maxlen=AUDIT_LIMIT)
    for row in rows:
        recorded += 1
        first = min(first, row[5]) if first else row[5]
        last = max(last, row[5]) if last else row[5]
        if row[13] != 'FINISHED' or row[14] is None or row[15] is None:
            pending += 1
            continue
        if (row[4], row[2], row[3]) != (row[16], row[17], row[18]):
            excluded += 1
            continue
        outcome = 0 if row[14] > row[15] else 1 if row[14] == row[15] else 2
        probs, baseline = row[7:10], row[10:13]
        # Preserve historical scoring: exact ties resolve home, then draw, then away.
        pick = max(range(3), key=lambda i: probs[i])
        pick_confidence = probs[pick]
        correct = int(pick == outcome)
        if pick_confidence >= 0.5:
            confident_count += 1
            confident_correct += correct
        brier = sum((p - int(i == outcome)) ** 2 for i, p in enumerate(probs))
        loss = -math.log(max(1e-15, probs[outcome]))
        log_loss += loss
        baseline_loss -= math.log(max(1e-15, baseline[outcome]))
        baseline_brier += sum((p - int(i == outcome)) ** 2 for i, p in enumerate(baseline))
        baseline_correct += int(max(range(3), key=lambda i: baseline[i]) == outcome)
        home_correct += int(outcome == 0)
        matrix[outcome][pick] += 1
        bucket = min(9, int(pick_confidence * 10))
        for value in (total, months.setdefault(row[4][:7], group()), confidence[bucket]):
            value['count'] += 1
            value['correct'] += correct
            value['confidence_sum'] += pick_confidence
            value['brier_sum'] += brier
        for i, p in enumerate(probs):
            value = calibration[min(9, int(p * 10))]
            value['count'] += 1
            value['predicted_sum'] += p
            value['observed_sum'] += int(i == outcome)
        snapshot = json.loads(row[19]) if len(row) > 19 and row[19] else None
        audit = dict(match_id=row[0], home=row[2], away=row[3], kickoff=row[4],
                     recorded_at=row[5], model_version=row[6], probabilities=list(probs),
                     pick=LABELS[pick], actual=LABELS[outcome], score=f'{row[14]}–{row[15]}',
                     correct=bool(correct), brier=brier, log_loss=loss, snapshot=snapshot)
        audits.append(audit)
        if not correct:
            misses.append(audit)
    n = total['count']
    divide = lambda value: value / n if n else None
    return dict(league=league, model_version=version, recorded=recorded, evaluated=n,
                excluded=excluded, pending=pending, accuracy=divide(total['correct']),
                confidence_at_least_50=dict(
                    count=confident_count,
                    accuracy=confident_correct / confident_count if confident_count else None,
                ),
                brier=divide(total['brier_sum']), baseline_brier=divide(baseline_brier),
                log_loss=divide(log_loss), baseline_log_loss=divide(baseline_loss),
                baseline_accuracy=divide(baseline_correct), home_baseline_accuracy=divide(home_correct),
                first_recorded=first, last_recorded=last,
                monthly=[dict(month=k, **finish(v)) for k, v in sorted(months.items())],
                confidence=[dict(range=f'{i*10}–{(i+1)*10}%', **finish(v)) for i,v in enumerate(confidence) if v['count']],
                outcomes=[dict(outcome=label, actual=sum(matrix[i]),
                               predicted=sum(row[i] for row in matrix), correct=matrix[i][i],
                               recall=matrix[i][i]/sum(matrix[i]) if sum(matrix[i]) else None)
                          for i,label in enumerate(LABELS)],
                confusion=matrix, recent_matches=list(reversed(audits)), recent_misses=list(reversed(misses)),
                calibration=[dict(range=f'{i*10}–{(i+1)*10}%', count=b['count'],
                                  predicted=b['predicted_sum']/b['count'] if b['count'] else None,
                                  observed=b['observed_sum']/b['count'] if b['count'] else None)
                             for i,b in enumerate(calibration)])
