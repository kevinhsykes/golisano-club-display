// The month grid of trading days (day.html): Monday to Friday rows, one cell per weekday, with the club's
// return compounded by week and by month. Pure functions, no DOM, so test/monthgrid.test.mjs checks them.
// Dates are 'YYYY-MM-DD' strings and months 'YYYY-MM', read as calendar dates (UTC noon), never local time.

const isNum = x => typeof x === 'number' && Number.isFinite(x);

// The product of (1 + r) over the finite returns, minus 1; null when there is none. Compounding the daily
// series' returns gives the same month as Performance's month-by-month bars (analytics.js monthlyReturns,
// from the levels): test/monthgrid.test.mjs checks both ways on the built payload.
export function compound(rets) {
  let p = 1, any = false;
  for (const r of rets || []) if (isNum(r)) { p *= 1 + r; any = true; }
  return any ? p - 1 : null;
}

// The distinct months of some dates, oldest first.
export function monthsOf(ymds) {
  return [...new Set((ymds || []).map(d => String(d).slice(0, 7)))].sort();
}

const ymdOf = ms => new Date(ms).toISOString().slice(0, 10);

// The month's weekdays as rows of five (Monday first). A slot outside the month is null; a row with no
// weekday of the month is left out, so a month that starts on a Saturday starts with the next Monday.
export function weekRows(ym) {
  const [y, m] = ym.split('-').map(Number);
  const first = Date.UTC(y, m - 1, 1, 12), days = new Date(Date.UTC(y, m, 0, 12)).getUTCDate();
  const rows = [];
  let row = null;
  for (let d = 0; d < days; d++) {
    const t = first + d * 864e5, wd = new Date(t).getUTCDay();   // 0 Sunday … 6 Saturday
    if (wd === 0 || wd === 6) continue;
    if (!row || wd === 1) { row = [null, null, null, null, null]; rows.push(row); }
    row[wd - 1] = ymdOf(t);
  }
  return rows;
}

// One month for the grid. days: [{ ymd, club, spy, total, live, trade, div }] (any order, any months; only
// month ym is used). club is the club's price return that day, the figure the day page leads with; total
// adds dividends that went ex that day (club when missing); spy is the S&P 500's day or null.
// opts: holidays (weekday market holidays), firstYmd and lastYmd (the first and newest saved days), events
// ({ ymd: [labels] }). A cell's kind: 'out' (not this month), 'day' (a saved day), 'closed' (holiday),
// 'before' (before the first saved day), 'future' (after the newest), else 'gap' (a weekday with no row).
// Week and month figures compound their 'day' cells; spy is null when any of them lacks the S&P 500's day,
// so the club is never set against part of a week. beat counts days at least 0.005 points ahead, the same
// threshold as the day page's "Ahead".
export function monthModel(ym, days, opts = {}) {
  const { holidays = [], firstYmd = null, lastYmd = null, events = {} } = opts;
  const hol = new Set(holidays);
  const by = new Map();
  for (const d of days || []) if (d && String(d.ymd).slice(0, 7) === ym) by.set(d.ymd, d);
  const kindOf = ymd => (ymd === null ? 'out' : by.has(ymd) ? 'day' : hol.has(ymd) ? 'closed'
    : firstYmd && ymd < firstYmd ? 'before' : lastYmd && ymd > lastYmd ? 'future' : 'gap');
  const figures = list => {
    const n = list.length;
    const spyOk = n > 0 && list.every(d => isNum(d.spy));
    return {
      n,
      club: n ? compound(list.map(d => d.club)) : null,
      total: n ? compound(list.map(d => (isNum(d.total) ? d.total : d.club))) : null,
      spy: spyOk ? compound(list.map(d => d.spy)) : null,
    };
  };
  const all = [];
  const rows = weekRows(ym).map(r => {
    const cells = r.map(ymd => {
      const kind = kindOf(ymd);
      return { ymd, kind, day: kind === 'day' ? by.get(ymd) : null, events: ymd === null ? [] : events[ymd] || [] };
    });
    const ds = cells.filter(c => c.kind === 'day').map(c => c.day);
    all.push(...ds);
    return { cells, ...figures(ds) };
  });
  const cmp = all.filter(d => isNum(d.spy));
  return {
    ym, rows, ...figures(all),
    beat: cmp.filter(d => d.club - d.spy >= 0.00005).length,
    compared: cmp.length,
    live: all.some(d => d.live === true),
  };
}
