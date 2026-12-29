"""Forward-only V1 vs V2 comparisons. No external calls or additional workers."""
from contextlib import closing
from datetime import datetime, timezone
from math import exp

from database import connect

VERSION = 'v2-results-1'


def probabilities(conn, match_id, league, home, away, kickoff, base, now):
    fixture = conn.execute("""SELECT season FROM matches
        WHERE id=? AND competition=? AND home_team=? AND away_team=? AND utc_date=?
        AND status IN ('TIMED','SCHEDULED')""", (match_id, league, home, away, kickoff)).fetchone()
    if not fixture or fixture[0] is None:
        return None
    season = fixture[0]
    rows = conn.execute("""SELECT season,home_team,away_team,home_score,away_score
        FROM matches WHERE competition=? AND season IN (?,?) AND status='FINISHED'
        AND home_score IS NOT NULL AND away_score IS NOT NULL AND utc_date < ?
        ORDER BY utc_date,id""", (league, season-1, season, now.date().isoformat()))
    recent = {home: [], away: []}
    margin = {home: 0, away: 0}
    games = {home: 0, away: 0}
    total = draws = 0
    for year, h, a, x, y in rows:
        total += 1
        draws += x == y
        for team, diff in ((h,x-y),(a,y-x)):
            if team in recent:
                recent[team].append(x == y)
                if year < season:
                    games[team] += 1
                    margin[team] += diff
    if not total:
        return None
    # Frozen strong profile with unavailable shot and xG adjustments set to zero.
    strength = {t: margin[t] / (games[t]+8) for t in recent}
    shift = .10 * (strength[home]-strength[away])
    h, d, a = base
    h *= exp(shift/2)
    a *= exp(-shift/2)
    last = recent[home][-10:] + recent[away][-10:]
    rate = (sum(last) + 20*(draws+5)/(total+20)) / (len(last)+20)
    draw = .25*d/(h+d+a) + .75*rate
    share = h/(h+a) if h+a else .5
    return share*(1-draw), draw, (1-share)*(1-draw)


def report(db_path, league=None):
    now = datetime.now(timezone.utc)
    upcoming, results, trend = [], [], []
    counts = dict(both=0, neither=0, v1=0, v2=0)
    error = [0., 0.]
    query = """SELECT p.competition,p.home_team,p.away_team,p.kickoff,p.recorded_at,
        p.home_prob,p.draw_prob,p.away_prob,b.home_prob,b.draw_prob,b.away_prob,
        m.status,m.home_score,m.away_score
        FROM beta_forecasts b JOIN prediction_archive p ON b.match_id=p.match_id
        JOIN matches m ON p.match_id=m.id AND p.competition=m.competition
        AND p.home_team=m.home_team AND p.away_team=m.away_team AND p.kickoff=m.utc_date
        WHERE b.version=? AND p.model_version='elo-mc-v1'
        AND (? IS NULL OR p.competition=?) ORDER BY p.kickoff,p.match_id"""
    n = 0
    with closing(connect(db_path)) as conn:
        for row in conn.execute(query, (VERSION,league,league)):
            comp,h,a,kick,locked = row[:5]
            start = datetime.fromisoformat(kick.replace('Z','+00:00'))
            if datetime.fromisoformat(locked.replace('Z','+00:00')) >= start:
                continue
            probs = [row[5:8],row[8:11]]
            picks = [p.index(max(p)) for p in probs]
            match = dict(league=comp,home=h,away=a,kickoff=kick,locked=locked,probs=probs,picks=picks)
            status,x,y = row[11:]
            if status in ('TIMED','SCHEDULED','IN_PLAY','PAUSED','LIVE'):
                if len(upcoming)<100:
                    upcoming.append(dict(match,started=start<=now))
            elif status=='FINISHED' and x is not None and y is not None and start<=now:
                outcome = 0 if x>y else 1 if x==y else 2
                key = ('both' if picks[1]==outcome else 'v1') if picks[0]==outcome else (
                    'v2' if picks[1]==outcome else 'neither')
                counts[key] += 1
                n += 1
                for i,p in enumerate(probs):
                    error[i] += sum((v-(j==outcome))**2 for j,v in enumerate(p))
                results.append(dict(match,score=[x,y],outcome=outcome))
                if len(results)>20:
                    results.pop(0)
                point = dict(day=kick[:10],n=n,v1=counts['both']+counts['v1'],v2=counts['both']+counts['v2'])
                if trend and trend[-1]['day']==point['day']:
                    trend[-1] = point
                else:
                    trend.append(point)
    return dict(version=VERSION,n=n,counts=counts,brier=[v/n for v in error] if n else None,
                upcoming=upcoming,results=results[::-1],trend=trend[-90:])
