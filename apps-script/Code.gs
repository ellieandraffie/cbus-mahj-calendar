/**
 * @OnlyCurrentDoc
 * (Tells Google this script only touches THIS spreadsheet, so it asks for
 *  "this spreadsheet only" instead of "all your Google Sheets".)
 */

/**
 * CBUS Mahj Calendar: submissions inbox (Google Apps Script web app)
 *
 * What it does
 *   1. The "List your game" form on cbusmahjong.com POSTs here.
 *   2. The submission is saved to the "Submissions" tab of this Google Sheet,
 *      and the owner gets an email with the details + Approve / Reject buttons.
 *   3. Approve -> the submitter gets a "you're listed" email; the row is marked
 *      approved and appears in the public feed the weekly (Monday) site refresh reads.
 *      Reject  -> the owner types a reason; the submitter gets it by email.
 *
 * Safety
 *   - Approve/Reject links carry a random per-row token, and both open a
 *     confirm page first (so an email scanner "clicking" a link can't approve).
 *   - The public feed (?feed=approved) only returns public event fields:
 *     never the submitter's name or email.
 *   - Honeypot field, per-address rate limit and a 30-per-day overall cap.
 *   - Strangers can never make it email anyone but you: emails to submitters
 *     go out only when YOU click Approve or Reject.
 *   - Text starting with = + - @ is stored as plain text, so nobody can slip
 *     a spreadsheet formula into your sheet.
 *
 * Setup: see SETUP.md in this folder.
 */

var SITE_NAME = 'CBUS Mahj Calendar';
var SITE_URL = 'https://cbusmahjong.com';
var SHEET = 'Submissions';
var DAILY_CAP = 30;  // max submissions (and so review emails to you) per day
var COLS = ['id', 'token', 'received', 'status', 'title', 'type', 'level', 'date', 'time',
            'repeats', 'venue', 'address', 'cost', 'host', 'url', 'desc', 'name', 'email',
            'reviewed', 'reason'];
var PUBLIC = ['id', 'title', 'type', 'level', 'date', 'time', 'venue', 'address', 'cost', 'host', 'url', 'desc'];
var TYPES = {open: 'Open play', lesson: 'Lesson / class', guided: 'Guided play',
             tourney: 'Tournament / league', social: 'Mahj night / social'};

/** Run once from the editor: creates the sheet tab and asks for permissions. */
function setup() {
  sheet_();
  Logger.log('Ready. Owner email: ' + ownerEmail_());
}

// ---------------------------------------------------------------- web entry points
function doPost(e) {
  var p = (e && e.parameter) || {};
  if (p.website) return text_('ok');                       // honeypot: a bot filled the hidden field
  var need = ['title', 'type', 'date', 'time', 'venue', 'address', 'name', 'email'];
  for (var i = 0; i < need.length; i++) if (!String(p[need[i]] || '').trim()) return text_('missing ' + need[i]);
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(p.email)) return text_('bad email');
  if (!/^\d{4}-\d\d-\d\d$/.test(p.date)) return text_('bad date');

  var cache = CacheService.getScriptCache(), rk = 'rl_' + p.email.toLowerCase();
  var n = Number(cache.get(rk) || 0);
  if (n >= 5) return text_('slow down');                    // max 5 submissions / address / hour
  cache.put(rk, String(n + 1), 3600);

  var lock = LockService.getScriptLock(); lock.waitLock(10000);
  try {
    // Hard daily cap, kept in Script Properties (persistent, unlike the cache)
    // and checked inside the lock so parallel requests can't slip past it.
    // This is the ceiling on review emails a stranger can trigger: 30 a day, all to you.
    var props = PropertiesService.getScriptProperties();
    var dk = 'day_' + Utilities.formatDate(new Date(), 'America/New_York', 'yyyyMMdd');
    var today = Number(props.getProperty(dk) || 0);
    if (today >= DAILY_CAP) return text_('busy');
    props.setProperty(dk, String(today + 1));
    var row = {
      id: 'S' + Utilities.formatDate(new Date(), 'America/New_York', 'yyMMddHHmmss') + Math.floor(Math.random() * 90 + 10),
      token: Utilities.getUuid(), received: new Date(), status: 'pending',
      title: cap_(p.title, 120), type: TYPES[p.type] ? p.type : 'social', level: cap_(p.level, 40),
      date: p.date, time: cap_(p.time, 40), repeats: cap_(p.repeats, 120), venue: cap_(p.venue, 100),
      address: cap_(p.address, 140), cost: cap_(p.cost, 60), host: cap_(p.host, 100),
      url: /^https?:\/\//i.test(p.url || '') ? cap_(p.url, 300) : '', desc: cap_(p.desc, 800),
      name: cap_(p.name, 80), email: cap_(p.email, 120), reviewed: '', reason: ''
    };
    sheet_().appendRow(COLS.map(function (c) { return plain_(row[c]); }));
    notifyOwner_(row);
  } finally { lock.releaseLock(); }
  return text_('ok');
}

