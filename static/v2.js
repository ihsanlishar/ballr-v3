(() => {
  const byId = id => document.getElementById(id);
  const league = byId('league');
  const names = Object.fromEntries(Array.from(league.options, o => [o.value, o.text]));
  const percent = n => (100*n).toFixed(1) + '%';
  const time = iso => new Date(iso).toLocaleString(undefined, {
    month:'short', day:'numeric', hour:'numeric', minute:'2-digit'
  });
  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  let data, results = false, sequence = 0;

  function drawTrend(points) {
    const plot = byId('plot');
    plot.replaceChildren();
    if (points.length < 2) {
      plot.append(el('p', 'Accuracy lines appear after two scored match days.', 'empty'));
      return;
    }
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 1000 128');
    svg.setAttribute('preserveAspectRatio','none');
    svg.setAttribute('aria-hidden','true');
    for (const version of ['v1','v2']) {
      const line = document.createElementNS(svg.namespaceURI,'path');
      line.setAttribute('class',version === 'v1' ? 'one' : 'two');
      line.setAttribute('d',points.map((p,i) =>
        (i ? 'L' : 'M') + (1000*i/(points.length-1)) + ' ' + (128*(1-p[version]/p.n))).join(' '));
      svg.append(line);
    }
    const labels = el('div',undefined,'row muted');
    labels.append(el('span',points[0].day),el('span','0–100%'),el('span',points.at(-1).day));
    const table = el('details');
    table.append(el('summary','Daily accuracy'));
    for (const p of points) {
      const row = el('div',undefined,'row');
      row.append(el('time',p.day),el('span','V1 '+percent(p.v1/p.n),'one'),
                 el('span','V2 '+percent(p.v2/p.n),'two'));
      table.append(row);
    }
    plot.append(svg,labels,table);
  }

  function renderMatch(m) {
    const article = el('article');
    const meta = el('div',undefined,'row match-meta');
    meta.append(el('span',names[m.league]),el('time',time(m.kickoff)));
    if (m.picks[0] !== m.picks[1]) meta.append(el('em','Split pick'));
    const teams = el('div',undefined,'fixture');
    teams.append(el('strong',m.home),el('b',m.score ? m.score.join('–') : m.started ? '–' : 'vs'),
                 el('strong',m.away));
    article.append(meta,teams);
    const labels = [m.home,'Draw',m.away];
    m.probs.forEach((probs,i) => {
      const color = i ? 'two' : 'one';
      const pick = m.picks[i];
      let title = 'V'+(i+1)+' · '+labels[pick];
      if (m.score) title += m.outcome === pick ? ' · Correct' : ' · Miss';
      article.append(el('p',title,'caption '+color));
      const row = el('div',undefined,'forecast '+color);
      probs.forEach((p,j) => {
        const cell = el('b',(j===1 ? 'Draw ' : '')+percent(p), j===pick ? 'pick' : '');
        const bar = el('i');
        bar.style.width = 100*p+'%';
        cell.append(bar);
        row.append(cell);
      });
      article.append(row);
    });
    article.append(el('p','Locked '+time(m.locked)+(m.started ? ' · Awaiting final score' : ''),'caption muted'));
    return article;
  }

  function renderList() {
    byId('pending').setAttribute('aria-pressed',String(!results));
    byId('finished').setAttribute('aria-pressed',String(results));
    if (!data) return;
    const list = results ? data.results : data.upcoming;
    const rows = list.filter(m => !byId('different').checked || m.picks[0] !== m.picks[1]);
    const empty = list.length ? 'No different picks in this list.' : results
      ? 'Results appear when both picks have a final score.'
      : 'No locked pairs yet. New picks lock within 24 hours of kickoff.';
    byId('matches').replaceChildren(...(rows.length ? rows.map(renderMatch) : [el('p',empty,'empty')]));
  }

  function render() {
    const {n,counts,trend} = data;
    byId('played').textContent = n;
    for (const i of [1,2]) {
      const hits = counts.both + counts['v'+i];
      byId('rate'+i).textContent = n ? percent(hits/n) : '—';
      byId('hits'+i).textContent = hits+' correct';
    }
    const record = byId('record');
    record.replaceChildren();
    for (const [key,label,color] of [['v1','V1 only','one'],['both','Both right'],['neither','Both wrong'],['v2','V2 only','two']]) {
      const item = el('div',undefined,color);
      item.append(el('span',label),el('b',counts[key]));
      record.append(item);
    }
    drawTrend(trend);
    renderList();
    byId('notice').textContent = 'Results-only beta · '+data.upcoming.length+' pending · Updated '+new Date().toLocaleTimeString([], {hour:'numeric',minute:'2-digit'});
    byId('board').hidden = false;
  }

  async function refresh(reset=false) {
    const request = ++sequence;
    if (reset) {
      data = null;
      byId('board').hidden = true;
      byId('notice').textContent = 'Loading locked predictions…';
    }
    byId('retry').hidden = true;
    try {
      const response = await fetch('/api/beta'+(league.value ? '?league='+encodeURIComponent(league.value) : ''), {cache:'no-store'});
      if (!response.ok) throw new Error();
      const next = await response.json();
      if (sequence !== request) return;
      data = next;
      render();
    } catch {
      if (sequence !== request) return;
      byId('notice').textContent = data ? 'Update failed. Showing the last available scores.' : 'Comparison unavailable.';
      byId('retry').hidden = false;
    }
  }
  byId('pending').onclick = () => { results = false; renderList(); };
  byId('finished').onclick = () => { results = true; renderList(); };
  byId('different').onchange = renderList;
  byId('retry').onclick = () => refresh();
  league.onchange = () => refresh(true);
  setInterval(() => { if (!document.hidden) refresh(); },120000);
  refresh();
})();
