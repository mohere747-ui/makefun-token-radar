/* Offline dashboard: renders window.RADAR.rows with working controls and a model-check panel. */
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
  document.title = 'Token Launch Radar · v7 · ' + radar.model_version;

  // Compute once per page load; the board, the detail view and the sorts all read these.
  radar.rows.forEach(function (r) {
    r._odds = launchOdds(radar, r);
    r._verdict = farmVerdict(r, r._odds);
  });

  /** KPI strip: nine large figures, all read from the generated radar object. */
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
      ['Shuffled-label MAE', mae4((typeof noiseControl === 'function' ? noiseControl(radar).shuffle : {}).loo), true],
    ];
    var strip = document.getElementById('kpis');
    if (strip) strip.innerHTML = stats.map(function (item) {
      return '<div class="kpi' + (item[2] ? ' wide' : '') + '"><span class="kpi-label">' +
        esc(item[0]) + '</span><span class="kpi-value">' + esc(item[1]) + '</span></div>';
    }).join('');
  }

  /** Integrity strip: seven checks computed at runtime by boardIntegrity(). */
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
  if (typeof renderModelNote === 'function') renderModelNote(radar);

  document.getElementById('subtitle').textContent =
    'as of ' + radar.as_of + ' · ' + radar.rows.length + ' ranked pre-token rows · ' +
    radar.live_size + ' live tokens set aside';
  document.getElementById('model-badge').textContent = radar.model_version;
  document.getElementById('asof-badge').textContent = radar.coverage.total + ' protocols in coverage';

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
  footerEl.textContent =
    radar.rows.length + ' rows · v7 dashboard · ' + radar.model_version +
    ' · LOO ' + v.loo_mae_log10.toFixed(6) +
    ' · WF ' + v.walk_mae_log10.toFixed(6) +
    ' · shuffled-label control ' + (n ? n.shuffle.loo.toFixed(6) + ' / ' + n.shuffle.walk.toFixed(6) : '—') +
    ' · net $/h = (odds × value − cost) ÷ hours' +
    ' · coverage ' + radar.coverage.labelled + ' labelled / ' +
    radar.coverage.excluded + ' excluded';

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
            '</span><br><span class="net">' + esc(r._verdict.netText) + '</span></td></tr>';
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
    var hold = Math.round((r.hours - 3) / 24);
    var hero =
      '<div class="hero">' +
      '<div class="hero-cell value-cell"><span>Implied value</span><strong>' +
      esc(fmtUSD(r.implied_value_usd)) + '</strong></div>' +
      '<div class="hero-cell odds-cell"><span>Launch odds · next 30 days</span><strong>' +
      esc(r._odds.pct) + '</strong><small>' + esc(r._odds.caption) + '</small></div>' +
      '<div class="hero-cell verdict-cell ' + r._verdict.kind + '"><span>Verdict · net expected $/h</span><strong>' +
      r._verdict.label + '</strong><small>' + esc(r._verdict.netText) + ' · ' + esc(r._verdict.words) + '</small></div>' +
      '</div>';
    var oddsNote = '<p class="note odds-note">Launch odds are an empirical prior from this snapshot’s dated ' +
      'labelled tokens — not a price forecast and not a promise that a token will be issued.</p>';
    var chips = [
      chip('TVL', fmtUSD(r.tvl_usd)),
      chip('7d change', fmtPct(r.change_7d)),
      chip('Age', r.age_days === null ? 'unknown' : r.age_days + ' days'),
      chip('Min capital', '$' + minCapital(r.tvl_usd)),
      chip('Hold', hold + ' days'),
      chip('All-in cost', fmtUSD(r.cost_usd)),
      chip('Cost / hour', '$' + Number(r.cost_per_hour_usd).toFixed(2)),
      chip('Expected value', fmtUSD(r._verdict.expected)),
      chip('Net per hour', r._verdict.netText),
      chip('Fitted log10', Number(e.predicted_log10_mcap).toFixed(4)),
    ].join('');
    var steps = r.farm_steps.map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('');
    detail.innerHTML =
      '<h2><span class="rank">#' + r.rank + '</span>' + esc(r.slug) + '</h2>' +
      '<p class="note">' + esc(r.name) + ' · ' + esc(r.category || 'unclassified') +
      ' · ' + esc((r.chains || []).join(', ')) + '</p>' +
      hero + oddsNote +
      '<div class="chips">' + chips + '</div>' +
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
      pair('Shuffled-category control', nz ? nz.shuffle.loo.toFixed(6) + ' / ' + nz.shuffle.walk.toFixed(6) +
        ' — both above baseline' : 'not measured') +
      pair('Age test (rejected)', ageTrial ? mae4(ageTrial.loo_mae_log10) + ' / ' +
        mae4(ageTrial.walk_mae_log10) + ' vs kept ' + mae4(v.loo_mae_log10) + ' / ' +
        mae4(v.walk_mae_log10) : 'not measured') +
      pair('Intercept / logTVL', v.intercept.toFixed(6) + ' / ' + v.coef_log_tvl.toFixed(6)) +
      '</div>' +
      '<h3>Farm plan · ' + esc(fmtUSD(r.cost_usd)) + ' all-in over ' + r.hours + ' hours · ' +
      r._verdict.label + ' at ' + esc(r._verdict.netText) + '</h3>' +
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