function doGet(e) {
  var p = (e && e.parameter) || {};
  if (p.feed === 'approved') return feed_();
  if (p.a === 'approve' || p.a === 'reject') return review_(p);
  return page_('CBUS Mahj Calendar', '<p>Nothing to see here. <a href="' + SITE_URL + '">Go to the calendar</a>.</p>');
}

// ---------------------------------------------------------------- review flow
function review_(p) {
  var lock = LockService.getScriptLock(); lock.waitLock(10000);
  try { return reviewLocked_(p); } finally { lock.releaseLock(); }
}

function reviewLocked_(p) {
  var found = findRow_(p.id);
  if (!found || found.row.token !== p.t) return page_('Link not valid', '<p>This review link is not valid or has expired.</p>');
  var r = found.row;
  if (r.status !== 'pending') {
    return page_('Already reviewed', '<p><b>' + esc_(r.title) + '</b> was already <b>' + esc_(r.status) + '</b> on ' +
      esc_(String(r.reviewed)) + '.</p>');
  }
  var hidden = '<input type="hidden" name="a" value="' + p.a + '"><input type="hidden" name="id" value="' + esc_(r.id) +
    '"><input type="hidden" name="t" value="' + esc_(r.token) + '"><input type="hidden" name="go" value="1">';
  var action = ScriptApp.getService().getUrl();

  if (p.a === 'approve') {
    if (p.go !== '1') {
      return page_('Approve this game?', details_(r) +
        '<form method="get" target="_top" action="' + action + '">' + hidden +
        '<button class="ok">Yes, approve and email ' + esc_(r.email) + '</button></form>');
    }
    setStatus_(found, 'approved', '');
    MailApp.sendEmail({
      to: r.email, name: SITE_NAME, replyTo: ownerEmail_(),
      subject: 'You\'re on the calendar: ' + oneLine_(r.title),
      htmlBody: mailWrap_('<p>Hi ' + esc_(r.name) + ',</p><p>Good news: <b>' + esc_(r.title) + '</b> (' + esc_(niceDate_(r.date)) +
        ') is approved and will appear on <a href="' + SITE_URL + '">cbusmahjong.com</a> within a week (the calendar updates on Mondays).</p>' +
        '<p>If anything changes (time, place or a cancellation), just reply to this email.</p><p>See you at the table!</p>')
    });
    var extra = r.repeats ? '<p class="note">This game repeats (“' + esc_(r.repeats) + '”). Only the first date is listed automatically. Ask Claude to add it as a weekly game.</p>' : '';
    return page_('Approved ✓', '<p><b>' + esc_(r.title) + '</b> is approved. ' + esc_(r.name) +
      ' has been emailed. It will appear on the site at the next Monday refresh. Want it sooner? GitHub → Actions → Weekly refresh → Run workflow.</p>' + extra);
  }

  // reject
  if (p.go !== '1' || !String(p.reason || '').trim()) {
    return page_('Reject this game?', details_(r) +
      '<form method="get" target="_top" action="' + action + '">' + hidden +
      '<label for="reason">Reason (this is emailed to ' + esc_(r.name) + ')</label>' +
      '<textarea id="reason" name="reason" required maxlength="600">' +
      'Thanks for sending this in! We can\'t list it because </textarea>' +
      '<button class="no">Reject and send reason</button></form>');
  }
  var reason = cap_(p.reason, 600);
  setStatus_(found, 'rejected', reason);
  MailApp.sendEmail({
    to: r.email, name: SITE_NAME, replyTo: ownerEmail_(),
    subject: 'About your listing: ' + oneLine_(r.title),
    htmlBody: mailWrap_('<p>Hi ' + esc_(r.name) + ',</p><p>Thanks for submitting <b>' + esc_(r.title) + '</b> to the CBUS Mahj Calendar.</p>' +
      '<p>' + esc_(reason).replace(/\n/g, '<br>') + '</p><p>Questions? Just reply to this email.</p>')
  });
  return page_('Rejected', '<p>' + esc_(r.name) + ' has been emailed your reason.</p>');
}

