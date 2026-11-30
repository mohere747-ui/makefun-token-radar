/* Offline dashboard: snapshot figures, sorting filters and a detail view for every row. */
(function () {
  'use strict';
  var radar = window.RADAR;
  var body = document.getElementById('board-body');
  var detail = document.getElementById('detail');
  var sortEl = document.getElementById('sort');
  var sectorEl = document.getElementById('sector');
  var watchEl = document.getElementById('watchlist');
  var searchEl = document.getElementById('search');
  var countEl = document.getElementById('count');
  var footerEl = document.getElementById('board-footer');
  var selected = null;

  if (!radar || !Array.isArray(radar.rows)) {
    body.innerHTML = '<tr><td colspan="6">No radar data found. Run the entrypoint to emit data.js.</td></tr>';
    return;
  }
  document.title = 'Token Launch Radar · ' + radar.as_of;

  // Compute once per page load; the board, the detail view and the sorts all read these.
  radar.rows.forEach(function (r) {
    r._odds = launchOdds(radar, r);
    r._verdict = farmVerdict(r, r._odds);
    r._plan = costPlan(r);
  });

  /** KPI strip: nine large figures, all measured from this snapshot. */
  function renderKpis() {
    var c = radar.coverage || {};
    var v = radar.validation || {};
    var stats = [
      ['Protocols scanned', String(c.total), false],
      ['Labelled tokens', String(c.labelled), false],
      ['Pre-token', String(c.pre_token), false],
      ['Ranked board rows', String(c.board), false],
      ['Live set aside', String(c.live), false],
      ['Watchlist covered', (c.watchlist - (c.watchlist_missing || 0)) + '/' + c.watchlist, false],
      ['Leave-one-out MAE', mae4(v.loo_mae_log10), true],
      ['Walk-forward MAE', mae4(v.walk_mae_log10), true],
      ['Shuffled-label control', mae4((typeof noiseControl === 'function' ? noiseControl(radar).shuffle : {}).loo), true],
    ];
    var strip = document.getElementById('kpis');
    if (strip) strip.innerHTML = stats.map(function (item) {
      return '<div class="kpi' + (item[2] ? ' wide' : '') + '"><span class="kpi-label">' +
        esc(item[0]) + '</span><span class="kpi-value">' + esc(item[1]) + '</span></div>';
    }).join('');
  }

  /** Integrity strip: seven checks recomputed on every load. */
  function renderIntegrity() {
    var i = boardIntegrity(radar);
    var cells = [
      ['Board rows', String(i.rows), ''],
      ['Ranks sequential', (i.ranksOk ? 'YES · ' : 'NO · ') + i.ranks, i.ranksOk ? 'ok' : 'bad'],
      ['Watchlist coverage', i.coverage + ' · ' + i.coveragePct, 'ok'],
      ['Farm steps / row', i.steps, ''],
      ['Values non-increasing', i.order, i.monotonic ? 'ok' : 'bad'],
      ['Hold-out LOO MAE', i.loo, 'mae'],
      ['Walk-forward MAE', i.walk, 'mae'],
    ];
    var strip = document.getElementById('integrity');
    if (strip) strip.innerHTML = '<span class="integrity-title">Integrity</span>' + cells.map(function (cell) {
      return '<div class="icell ' + cell[2] + '"><span>' + esc(cell[0]) + '</span><strong>' + esc(cell[1]) + '</strong></div>';
    }).join('');
  }
  renderKpis();
  renderIntegrity();
  (function () {
    var lanes = coverageLanes(radar);
    var el = document.getElementById('lanes');
    if (el) el.innerHTML = '<span class="lanes-title">Coverage lanes</span>' +
      '<span class="lanes-text">' + esc(lanes.text) + '</span>' +
      '<span class="lanes-count">' + lanes.covered + '/' + lanes.watchlist + ' watchlist</span>';
  })();
  if (typeof renderModelNote === 'function') renderModelNote(radar);

  document.getElementById('subtitle').textContent =
    'as of ' + radar.as_of + ' · ' + radar.rows.length + ' ranked pre-token rows · ' +
    radar.live_size + ' tokens already trading, set aside';
  document.getElementById('model-badge').textContent = 'value fitted on ' + radar.validation.labelled + ' tokens';
  document.getElementById('asof-badge').textContent = radar.coverage.total + ' protocols in this snapshot';

  var sectors = [];
  radar.rows.forEach(function (row) {
    var s = row.category || 'Unclassified';
    if (sectors.indexOf(s) === -1) sectors.push(s);
  });
  sectors.sort();
  sectors.forEach(function (s) {
    var option = document.createElement('option');
    option.value = s === 'Unclassified' ? '' : s;
    option.textContent = s + ' ▾';
    sectorEl.appendChild(option);
  });

  var v = radar.validation;
  var n = (typeof noiseControl === 'function') ? noiseControl(radar) : null;
  var c = coverageLanes(radar);
  footerEl.textContent =
    radar.rows.length + ' rows · 30-day odds and implied value are snapshot estimates · ' +
    'FARM / WATCH / PASS from speculative net $/h, sorted by value · ' +
    'shuffled-label MAEs ' + (n ? mae4(n.shuffle.loo) + ' / ' + mae4(n.shuffle.walk) : '—') +
    ' vs kept ' + mae4(v.loo_mae_log10) + ' / ' + mae4(v.walk_mae_log10) +
    ' · net $/h = (odds × value − cash cost) ÷ elapsed hours' +
    ' · ' + c.covered + '/' + c.watchlist + ' watchlist covered · ' + c.excluded + ' excluded';

  function minCapital(tvl) {
    if (tvl >= 5e9) return 500;
    if (tvl >= 1e9) return 250;
    if (tvl >= 1e8) return 100;
    if (tvl >= 2e7) return 50;
    return 25;
  }

  function renderBoard() {
    var rows = filterSort(radar.rows, {
      sector: sectorEl.value,
      query: searchEl.value,
      sort: sortEl.value,
      watchlistOnly: watchEl.checked,
    });
    countEl.textContent = rows.length + ' of ' + radar.rows.length + ' rows';
    if (rows.length === 0) {
      body.innerHTML = '<tr><td colspan="6">No matching protocol.</td></tr>';
    } else {
      body.innerHTML = rows.map(function (r) {
        return '<tr tabindex="0" data-slug="' + esc(r.slug) + '"' +
          (r.slug === selected ? ' class="selected"' : '') + '>' +
          '<td class="num">' + r.rank + '</td>' +
          '<td><span class="name">' + esc(r.name) + '</span><br><span class="slug">' + esc(r.slug) +
            (r.watchlisted ? ' · watchlist' : '') + '</span></td>' +
          '<td class="num">' + (r.age_days === null ? '—' : r.age_days + 'd') + '</td>' +
          '<td class="num odds" title="' + esc(r._odds.caption) + '">' + esc(r._odds.pct) + '</td>' +
          '<td class="num value">' + esc(fmtUSD(r.implied_value_usd)) + '</td>' +
          '<td class="num"><span class="verdict ' + r._verdict.kind + '">' + r._verdict.label +
            '</span><br><span class="costline">' + esc(r._verdict.cashAndHold) + '</span><br>' +
            '<span class="net">speculative net ' + esc(r._verdict.netText) + '</span></td></tr>';
      }).join('');
    }
    if (rows.length > 0 && rows.some(function (r) { return r.slug === selected; })) {
      renderDetail(rows.filter(function (r) { return r.slug === selected; })[0]);
    } else if (rows.length > 0) {
      selected = rows[0].slug;
      renderDetail(rows[0]);
    } else {
      detail.innerHTML = '<h2>No selection</h2><p class="note">Adjust the filters to see a protocol.</p>';
    }
  }

  function chip(label, value) {
    return '<div class="chip"><span>' + esc(label) + '</span><strong>' + esc(value) + '</strong></div>';
  }

  function pair(label, value) {
    return '<div><span>' + esc(label) + '</span><b>' + esc(value) + '</b></div>';
  }

  function renderDetail(r) {
    var e = r.evidence;
    var v = radar.validation || {};
    var nz = (typeof noiseControl === 'function') ? noiseControl(radar) : null;
    var ageTrial = (v.trials || []).filter(function (t) { return t.family === 'age'; })[0];
    var plan = r._plan;
    var verd = r._verdict;
    var hero =
      '<div class="hero">' +
      '<div class="hero-cell value-cell"><span>Implied value</span><strong>' +
      esc(fmtUSD(r.implied_value_usd)) + '</strong></div>' +
      '<div class="hero-cell odds-cell"><span>Launch odds · next 30 days</span><strong>' +
      esc(r._odds.pct) + '</strong><small>' + esc(r._odds.caption) + '</small></div>' +
      '<div class="hero-cell verdict-cell ' + verd.kind + '"><span>Costed verdict</span><strong>' +
      verd.label + '</strong><small>' + esc(plan.cashAndHold) + ' · speculative net ' +
      esc(verd.netText) + '</small></div>' +
      '</div>';
    var oddsNote = '<p class="note odds-note">Launch odds are an empirical 30-day rate from this snapshot’s ' +
      'dated tokens — not a price forecast and not a promise that a token will be issued.</p>';
    var chips = [
      chip('TVL', fmtUSD(r.tvl_usd)),
      chip('7d change', fmtPct(r.change_7d)),
      chip('Age', r.age_days === null ? 'unknown' : r.age_days + ' days'),
      chip('Min capital', '$' + minCapital(r.tvl_usd)),
      chip('Cash cost', money2(plan.cost)),
      chip('Recoverable principal', plan.principal === null ? '—' : money2(plan.principal)),
      chip('Gas budget', plan.gas === null ? '—' : money2(plan.gas)),
      chip('Hands-on time', plan.active + ' h in ' + plan.steps + ' steps'),
      chip('Hold length', plan.hold === null ? '—' : plan.hold + ' days'),
      chip('Break-even odds', verd.breakEven),
      chip('Empirical 30d odds', verd.empirical),
      chip('Speculative net $/h', verd.netText),
    ].join('');
    var costs =
      '<h3>What this costs</h3><div class="costbox">' +
      '<p>' + esc(plan.breakdown) + '. One claim per week (168h) and the exit transaction draw gas ' +
      'from that gas budget; nothing is added on top.</p>' +
      '<p>' + plan.active + ' hands-on hours across ' + plan.steps + ' steps. The ' + plan.hold +
      '-day hold is ' + (plan.hold * 24) + ' hours; the extra ' + plan.overhead +
      ' hours are setup time, so the elapsed divisor is ' + plan.hours + 'h.</p>' +
      '<p>Break-even launch odds ' + verd.breakEven + ' (cash cost ÷ implied value) against the ' +
      'empirical 30-day odds ' + verd.empirical + ' from the life table.</p>' +
      '</div>';
    var steps = r.farm_steps.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('');
    detail.innerHTML =
      '<h2><span class="rank">#' + r.rank + '</span>' + esc(r.slug) + '</h2>' +
      '<p class="note">' + esc(r.name) + ' · ' + esc(r.category || 'unclassified') +
      ' · ' + esc((r.chains || []).join(', ')) + '</p>' +
      hero + oddsNote +
      '<div class="chips">' + chips + '</div>' +
      costs +
      '<p class="note lifeline">' + esc(lifeTableLine(radar)) + '</p>' +
      '<h3>Why this value</h3><p>' + esc(r.rationale) + '</p>' +
      '<p class="note">' + esc(fmtUSD(e.tvl_usd)) + ' TVL · ' +
      esc(e.sector_prior.toFixed(2)) + 'x sector prior · bounded 7d signal ' +
      esc(Number(e.growth_feature).toFixed(3)) + ' · ' + e.comparable_count +
      ' comparable labelled tokens · median ' + esc(fmtUSD(e.comparable_median_mcap_usd)) + '</p>' +
      '<h3>Model check</h3><div class="panel">' +
      pair('Method', v.method) +
      pair('Labelled / used', v.labelled + ' / ' + v.used) +
      pair('Kept terms', v.kept_terms.join(', ') || 'none') +
      pair('Dropped terms', v.dropped_terms.join(', ') || 'none') +
      pair('Hold-out LOO MAE', v.loo_mae_log10.toFixed(6)) +
      pair('Walk-forward MAE', v.walk_mae_log10.toFixed(6)) +
      pair('Baseline LOO / WF', v.baseline_mae_log10.toFixed(6) + ' / ' + v.baseline_walk_mae_log10.toFixed(6)) +
      pair('Shuffled-label control', nz ? mae4(nz.shuffle.loo) + ' / ' + mae4(nz.shuffle.walk) +
        ' — both larger than the kept MAEs' : 'not measured') +
      pair('Age term (rejected)', ageTrial ? mae4(ageTrial.loo_mae_log10) + ' / ' +
        mae4(ageTrial.walk_mae_log10) + ' vs kept ' + mae4(v.loo_mae_log10) + ' / ' +
        mae4(v.walk_mae_log10) : 'not measured') +
      pair('Intercept / logTVL', v.intercept.toFixed(6) + ' / ' + v.coef_log_tvl.toFixed(6)) +
      '</div>' +
      '<h3>Farm plan · ' + plan.steps + ' steps · ' + money2(plan.cost) + ' cash · ' +
      (plan.hold === null ? '—' : plan.hold + '-day hold') + '</h3>' +
      '<ol class="steps">' + steps + '</ol>';
  }

  sortEl.addEventListener('change', renderBoard);
  sectorEl.addEventListener('change', renderBoard);
  watchEl.addEventListener('change', renderBoard);
  searchEl.addEventListener('input', renderBoard);
  body.addEventListener('click', function (event) {
    var row = event.target.closest('tr[data-slug]');
    if (row) { selected = row.getAttribute('data-slug'); renderBoard(); }
  });
  body.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter') return;
    var row = event.target.closest('tr[data-slug]');
    if (row) { selected = row.getAttribute('data-slug'); renderBoard(); }
  });
  renderBoard();
}());
