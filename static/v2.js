(() => {
  const names = { all: 'All competitions', premier_league: 'Premier League', la_liga: 'La Liga', champions_league: 'Champions League' };
  const select = document.querySelector('#competition');
  const status = document.querySelector('#lab-status');
  const buttons = document.querySelectorAll('[data-sample]');
  const number = n => n.toLocaleString('en-US');
  const signed = n => n > 0 ? '+' + n : String(n);
  const sum = (rows, field) => rows.reduce((total, row) => total + row[field], 0);
  let sample = 'archive';

  function dial(version, hits, n) {
    const rate = hits / n * 100;
    return `<div class="dial ${version}">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r="54"/>
        <circle class="arc" cx="60" cy="60" r="54" pathLength="100" stroke-dasharray="${rate} 100" transform="rotate(-90 60 60)"/>
      </svg>
      <div><strong>${version.toUpperCase()}</strong><b>${rate.toFixed(2)}%</b><small>${number(hits)} correct</small></div>
    </div>`;
  }

  function breakdown(rows, field) {
    const keys = [...new Set(rows.map(r => r[field]))].sort();
    const groups = keys.map(key => {
      const matches = rows.filter(r => r[field] === key);
      const label = field === 'league' ? names[key] : sample === 'archive'
        ? new Date(key + '-01T00:00Z').toLocaleDateString('en-US', {month:'short', year:'numeric', timeZone:'UTC'})
        : key + '/' + String(Number(key) + 1).slice(-2);
      return { label, n:sum(matches,'n'), a:sum(matches,'v1'), b:sum(matches,'v2') };
    });
    return groups.map(({label,n,a,b}) => `
      <div class="pair">
        <div class="pair-title"><strong>${label}</strong><span>${number(n)} matches</span></div>
        ${[a,b].map((hits,i) => `<div class="bar-row v${i+1}">V${i+1}
          <div class="track"><i style="width:${100*hits/n}%"></i></div>
          <b>${(100*hits/n).toFixed(1)}%</b></div>`).join('')}
      </div>`).join('');
  }

  function render(data) {
    const rows = data[sample].filter(r => select.value === 'all' || r.league === select.value);
    const [n,a,b,gain,loss,full,b1,b2] = ['n','v1','v2','gained','lost','full','b1','b2'].map(k => sum(rows,k));
    const delta = b-a;
    const history = sample === 'history';
    const range = history ? '2015/16 – 2020/21 · Both engines reconstructed' : 'Oct – Dec 2026 · Saved V1 vs replayed V2';
    status.textContent = `${range} · ${number(n)} matches`;
    document.querySelector('#charts').innerHTML = `
      <section class="field">
        <h2>Prediction accuracy</h2>
        <div class="scoreboard">
          ${dial('v1',a,n)}
          <div class="margin"><b>${delta ? signed(delta) : 'Tie'}</b>
            <span>${delta > 0 ? 'More correct with V2' : delta < 0 ? 'Fewer correct with V2' : 'Same number correct'}</span></div>
          ${dial('v2',b,n)}
        </div>
      </section>
      <div class="panels">
        <section><h2>Where the picks changed</h2>
          <p>Matches only one engine got right</p>
          <div class="split-label"><strong class="v1">V1 only · ${loss}</strong><strong class="v2">${gain} · V2 only</strong></div>
          <div class="split" aria-hidden="true"><i class="v1" style="flex:${loss}"></i><i class="v2" style="flex:${gain}"></i></div>
          <p>Both right on ${number(a-loss)} · Both wrong on ${number(n-a-gain)}</p>
        </section>
        <section><h2>Probability quality</h2>
          <p>Brier score · Lower is better</p>
          ${[b1,b2].map((total,i) => `<div class="bar-row v${i+1}">V${i+1}<div class="track"><i style="width:${total/n*100}%"></i></div>
            <b>${(total/n).toFixed(4)}</b></div>`).join('')}
          <p>This measures all three probabilities, including draws.</p>
        </section>
        <section><h2>Accuracy by ${history ? 'season' : 'month'}</h2>${breakdown(rows,'period')}</section>
        <section><h2>Accuracy by competition</h2>${breakdown(rows,'league')}
          <div class="coverage"><h3>Shot and expected goal data</h3>
            <div class="track"><i style="width:${100*full/n}%"></i></div>
            <p>Available for ${number(full)} of ${number(n)} matches. ${n === full ? '' : 'V2 used fewer inputs for ' + number(n-full) + ' matches.'}</p>
          </div>
        </section>
      </div>`;
  }

  fetch('/v2.json').then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(data => {
    function choose(next) {
      sample = next;
      const previous = select.value;
      const options = Object.keys(names).filter(k => k === 'all' || data[sample].some(r => r.league === k));
      select.replaceChildren(...options.map(k => new Option(names[k],k)));
      select.value = options.includes(previous) ? previous : 'all';
      buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.sample === sample)));
      render(data);
    }
    buttons.forEach(b => b.addEventListener('click', () => choose(b.dataset.sample)));
    select.addEventListener('change', () => render(data));
    choose(sample);
    document.querySelector('.lab-tools').hidden = false;
  }).catch(() => { status.textContent = 'Comparison unavailable. Reload the page to try again.'; });
})();