function notifyOwner_(r) {
  var base = ScriptApp.getService().getUrl();
  var q = '&id=' + encodeURIComponent(r.id) + '&t=' + encodeURIComponent(r.token);
  var btn = function (label, href, bg) {
    return '<a href="' + href + '" style="display:inline-block;padding:12px 18px;margin-right:10px;background:' + bg +
      ';color:#fff;text-decoration:none;font-weight:bold;border-radius:4px">' + label + '</a>';
  };
  MailApp.sendEmail({
    to: ownerEmail_(), name: SITE_NAME, replyTo: r.email,
    subject: 'New mahj game to review: ' + oneLine_(r.title) + ' (' + niceDate_(r.date) + ')',
    htmlBody: mailWrap_('<p>A new game was submitted to cbusmahjong.com.</p>' + details_(r) +
      '<p style="margin-top:22px">' + btn('Approve', base + '?a=approve' + q, '#24466E') +
      btn('Reject with reason', base + '?a=reject' + q, '#B8312F') + '</p>' +
      '<p style="color:#5A4A43;font-size:13px">Reply to this email to write to the submitter directly. ' +
        'Before approving, check the link and email look legitimate: approving sends that address an email from you.</p>')
  });
}

// ---------------------------------------------------------------- feed
function feed_() {
  var rows = allRows_().filter(function (r) { return r.status === 'approved'; });
  var events = rows.map(function (r) {
    var o = {};
    PUBLIC.forEach(function (c) { o[c] = c === 'date' ? fmtDate_(r.date) : String(r[c] || ''); });
    return o;
  });
  return ContentService.createTextOutput(JSON.stringify({events: events}))
    .setMimeType(ContentService.MimeType.JSON);
}

// ---------------------------------------------------------------- sheet helpers
function sheet_() {
  var ss = SpreadsheetApp.getActive();
  var sh = ss.getSheetByName(SHEET);
  if (!sh) {
    sh = ss.insertSheet(SHEET);
    sh.appendRow(COLS);
    sh.setFrozenRows(1);
    sh.getRange('1:1').setFontWeight('bold');
    sh.getRange('H:H').setNumberFormat('@');  // keep dates as plain yyyy-mm-dd text
  }
  return sh;
}

function allRows_() {
  var v = sheet_().getDataRange().getValues(), head = v.shift();
  return v.map(function (line) { var o = {}; head.forEach(function (h, i) { o[h] = line[i]; }); return o; });
}

function findRow_(id) {
  var v = sheet_().getDataRange().getValues(), head = v[0];
  for (var i = 1; i < v.length; i++) {
    if (String(v[i][0]) === String(id)) {
      var o = {}; head.forEach(function (h, j) { o[h] = v[i][j]; });
      return {row: o, index: i + 1, head: head};
    }
  }
  return null;
}

