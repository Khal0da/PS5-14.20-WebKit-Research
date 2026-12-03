/* V912 worker realm probe.
 * Cases: w_ctl | w_n2 | w_n1 | w_n1_deep | echo (clone pool roundtrip)
 * Beacon prefix V912-W-* (sync XHR, Image fallback).
 * Main page keeps a hang timer: no W-DONE within 3500ms => worker hung.
 */
'use strict';

function qs(name) {
  var m = new RegExp('[?&]' + name + '=([^&]+)').exec(location.search);
  return m ? decodeURIComponent(m[1]) : '';
}
var CASE = qs('case') || 'w_ctl';
var RUN = qs('run') || 'norun';

function bks(tag, body) {
  var u = '/beacon/V912-' + tag + '?d=' +
          encodeURIComponent(String(body == null ? '' : body).slice(0, 440)) +
          '&run=' + encodeURIComponent(RUN) + '&t=' + Date.now() + '&s=1';
  try { var x = new XMLHttpRequest(); x.open('GET', u, false); x.send(null); }
  catch (e) { try { var i = new Image(); i.src = u; } catch (e2) {} }
}
function errOf(e) {
  return e ? String(e.name || 'Error') + ':' + String(e.message || '').slice(0, 90) : 'none';
}
function plainTee() {
  return new ReadableStream({ start: function (c) { c.close(); } }).tee();
}

var ctx = { iter: 0, next: 0, ret: 0 };

function iterOf(values) {
  var i = 0;
  return {
    next: function () {
      ctx.next++;
      if (i < values.length) { var v = values[i]; i++; return { value: v, done: false }; }
      return { value: undefined, done: true };
    },
    'return': function () { ctx.ret++; return { done: true }; }
  };
}

function inspect(v) {
  var out = 't=' + (typeof v);
  try {
    if (v && typeof v === 'object') {
      out += ',ctor=' + (v.constructor && v.constructor.name ? String(v.constructor.name) : 'anon');
      out += ',rs=' + (typeof ReadableStream !== 'undefined' && v instanceof ReadableStream ? '1' : '0');
      var ks = 'none';
      try { ks = Object.getOwnPropertyNames(v).slice(0, 6).join('|') || 'none'; } catch (e2) { ks = 'ERR'; }
      out += ',keys=' + ks;
    }
  } catch (e) { out += ',insp-err=' + errOf(e); }
  return out;
}

function teeCase(withInspect) {
  var v1 = { tag: 'v1', n: 1 };
  var v2 = { tag: 'v2', n: 2 };
  var values = (CASE === 'w_n2') ? [v1, v2] : [v1];
  var saved = Array.prototype[Symbol.iterator];
  Array.prototype[Symbol.iterator] = function () { ctx.iter++; return iterOf(values); };
  bks('W-STAGE', CASE + ':S2-pre-tee:' + RUN);
  var z = null, err = 'none';
  try { z = plainTee(); } catch (e) { err = errOf(e); }
  bks('W-STAGE', CASE + ':S3-post-tee:len=' + (z ? z.length : 'null') + ',err=' + err + ':' + RUN);
  try { Array.prototype[Symbol.iterator] = saved; } catch (e4) {}
  if (z && withInspect) {
    bks('W-STAGE', CASE + ':S4-z0:' + inspect(z[0]) + ':' + RUN);
    bks('W-STAGE', CASE + ':S5-z1:' + inspect(z[1]) + ':' + RUN);
    if (z[1] && typeof z[1] === 'object') {
      try { z[1].cancel(); bks('W-STAGE', CASE + ':S6-z1cancel:ok:' + RUN); }
      catch (e5) { bks('W-STAGE', CASE + ':S6-z1cancel:' + errOf(e5) + ':' + RUN); }
    }
  }
  if (z) {
    try { if (z[0] && z[0].cancel) z[0].cancel(); } catch (e6) {}
    try { if (z[1] && z[1].cancel) z[1].cancel(); } catch (e7) {}
  }
  return 'err=' + err + ',len=' + (z ? z.length : 'null') + ',iter=' + ctx.iter + ',next=' + ctx.next + ',ret=' + ctx.ret;
}

onmessage = function (ev) {
  var d = ev.data || {};
  if (d.cmd === 'echo') {
    try { postMessage({ echo: true, payload: d.payload }); }
    catch (e) { try { postMessage({ echo: false, err: errOf(e) }); } catch (e2) {} }
  }
};

function run() {
  bks('W-START', 'case=' + CASE + ',run=' + RUN);
  if (CASE === 'echo') { bks('W-READY-ECHO', CASE + ':' + RUN); return; }
  if (typeof ReadableStream === 'undefined') { bks('W-NORS', CASE + ':' + RUN); return; }
  var detail = 'none';
  if (CASE === 'w_ctl') {
    bks('W-STAGE', CASE + ':S2-pre-tee:' + RUN);
    var z = null, err = 'none';
    try { z = plainTee(); } catch (e) { err = errOf(e); }
    bks('W-STAGE', CASE + ':S3-post-tee:len=' + (z ? z.length : 'null') + ',err=' + err + ':' + RUN);
    if (z) { try { z[0].cancel(); } catch (e2) {} try { z[1].cancel(); } catch (e3) {} }
    detail = 'err=' + err + ',len=' + (z ? z.length : 'null');
  } else if (CASE === 'w_n2' || CASE === 'w_n1' || CASE === 'w_n1_deep') {
    detail = teeCase(CASE === 'w_n1_deep');
  } else {
    bks('W-SKIP', 'case=' + CASE + ':' + RUN);
    return;
  }
  bks('W-DONE', 'case=' + CASE + ',' + detail + ':' + RUN);
  try { postMessage({ 'case': CASE, tag: 'OK', detail: detail }); } catch (e8) {}
}

try { run(); } catch (e) { bks('W-FATAL', CASE + ':' + errOf(e) + ':' + RUN); }