function setStatus_(found, status, reason) {
  var sh = sheet_();
  sh.getRange(found.index, found.head.indexOf('status') + 1).setValue(status);
  sh.getRange(found.index, found.head.indexOf('reviewed') + 1).setValue(new Date());
  if (reason) sh.getRange(found.index, found.head.indexOf('reason') + 1).setValue(reason);
}

// ---------------------------------------------------------------- small utils
function ownerEmail_() {
  return PropertiesService.getScriptProperties().getProperty('OWNER_EMAIL') || Session.getEffectiveUser().getEmail();
}
function oneLine_(s) { return String(s || '').replace(/[\r\n]+/g, ' ').slice(0, 120); }
function plain_(v) { return (typeof v === 'string' && /^[=+\-@]/.test(v)) ? "'" + v : v; }  // no formula injection
function cap_(s, n) { s = String(s == null ? '' : s).trim(); return s.length > n ? s.slice(0, n) : s; }
function esc_(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]; }); }
function fmtDate_(d) { return d instanceof Date ? Utilities.formatDate(d, 'America/New_York', 'yyyy-MM-dd') : String(d || ''); }
function niceDate_(d) {
  var s = fmtDate_(d), p = s.split('-');
  if (p.length !== 3) return s;
  return Utilities.formatDate(new Date(+p[0], +p[1] - 1, +p[2], 12), 'America/New_York', 'EEE, MMM d, yyyy');
}
function text_(s) { return ContentService.createTextOutput(s); }

function details_(r) {
  var rows = [['Event', r.title], ['Type', TYPES[r.type] || r.type], ['Level', r.level], ['Date', niceDate_(r.date)],
    ['Time', r.time], ['Repeats', r.repeats], ['Venue', r.venue], ['Address', r.address], ['Cost', r.cost],
    ['Host', r.host], ['Link', r.url], ['Details', r.desc], ['Submitted by', r.name + ' <' + r.email + '>']];
  return '<table style="border-collapse:collapse;font-size:15px">' + rows.filter(function (x) { return x[1]; }).map(function (x) {
    var val = x[0] === 'Link' ? '<a href="' + esc_(x[1]) + '">' + esc_(x[1]) + '</a>' : esc_(x[1]).replace(/\n/g, '<br>');
    return '<tr><td style="padding:6px 14px 6px 0;color:#5A4A43;vertical-align:top;white-space:nowrap">' + x[0] +
      '</td><td style="padding:6px 0">' + val + '</td></tr>';
  }).join('') + '</table>';
}

function mailWrap_(inner) {
  return '<div style="font-family:Helvetica,Arial,sans-serif;color:#231A17;max-width:560px;line-height:1.5">' +
    '<div style="background:#B8312F;color:#fff;padding:14px 18px;font-weight:bold;letter-spacing:.04em">CBUS MAHJ CALENDAR</div>' +
    '<div style="padding:18px;background:#FFFDF8;border:1px solid #D9CBB5">' + inner + '</div></div>';
}

function page_(title, body) {
  var html = '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + esc_(title) + '</title>' +
    '<style>body{font:16px/1.5 Helvetica,Arial,sans-serif;background:#F6EFE3;color:#231A17;margin:0;padding:28px}' +
    '.c{max-width:620px;margin:auto;background:#FFFDF8;border:2px solid #231A17;box-shadow:6px 6px 0 #231A17;padding:24px}' +
    'h1{color:#B8312F;margin-top:0}label{display:block;font-weight:bold;margin:18px 0 6px}' +
    'textarea{width:100%;min-height:120px;font:inherit;padding:10px;border:2px solid #231A17;box-sizing:border-box}' +
    'button{margin-top:16px;padding:12px 18px;border:2px solid #231A17;color:#fff;font:bold 15px Helvetica,Arial;cursor:pointer}' +
    '.ok{background:#2E7A64}.no{background:#B8312F}.note{background:#FBF1DC;padding:10px 12px;border-left:4px solid #C98A1B}</style>' +
    '<div class="c"><h1>' + esc_(title) + '</h1>' + body + '</div>';
  return HtmlService.createHtmlOutput(html).setTitle(title)
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}
