#!/usr/bin/env python3
"""The desktop pig's windows. Work stays on the leader when they close.

  pet_panel.py compose      the one-line box (Super+M, or a right-click on the pig): Enter sends it and the box is gone
  pet_panel.py list         the window (a click on the pig or the tray icon): the list of conversations, and the one
                            that is open; side by side when the window is wide enough
  pet_panel.py open sID     what the pig's dot stood for: its page if it has one, else its conversation
"""
import base64
import datetime as dt
import hashlib
import html
import json
import mimetypes
import os
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
from pathlib import Path

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("Handy", "1")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkPixbuf, GdkX11, Gio, GLib, GObject, Gtk, Pango

CSS = b"""
.group { font-weight: bold; font-size: 82%; opacity: 0.65; padding: 14px 12px 4px 24px; }
.group button { font-weight: normal; padding: 0 6px; min-height: 0; }
.group.needs { color: @theme_selected_bg_color; opacity: 1; }
row.item { padding: 8px 12px 9px 4px; }
row.item:selected { background-color: alpha(@theme_selected_bg_color, 0.2); color: @theme_fg_color; }
row.item:selected label, row.item:selected button { color: @theme_fg_color; }
.mark, row.item:selected label.mark { color: @theme_selected_bg_color; font-size: 75%; }
.fresh .title { font-weight: bold; }
.preview, .when, .hint, .target { opacity: 0.68; }
.asked { opacity: 1; }
.notice .preview { opacity: 0.55; }
.target { font-size: 88%; padding: 2px 6px 0 6px; }
button.glyph { min-height: 18px; min-width: 18px; padding: 0 2px; opacity: 0.7; }
.when { font-size: 88%; }
button.pill { padding: 1px 11px; min-height: 22px; border-radius: 99px; font-size: 92%; background-image: none;
              background-color: transparent; box-shadow: none; border: 1px solid alpha(@theme_fg_color, 0.25); }
button.pill:hover { background-color: alpha(@theme_fg_color, 0.08); }
button.pill.answer { border-color: @theme_selected_bg_color; }
button.pill.chosen { background-color: @theme_selected_bg_color; color: @theme_selected_fg_color; border-color: @theme_selected_bg_color; }
.count { background-color: @theme_selected_bg_color; color: @theme_selected_fg_color; font-weight: bold; font-size: 82%;
         border-radius: 99px; padding: 0 6px; }
#mochi stack > * { outline-width: 0; }
scrolledwindow undershoot.top, scrolledwindow undershoot.bottom { background-image: none; }
flowboxchild { padding: 0; }
.composer { padding: 6px 10px 10px 10px; }
.composer.under { border-top: 1px solid alpha(@theme_fg_color, 0.1); }
.field { border: 1px solid alpha(@theme_fg_color, 0.22); border-radius: 10px; background: @theme_base_color; padding: 3px 4px; }
.field textview, .field textview text, .field scrolledwindow { background: transparent; }
.field button { min-height: 26px; min-width: 26px; padding: 0 6px; border-radius: 8px; }
.field button.send { background-image: none; background-color: @theme_selected_bg_color; color: @theme_selected_fg_color;
                     border: none; box-shadow: none; font-weight: bold; }
.field button.send:disabled { background-color: transparent; color: alpha(@theme_fg_color, 0.3); }
.field button.model { opacity: 0.6; }
.field button.model.chosen { opacity: 1; color: @theme_selected_bg_color; }
.chip { border: 1px solid alpha(@theme_fg_color, 0.22); border-radius: 8px; padding: 1px 2px 1px 6px; font-size: 92%; margin: 2px 2px 4px 0; }
.chip button { min-height: 18px; min-width: 18px; padding: 0; }
.banner { background: alpha(@warning_color, 0.2); padding: 5px 12px; }
.toast { background: @theme_fg_color; color: @theme_bg_color; border-radius: 99px; padding: 4px 14px; }
.empty { opacity: 0.5; padding: 40px 24px; }
.ask { padding: 10px; border: 1px solid alpha(@theme_fg_color, 0.4); }
.ask entry { font-size: 120%; padding: 6px 8px; }
"""
MODELS = (("auto", "Auto"), ("claude", "Claude"), ("agy", "Gemini 4 Neon"), ("codex", "Codex"))
STATE = Path(GLib.get_user_cache_dir()) / "mochi" / "window.json"
COLUMN = 42  # how wide a line of the conversation gets, in letter heights; the reply box under it keeps to the same
_brain = {}

# The conversation is a page; %(…)s are the window's own colours, so it sits in the theme like the list does.
PAGE = """<!doctype html><html><head><meta charset=utf-8>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src pig:">
<style>
:root { color-scheme: %(scheme)s; --fg: %(fg)s; --bg: %(bg)s; --muted: %(muted)s; --line: %(line)s; --code: %(code)s;
        --tint: %(tint)s; --accent: %(accent)s; --link: %(link)s; --col: %(column)srem; }
html { font-size: %(size)spx; }
body { margin: 0; color: var(--fg); background: var(--bg); line-height: 1.55; overflow-wrap: anywhere; overflow-x: clip; }
main { padding: 2px 24px 18px; }
article { max-width: var(--col); margin: 16px auto 0; position: relative; }
article.cont { margin-top: 5px; }
header { font-size: .85em; color: var(--muted); margin-bottom: 2px; }
.day { text-align: center; font-size: .85em; color: var(--muted); margin-top: 22px; }
.new { font-size: .85em; color: var(--accent); margin-top: 20px; display: flex; align-items: center; gap: 10px; }
.notice { margin-top: 8px; color: var(--muted); font-size: .92em; }
.notice summary { cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.notice .said { border-left: 3px solid var(--line); padding-left: .8em; margin-top: 4px; }
.new::before, .new::after { content: ""; flex: 1; border-top: 1px solid var(--accent); opacity: .6; }
.him header { text-align: right; }
.him .said { max-width: 86%%; box-sizing: border-box; white-space: pre-wrap; background: var(--tint); border-radius: 10px; padding: 7px 12px; width: fit-content; margin-left: auto; }
.him .said a { color: inherit; }
.him .picture a, .him .files { margin-left: auto; }
.pending { opacity: .55; }
.said > :first-child { margin-top: 0; } .said > :last-child { margin-bottom: 0; }
p, ul, ol, pre, blockquote { margin: .6em 0; }
ul, ol { padding-left: 1.6em; } li + li { margin-top: .2em; } li > p { margin: .2em 0; }
h1, h2, h3, h4, h5, h6 { line-height: 1.3; margin: 1.1em 0 .4em; font-size: 1em; }
h1 { font-size: 1.3em; } h2 { font-size: 1.15em; }
a { color: var(--link); }
code { font-family: monospace; font-size: .92em; background: var(--code); padding: .1em .35em; border-radius: 4px; }
a.code { text-decoration: none; color: inherit; cursor: copy; }
a.code:hover code { outline: 1px solid var(--line); }
pre { position: relative; background: var(--code); padding: 10px 12px; border-radius: 10px; line-height: 1.4; white-space: pre-wrap; }
pre code { background: none; padding: 0; }
blockquote { margin-left: 0; padding: 0 0 0 .9em; color: var(--muted); border-left: 3px solid var(--line); }
.tbl { position: relative; margin: .8em 0; width: fit-content; max-width: 100%%; box-sizing: border-box;
       border: 1px solid var(--line); border-radius: 10px; background: var(--bg); }
.tbl.wide { max-width: none; }
.tbl-scroll { overflow-x: auto; border-radius: 9px; overscroll-behavior-x: contain; scrollbar-width: thin; }
.tbl table { border-collapse: separate; border-spacing: 0; width: 100%%; margin: 0; font-size: .93em; line-height: 1.45;
             overflow-wrap: break-word; word-break: normal; font-variant-numeric: tabular-nums; }
.tbl th, .tbl td { padding: 7px 12px; text-align: left; vertical-align: top; }
.tbl thead th { font-weight: 600; background: color-mix(in srgb, var(--fg) 7%%, var(--bg));
                border-bottom: 1px solid var(--line); }
.tbl tbody td { background: var(--bg); border-bottom: 1px solid color-mix(in srgb, var(--fg) 10%%, transparent); }
.tbl tbody tr:last-child td { border-bottom: 0; }
.tbl tbody tr:nth-child(even) td { background: color-mix(in srgb, var(--fg) 2.5%%, var(--bg)); }
.tbl tbody tr:hover td { background: color-mix(in srgb, var(--fg) 5.5%%, var(--bg)); }
.tbl th + th, .tbl td + td { border-left: 1px solid color-mix(in srgb, var(--fg) 8%%, transparent); }
.tbl::before, .tbl::after { content: ""; position: absolute; top: 1px; bottom: 1px; width: 28px; pointer-events: none;
                            opacity: 0; transition: opacity .15s; z-index: 3; }
.tbl::before { left: 1px; border-radius: 9px 0 0 9px; background: linear-gradient(to right, var(--bg), transparent); }
.tbl::after { right: 1px; border-radius: 0 9px 9px 0; background: linear-gradient(to left, var(--bg), transparent); }
.tbl.can-left:not(.pin-first)::before, .tbl.can-right::after { opacity: 1; }
.tbl.pin-first th:first-child, .tbl.pin-first td:first-child { position: sticky; left: 0; z-index: 2; }
.tbl.pin-first.can-left th:first-child, .tbl.pin-first.can-left td:first-child {
  box-shadow: 6px 0 10px -6px rgba(0,0,0,.35); border-right: 1px solid var(--line); }
.tbl.measuring { width: max-content !important; max-width: none !important; margin-left: 0 !important; }
.tbl.measuring .tbl-scroll { overflow: visible !important; }
.tbl.measuring table { width: max-content !important; min-width: 0 !important; }
.tbl.measuring th, .tbl.measuring td { white-space: nowrap !important; }
hr { border: 0; border-top: 1px solid var(--line); margin: 1em 0; }
.picture a { display: block; width: fit-content; margin-top: 6px; cursor: zoom-in; }
.picture img { display: block; max-width: 100%%; max-height: min(420px, 40vh); border-radius: 10px; }
.him .picture img { max-height: 170px; }
.acts, .files { margin-top: 7px; display: flex; flex-wrap: wrap; gap: 6px; width: fit-content; }
.acts a, .files a, .working a { color: var(--fg); text-decoration: none; border: 1px solid var(--line); border-radius: 99px; padding: 2px 12px; }
.acts a { border-color: var(--accent); }
.acts a.chosen { background: var(--accent); color: var(--bg); }
.acts a.undo { border-color: var(--line); color: var(--muted); }
.acts a:hover, .files a:hover, .working a:hover { background: var(--code); }
.tools, pre .copy, .tbl > .copy { position: absolute; top: -2px; right: 0; opacity: 0; transition: opacity .12s; font-size: .8em; }
pre .copy { top: 5px; right: 6px; }
.tbl > .copy { top: -11px; right: 8px; z-index: 4; }
.tools a, pre .copy, .tbl > .copy { color: var(--muted); text-decoration: none; background: var(--bg); border: 1px solid var(--line); border-radius: 99px; padding: 0 8px; }
article:hover > .tools, pre:hover .copy, .tbl:hover > .copy { opacity: 1; }
.working { color: var(--muted); display: flex; align-items: center; gap: 8px; }
.working a { color: var(--muted); font-size: .9em; padding: 0 10px; margin-left: 4px; }
.dots i { display: inline-block; width: 6px; height: 6px; margin-right: 3px; border-radius: 50%%; background: var(--muted);
          animation: blink 1.3s infinite both; }
.dots i:nth-child(2) { animation-delay: .2s; } .dots i:nth-child(3) { animation-delay: .4s; }
@keyframes blink { 0%%, 80%%, 100%% { opacity: .25; } 40%% { opacity: 1; } }
#jump { position: fixed; bottom: 10px; right: 10px; width: 26px; height: 26px; line-height: 26px; text-align: center; cursor: pointer; opacity: .8;
        background: var(--bg); border: 1px solid var(--line); border-radius: 50%%; color: var(--muted); box-shadow: 0 2px 8px rgba(0,0,0,.25); }
#jump.fresh { color: var(--accent); border-color: var(--accent); }
#jump[hidden] { display: none; }
</style></head><body><main id=t></main><a id=jump hidden title="To the latest">&darr;</a></body></html>"""
# The page's one script, put there by the window (scripts written into a page are off). What is on the page is kept
# as it is, so a selection survives; only new or changed messages are put in.
SCRIPT = """(function () {
  var t = document.getElementById("t"), jump = document.getElementById("jump"), d = document.scrollingElement;
  var pinned = true, anchor = null;  // at the end and staying there; or held at the line where the new begins
  var touched = 0, held = false;     // only his own scrolling lets go of the end, not a picture that pushes it away
  function atEnd() { return d.scrollHeight - d.scrollTop - innerHeight < 48; }
  function toEnd() { d.scrollTop = d.scrollHeight; pinned = true; anchor = null; jump.hidden = true; jump.className = ""; }
  function hold() { d.scrollTop = d.scrollHeight; d.scrollTop = Math.min(d.scrollTop, anchor.offsetTop - 10); }
  function tick() {
    document.querySelectorAll("[data-since]").forEach(function (e) {
      var s = Math.max(0, Math.floor(Date.now() / 1000 - e.dataset.since));
      e.textContent = Math.floor(s / 60) + ":" + ("0" + s % 60).slice(-2);
    });
  }
  setInterval(tick, 1000);
  ["wheel", "keydown", "mousedown", "mouseup", "touchstart", "touchmove"].forEach(function (n) {
    addEventListener(n, function () { touched = Date.now(); anchor = null; held = n == "mousedown" || held && n != "mouseup"; }, {passive: true});
  });
  addEventListener("scroll", function () {
    if (atEnd()) { pinned = true; jump.className = ""; } else if (held || Date.now() - touched < 1500) pinned = false;
    jump.hidden = pinned;
  }, {passive: true});
  var lastW = 0, lastRem = 0;
  function syncScroll(w) {
    var s = w.querySelector(".tbl-scroll");
    if (!s) return;
    var max = s.scrollWidth - s.clientWidth;
    w.classList.toggle("overflows", max > 1);
    w.classList.toggle("can-left", s.scrollLeft > 1);
    w.classList.toggle("can-right", max - s.scrollLeft > 1);
  }
  function wireTable(w) {
    var s = w.querySelector(".tbl-scroll");
    if (s && !s._wired) { s._wired = true; s.addEventListener("scroll", function () { syncScroll(w); }, {passive: true}); }
  }
  function measureCols(w, rem) {
    var tbl = w.querySelector("table"), row = tbl && tbl.rows[0];
    if (!row || !row.cells.length) return null;
    w.classList.add("measuring");
    var cols = [];
    for (var i = 0; i < row.cells.length; i++) cols.push(row.cells[i].getBoundingClientRect().width / rem);
    w.classList.remove("measuring");
    if (cols.every(function (c) { return c < 0.1; })) return null;
    w._cols = cols;
    return cols;
  }
  function fitTable(w, mainRect, pad, avail, rem) {
    wireTable(w);
    var cols = w._cols || measureCols(w, rem);
    if (!cols) return;
    var tbl = w.querySelector("table");
    var ideal = 2, floor = 2;
    for (var i = 0; i < cols.length; i++) {
      ideal += Math.min(cols[i], 30) * rem;
      floor += Math.min(cols[i], 9) * rem;
    }
    var parent = w.parentElement, pr = parent.getBoundingClientRect(), ps = getComputedStyle(parent);
    var pLeft = pr.left - mainRect.left + parseFloat(ps.paddingLeft || 0);
    var pWidth = pr.width - parseFloat(ps.paddingLeft || 0) - parseFloat(ps.paddingRight || 0);
    var target = Math.min(avail, Math.ceil(ideal));
    if (target <= pWidth + 1) {
      w.classList.remove("wide"); w.style.width = ""; w.style.marginLeft = "";
    } else {
      var left = Math.max(pad, Math.min(mainRect.width - pad - target, (mainRect.width - target) / 2));
      w.classList.add("wide"); w.style.width = target + "px"; w.style.marginLeft = Math.round(left - pLeft) + "px";
    }
    var innerW = Math.max(0, (target <= pWidth + 1 ? Math.min(target, pWidth) : target) - 2);
    var minTbl = Math.ceil(floor) - 2;
    tbl.style.minWidth = minTbl > innerW + 24 ? minTbl + "px" : "";
    var firstW = tbl.rows[0] && tbl.rows[0].cells[0] ? tbl.rows[0].cells[0].getBoundingClientRect().width : 0;
    w.classList.toggle("pin-first", minTbl > innerW + 24 && cols.length >= 3 && firstW > 0 && firstW <= innerW * 0.30);
    syncScroll(w);
  }
  function fitTables() {
    var cs = getComputedStyle(t), pad = parseFloat(cs.paddingLeft || 24);
    var mainRect = t.getBoundingClientRect(), avail = Math.max(200, mainRect.width - pad * 2);
    var rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 14;
    if (Math.abs(rem - lastRem) > 0.25) {
      t.querySelectorAll(".tbl").forEach(function (w) { delete w._cols; });
      lastRem = rem;
    }
    lastW = t.clientWidth;
    t.querySelectorAll(".tbl").forEach(function (w) { fitTable(w, mainRect, pad, avail, rem); });
  }
  addEventListener("resize", function () { fitTables(); if (pinned) toEnd(); });
  t.addEventListener("toggle", fitTables, true);
  new ResizeObserver(function () {
    if (t.clientWidth !== lastW) fitTables();
    if (anchor) hold(); else if (pinned) toEnd();
  }).observe(t);  // pictures arrive after the text
  jump.addEventListener("click", toEnd);
  window.pig = {
    update: function (order, fresh, first) {
      var end = first || pinned, grew = false;
      order.forEach(function (key, i) {
        var e = document.getElementById(key);
        if (!e) { e = document.createElement("article"); e.id = key; grew = true; }
        if (key in fresh) {
          e.className = fresh[key][0]; e.innerHTML = fresh[key][1];
          e.querySelectorAll("img").forEach(function (img) {  // a picture that cannot be had is its name
            img.addEventListener("error", function () { var a = img.parentNode; a.textContent = img.alt; a.parentNode.className = "files"; });
          });
        }
        if (t.children[i] !== e) t.insertBefore(e, t.children[i] || null);
      });
      while (t.children.length > order.length) t.lastChild.remove();
      fitTables();
      tick();
      var mark = first && document.getElementById("new");
      if (mark) { anchor = mark; hold(); pinned = false; jump.hidden = atEnd(); }
      else if (end) toEnd();
      else if (grew) { jump.hidden = false; jump.className = "fresh"; }
    },
    end: toEnd,
    page: function (n) { pinned = false; anchor = null; d.scrollTop += n * innerHeight * 0.85; jump.hidden = atEnd(); },
    free: function () { pinned = false; anchor = null; jump.hidden = atEnd(); },  // the window scrolled it (a find): leave it there
    theme: function (vars) {
      var r = document.documentElement.style;
      if (vars.scheme) r.colorScheme = vars.scheme;
      ["fg", "bg", "muted", "line", "code", "tint", "accent", "link"].forEach(function (k) {
        if (k in vars) r.setProperty("--" + k, vars[k]);
      });
    }
  };
})();"""
ADDRESS = re.compile(r"https?://[^\s<>\"']+")


def brain():
    if "HIM" not in _brain:
        _brain.update(runpy.run_path(str(Path(__file__).with_name("mochi"))))
    return _brain


def request(path, data=None, download=None, timeout=6):
    return brain()["to_leader"](path, data, download, timeout)


def background(work, finish):
    """work() off the main loop; finish(result, error) on it. No answer at all means no home was reachable."""
    def run():
        try:
            result = work()
            error = None if result is not None else "Mochi’s brain is out of reach right now."
            if isinstance(result, dict):
                error = result.get("error", error)
        except Exception as exc:
            result, error = None, str(exc)
        GLib.idle_add(lambda: finish(result, error) and False)
    threading.Thread(target=run, daemon=True).start()


def pig(**message):
    """A word to the pig itself (it listens on its own socket); nothing happens if it is not running."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.sendto(json.dumps(message).encode(), str(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "xpet.sock"))
    except OSError:
        pass


def remembered(**change):
    """What the window keeps between openings (its size and place, the text size, what he was writing); with
    arguments, also saves them."""
    try:
        state = json.loads(STATE.read_text())
    except (OSError, ValueError):
        state = {}
    if change:
        state.update(change)
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state))
    return state


# ---- text

def addresses(text):
    """text cut at its bare web addresses: (piece, is an address) pairs."""
    at = 0
    for m in ADDRESS.finditer(text):
        url = m.group().rstrip(".,;:!?")
        if url.endswith(")") and "(" not in url:
            url = url[:-1]
        yield text[at:m.start()], False
        yield url, True
        at = m.start() + len(url)
    yield text[at:], False


def md():
    """Markdown as Mochi writes it: no raw HTML, a line break is a line break, a bare address is a link."""
    if "md" not in _brain:
        from markdown_it import MarkdownIt
        from markdown_it.token import Token
        def bare(state):
            for block in state.tokens:
                inside, out = 0, []
                for tok in block.children or []:
                    inside += tok.nesting if tok.type in ("link_open", "link_close") else 0
                    if tok.type != "text" or inside or not ADDRESS.search(tok.content):
                        out.append(tok)
                        continue
                    for piece, is_url in addresses(tok.content):
                        if is_url:
                            out.append(Token("link_open", "a", 1, attrs={"href": piece}))
                        if piece:
                            out.append(Token("text", "", 0, content=piece))
                        if is_url:
                            out.append(Token("link_close", "a", -1))
                if block.children:
                    block.children = out
        def picture(self, tokens, idx, options, env):  # the page loads nothing from outside: a picture is its link
            src = tokens[idx].attrGet("src") or ""
            return f'<a href="{html.escape(src)}">{html.escape(tokens[idx].content or src)}</a>'
        def block(self, tokens, idx, options, env):  # a block of code can be copied whole
            return (f'<pre>{env["copy"](tokens[idx].content, "Copy") if "copy" in env else ""}'
                    f'<code>{html.escape(tokens[idx].content)}</code></pre>\n')
        def word(self, tokens, idx, options, env):  # a code in the text (a login code, a command): a click copies it
            code = f"<code>{html.escape(tokens[idx].content)}</code>"
            return env["copy"](tokens[idx].content, code) if "copy" in env else code
        def table_tsv(tokens, start):
            rows, row, cell, depth = [], [], None, 0
            for tok in tokens[start:]:
                if tok.type == "table_open":
                    depth += 1
                elif tok.type == "table_close":
                    depth -= 1
                    if depth == 0:
                        break
                elif depth == 1:
                    if tok.type == "tr_open":
                        row = []
                    elif tok.type == "tr_close":
                        rows.append("\t".join(row))
                    elif tok.type in ("th_open", "td_open"):
                        cell = []
                    elif tok.type in ("th_close", "td_close") and cell is not None:
                        row.append(" ".join("".join(cell).split()))
                        cell = None
                    elif tok.type == "inline" and cell is not None:
                        cell.append("".join(c.content if c.type in ("text", "code_inline")
                                            else " " * (c.type in ("softbreak", "hardbreak"))
                                            for c in (tok.children or ())))
            return "\n".join(rows)
        def table_open(self, tokens, idx, options, env):  # tables grow beyond the prose column when the window has room
            copy = env["copy"](table_tsv(tokens, idx), "Copy") if "copy" in env else ""
            return f'<div class="tbl">{copy}<div class="tbl-scroll"><table>\n'
        def table_close(self, tokens, idx, options, env):
            return "</table></div></div>\n"
        it = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(["table", "strikethrough"])
        it.core.ruler.push("bare_addresses", bare)
        for rule, how in (("image", picture), ("fence", block), ("code_block", block), ("code_inline", word),
                          ("table_open", table_open), ("table_close", table_close)):
            it.add_render_rule(rule, how)
        _brain["md"] = it
    return _brain["md"]


def plain(text):
    """One line of what a message says, without the markdown signs (for the list and the title bar)."""
    words = []
    for tok in md().parse(re.sub(r"\s*\[file: [^\]]+\]", "", text or "")):
        if tok.type == "inline":
            words.append("".join(c.content if c.type in ("text", "code_inline") else " " * (c.type in ("softbreak", "hardbreak"))
                                 for c in tok.children))
        elif tok.type in ("fence", "code_block"):
            words.append(tok.content)
    return " ".join(" ".join(words).split())


def subject(line):
    """(what a message is about, the rest of it): its first clause heads a row of the list."""
    stop = re.search(r"[.?!:;](?=\s)", line[18:90])
    cut = 18 + stop.end() if stop else len(line) if len(line) <= 80 else line[:80].rfind(" ") if " " in line[:80] else 80
    return line[:cut].rstrip(" .:;"), line[cut:].strip()


def ending(line, most=200):
    """What a message asks: its last question, or else how it ends. That is what sits above its buttons."""
    if len(line) <= most:
        return line
    sentences = re.findall(r"\S.*?(?:[.?!]+(?=\s|$)|$)", line, flags=re.S)
    asks = [i for i, one in enumerate(sentences) if one.rstrip().endswith("?")]
    at = asks[-1] if asks else len(sentences) - 1
    said = sentences[at].strip()
    while at and len(said) < (40 if said.endswith("?") else 90) and len(said) + len(sentences[at - 1]) < most + 40:  # with what leads up to it
        at -= 1
        said = sentences[at].strip() + " " + said
    return said if len(said) <= most + 60 else "…" + said[-most:]


def moment(value):
    return dt.datetime.fromisoformat(str(value)).astimezone()


def day(when):
    days = (dt.date.today() - when.date()).days
    return "Today" if days == 0 else "Yesterday" if days == 1 else f"{when:%A %-d %B}" + f" {when:%Y}" * (days > 300)


def elapsed(value):
    minutes = int((dt.datetime.now().astimezone() - moment(value)).total_seconds() // 60)
    return "just now" if minutes < 1 else f"{minutes} min" if minutes < 90 else f"{minutes // 60} h"


def given_up(text):
    """A notice that a run was given up on: (what was tried, why), or nothing if the text is not one."""
    if not (text or "").startswith(brain()["GAVE_UP"]):
        return None
    tried, _, why = text[len(brain()["GAVE_UP"]):].lstrip(": ").partition("\n\n")
    return " ".join(tried.split()), " ".join(why.split("\n")[-1].split())


def named(file):
    """A file's name as he knows it (what he hands over is stored under the moment it came)."""
    return re.sub(r"^\d{8}-\d{6}(\.[0-9a-f]{4})?-", "", Path(file).name)


def engine(model):
    """The model that ran, in the words the picker uses."""
    return "" if not model else "Claude" if "claude" in model else "Gemini 4 Neon" if "gemini" in model else "Codex"


def latin(e):
    """The key as his Latin layout has it, so Ctrl+K is Ctrl+K while he types Russian."""
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    found, where = keymap.get_entries_for_keyval(Gdk.KEY_a)  # the layout that has the letter a on a plain key is the Latin one
    group = next((k.group for k in where if k.level == 0), 0) if found else 0
    found, key = keymap.translate_keyboard_state(e.hardware_keycode, Gdk.ModifierType(0), group)[:2]
    return key if found else e.keyval


# ---- widgets and files

def label(text, style=None, wrap=False, lines=0):
    widget = Gtk.Label(label=text, xalign=0)
    widget.set_ellipsize(Pango.EllipsizeMode.END if lines or not wrap else Pango.EllipsizeMode.NONE)
    widget.set_max_width_chars(24)  # asks for little; takes what the row gives it
    if wrap:
        widget.set_line_wrap(True)
        widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        widget.set_lines(lines or -1)
        widget.set_selectable(not lines)
    if style:
        widget.get_style_context().add_class(style)
    return widget


def button(text, action, style=None, icon=None, tip=None):
    b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.MENU) if icon and not text else Gtk.Button.new_with_label(text)
    if icon and text:
        b.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        b.set_always_show_image(True)
    b.connect("clicked", lambda *_: action())
    b.set_halign(Gtk.Align.START)
    for name in (style or "").split():
        b.get_style_context().add_class(name)
    b.set_tooltip_text(tip)
    return b


def wrapped(things, width, **how):
    """Small things in a row, packed from the left, on as many lines as that width takes."""
    box, line, used = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, **how), None, 0
    for thing in things:
        thing.show_all()
        wide = thing.get_preferred_width()[1] + 6
        if line is None or used + wide > width:
            line, used = Gtk.Box(spacing=6), 0
            box.add(line)
        line.pack_start(thing, False, False, 0)
        used += wide
    return box


def is_picture(name):
    return Path(name or "").suffix.lower() in brain()["PICTURES"]


def fetch(ref, name, kept=False):
    """A file from a conversation, here on the desk: the one that came with what Mochi said (ref: its number) or one
    he sent himself (ref: "inbox"). kept: one fetched before will do, and fetching it does not count as him having
    seen it (a picture shown in the conversation)."""
    if ref == "local":  # one he is sending right now: only what he attached himself
        if name not in _brain.get("sending", ()):
            raise OSError("not a picture of this conversation")
        return Path(name)
    cache = Path(GLib.get_user_cache_dir()) / "mochi" / "attachments" / (ref if ref == "inbox" else str(int(ref)))
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = cache / Path(name).name
    if kept and target.is_file() and target.stat().st_size:
        return target
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        which = "inbox=" + urllib.parse.quote(target.name) if ref == "inbox" else f"id={int(ref)}"
        if not request(f"/pet-file?{which}" + "&peek=1" * kept, download=tmp):
            raise OSError(f"Could not fetch {named(name)} from Mochi.")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def serve_picture(req):
    """pig:REF/NAME in the conversation page: a picture from the conversation."""
    ref, _, name = req.get_path().partition("/")
    def served(path, error):
        try:
            if error:
                raise OSError(error)
            file = Gio.File.new_for_path(str(path))
            req.finish(file.read(None), file.query_info("standard::size", Gio.FileQueryInfoFlags.NONE, None).get_size(),
                       mimetypes.guess_type(path.name)[0])
        except (OSError, GLib.Error) as exc:
            req.finish_error(GLib.Error.new_literal(GLib.quark_from_string("mochi"), str(exc), 0))
    background(lambda: fetch(ref, urllib.parse.unquote(name), kept=True), served)


def open_attachment(ref, name):
    target = fetch(ref, name)
    if target.suffix.lower() in (".html", ".htm", ".md", ".markdown", ".txt"):
        cmd = [str(Path.home() / ".local/bin/mochi-view"), str(target), named(name)]
    elif target.suffix.lower() in (".desktop", ".sh", ".exe", ".appimage", ".command"):
        cmd = ["xdg-open", str(target.parent)]
    else:
        cmd = ["xdg-open", str(target)]
    subprocess.Popen(cmd, start_new_session=True)
    return True


def show(window):
    """In front and with the keyboard, also when a hotkey opened it (the window manager wants a fresh timestamp)."""
    window.show_all()
    window.present_with_time(GdkX11.x11_get_server_time(window.get_window()))


class Pane(Gtk.Box):
    """A column of the window that asks for one width whatever is in it, so the two sit still side by side."""

    def __init__(self, least, wanted):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.width = (least, wanted)

    def do_get_preferred_width(self):
        return self.width

    def do_get_preferred_width_for_height(self, height):
        return self.width


class Composer(Gtk.Box):
    """Where he writes: grows with the text, Enter sends, Shift+Enter is a new line. Files come in by the clip, by
    paste (a copied picture or file) or dropped on the window."""

    def __init__(self, hint, send):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.get_style_context().add_class("composer")
        self.send, self.files, self.retry = send, [], None
        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        field.get_style_context().add_class("field")
        self.add(field)
        self.target = label("", "target")  # wide, one box serves every conversation: it says which
        self.target.set_no_show_all(True)
        field.add(self.target)
        self.chips = Gtk.Box(no_show_all=True, margin_start=46)
        field.add(self.chips)
        line = Gtk.Box(spacing=2)
        field.add(line)
        clip = button("", self.choose, "flat", "mail-attachment-symbolic", "Add a file (or paste one, or drop it on the window)")
        clip.set_valign(Gtk.Align.END)
        line.pack_start(clip, False, False, 0)
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, left_margin=4, right_margin=4,
                                 top_margin=5, bottom_margin=5)
        scroll = self.scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)  # no bar: a bar would hold the box two lines tall
        scroll.add(self.view)
        scroll.get_vadjustment().connect("changed", self.fit)  # as tall as what is written, up to eight lines or so
        over = Gtk.Overlay()
        over.add(scroll)
        self.hint = label(hint, "hint")
        self.hint.set_margin_start(5)
        self.hint.set_no_show_all(True)
        over.add_overlay(self.hint)
        over.set_overlay_pass_through(self.hint, True)
        line.pack_start(over, True, True, 0)
        self.model, menu = "auto", Gtk.Menu()
        self.picker = Gtk.MenuButton(label="Auto ▾", relief=Gtk.ReliefStyle.NONE, popup=menu, valign=Gtk.Align.END,
                                     tooltip_text="Which model takes this (Auto: Mochi’s usual one)")
        self.picker.get_style_context().add_class("model")
        first = None
        for ident, title in MODELS:
            first = item = Gtk.RadioMenuItem.new_with_label_from_widget(first, title)
            item.connect("toggled", lambda it, i=ident, t=title: it.get_active() and self.choose_model(i, t))
            menu.append(item)
        menu.show_all()
        line.pack_start(self.picker, False, False, 0)
        self.go = button("↑", self.submit, "send", tip="Send (Enter; Shift+Enter for a new line)")
        self.go.set_valign(Gtk.Align.END)
        line.pack_start(self.go, False, False, 0)
        self.view.get_buffer().connect("changed", lambda *_: self.changed())
        self.view.connect("key-press-event", self.key)
        self.view.connect("paste-clipboard", self.paste)
        targets = Gtk.TargetList.new([])  # a dropped file is a file, not its path as text
        targets.add_uri_targets(0)
        targets.add_text_targets(1)
        self.view.drag_dest_set_target_list(targets)
        self.view.connect("drag-data-received", self.dropped)
        self.changed()

    def choose_model(self, ident, title):
        self.model = ident
        self.picker.set_label(title + " ▾")
        (self.picker.get_style_context().remove_class if ident == "auto" else self.picker.get_style_context().add_class)("chosen")

    def text(self):
        b = self.view.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()

    def fit(self, *_):
        end = self.view.get_iter_location(self.view.get_buffer().get_end_iter())
        tall = min(170, end.y + end.height + self.view.get_top_margin() + self.view.get_bottom_margin())
        if tall != self.scroll.get_min_content_height():
            self.scroll.set_min_content_height(tall)
        written = self.scroll.get_vadjustment()
        if written.get_upper() <= written.get_page_size() and written.get_value():
            written.set_value(0)  # it all fits again: from the first line

    def changed(self):
        self.hint.set_visible(not self.view.get_buffer().get_char_count())
        self.go.set_sensitive(bool(self.text() or self.files))

    def key(self, _, e):
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not e.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
            self.submit()
            return True

    def submit(self):
        text = self.text()
        if not (text or self.files):
            return
        same = self.retry and self.retry[1:] == (text, tuple(self.files))
        eid = self.retry[0] if same else str(uuid.uuid4())  # sent again unchanged, it is the same turn
        files = self.files
        self.put("", [], None)
        self.send(self, eid, text, files, self.model)

    def put(self, text, files, retry):
        self.view.get_buffer().set_text(text)
        self.files, self.retry = list(files), retry
        self.draw_chips()

    def restore(self, eid, text, files):
        """It did not go out: back in the box, above anything he has written since."""
        since = self.text()
        self.put(text + ("\n" + since) * bool(since), files + [f for f in self.files if f not in files],
                 None if since or self.files or not eid else (eid, text, tuple(files)))

    def attach(self, paths):
        for path in map(Path, paths):
            if path.is_file() and path not in self.files:
                self.files.append(path)
        self.draw_chips()
        self.view.grab_focus()

    def draw_chips(self):
        for child in self.chips.get_children():
            child.destroy()
        chips = []
        for path in self.files:
            chip = Gtk.Box(spacing=4, halign=Gtk.Align.START)
            chip.get_style_context().add_class("chip")
            seen = False
            if is_picture(path.name):  # a pasted picture can be checked before it goes
                try:
                    chip.add(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), -1, 22, True)))
                    seen = path.name.startswith("pasted-")  # it has no name of his to show
                except GLib.Error:
                    pass
            if not seen:
                chip.add(Gtk.Label(label=path.name, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=22))
            chip.add(button("", lambda p=path: (self.files.remove(p), self.draw_chips()), "flat", "window-close-symbolic", "Leave it out"))
            chips.append(chip)
        lines = wrapped(chips, max(240, self.get_allocated_width() - 40))
        lines.show_all()
        self.chips.add(lines)
        self.chips.set_visible(bool(self.files))
        self.changed()

    def choose(self):
        dialog = Gtk.FileChooserNative.new("Add files", self.get_toplevel(), Gtk.FileChooserAction.OPEN, "Add", None)
        dialog.set_select_multiple(True)
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            self.attach(dialog.get_filenames())

    def paste(self, view):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        files = [GLib.filename_from_uri(u)[0] for u in clip.wait_for_uris() or [] if u.startswith("file://")]
        if not files and clip.wait_is_image_available() and not clip.wait_is_text_available():
            out = Path(GLib.get_user_cache_dir()) / "mochi" / "outbox"
            out.mkdir(mode=0o700, parents=True, exist_ok=True)
            files = [str(out / f"pasted-{time.strftime('%H%M%S')}.png")]
            clip.wait_for_image().savev(files[0], "png", [], [])
        if files:
            view.stop_emission_by_name("paste-clipboard")
            self.attach(files)

    def dropped(self, view, context, x, y, data, info, when):
        files = [GLib.filename_from_uri(u)[0] for u in data.get_uris() or [] if u.startswith("file://")]
        if files:
            view.stop_emission_by_name("drag-data-received")
            Gtk.drag_finish(context, True, False, when)
            self.attach(files)


class AskBox(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Ask Mochi", decorated=False, resizable=False, skip_taskbar_hint=True,
                         window_position=Gtk.WindowPosition.CENTER, type_hint=Gdk.WindowTypeHint.DIALOG)
        self.set_keep_above(True)
        self.set_icon_name("xpet-mochi")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("ask")
        self.add(box)
        line = Gtk.Box(spacing=6)
        box.add(line)
        self.entry = Gtk.Entry(width_chars=58, placeholder_text="Ask Mochi…   Enter sends, Esc closes")
        self.entry.connect("activate", lambda *_: self.send())
        self.model = Gtk.ComboBoxText()
        for ident, title in MODELS:
            self.model.append(ident, title)
        self.model.set_active_id("auto")
        self.model.set_tooltip_text("Which model takes this (Auto: Mochi’s usual one)")
        line.pack_start(self.entry, True, True, 0)
        line.pack_start(self.model, False, False, 0)
        self.notice = label("", "dim-label", True)
        self.notice.set_no_show_all(True)
        box.add(self.notice)
        self.turn = (None, None)  # the id a text went out under: sending the same text again is the same turn
        self.connect("key-press-event", lambda _, e: e.keyval == Gdk.KEY_Escape and (self.destroy() or True))
        show(self)
        self.entry.grab_focus()

    def send(self):
        text, app = self.entry.get_text().strip(), self.get_application()
        if not text or not self.entry.get_sensitive():
            return
        self.entry.set_sensitive(False)
        if self.turn[1] != text:
            self.turn = (str(uuid.uuid4()), text)
        payload = dict(id=self.turn[0], text=text, backend=self.model.get_active_id(), ui="ask")
        app.hold()  # it goes out even if he closes the box first
        def sent(result, error):
            app.release()
            if (error or not result.get("accepted")) and not self.get_application():  # closed meanwhile: it waits in the window
                return app.keep(None, text, error)
            if error or not result.get("accepted"):
                self.entry.set_sensitive(True)
                self.entry.grab_focus()
                self.notice.set_text(error or "Could not confirm it arrived. Enter tries again.")
                self.notice.show()
            else:
                pig(event="say", text="on it", secs="2")
                if app.panel and app.panel.get_application():
                    app.panel.load_list(now=True)
                self.destroy()
        background(lambda: request("/pet-turn", payload), sent)


class Picture(Gtk.Window):
    """A picture at its own size, pixel for pixel. Larger than the screen, it scrolls and drags; Ctrl+C copies it."""

    def __init__(self, app, path, title):
        info = GdkPixbuf.Pixbuf.get_file_info(str(path))
        if not info[0]:
            raise OSError(f"{title} is not a picture this desk can show.")
        super().__init__(application=app, title=title)
        self.set_icon_name("xpet-mochi")
        image = Gtk.Image.new_from_file(str(path))
        area = Gdk.Display.get_default().get_monitor_at_point(*Gdk.Display.get_default().get_default_seat().get_pointer()
                                                              .get_position()[1:]).get_workarea()
        self.set_default_size(max(240, min(info[1], int(area.width * 0.92))), max(160, min(info[2], int(area.height * 0.88))))
        scroll, box = Gtk.ScrolledWindow(), Gtk.EventBox()
        box.add(image)
        scroll.add(box)
        self.add(scroll)
        box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON1_MOTION_MASK)
        h, v = scroll.get_hadjustment(), scroll.get_vadjustment()
        def press(_, e):
            self.grip = (e.x_root + h.get_value(), e.y_root + v.get_value())
        def drag(_, e):
            h.set_value(self.grip[0] - e.x_root)
            v.set_value(self.grip[1] - e.y_root)
        box.connect("button-press-event", press)
        box.connect("motion-notify-event", drag)
        def key(_, e):
            if e.keyval == Gdk.KEY_Escape:
                self.destroy()
            elif latin(e) == Gdk.KEY_c and e.state & Gdk.ModifierType.CONTROL_MASK and image.get_pixbuf():
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_image(image.get_pixbuf())
            else:
                return False
            return True
        self.connect("key-press-event", key)
        show(self)


class Thread:
    """One conversation as a page: what Mochi says is rendered markdown, what he typed stays as he typed it."""

    def __init__(self, panel):
        from gi.repository import WebKit2
        self.panel, self.ready, self.result, self.pending = panel, False, None, []
        self.shown, self.actions, self.first, self.new, self.palette_now = {}, {}, True, None, None
        self.secret = uuid.uuid4().hex  # a button's address cannot be written by a message
        content = WebKit2.UserContentManager()
        content.add_script(WebKit2.UserScript(SCRIPT, WebKit2.UserContentInjectedFrames.TOP_FRAME,
                                              WebKit2.UserScriptInjectionTime.END, None, None))
        # scripts only from here (the one above and the updates below), never from a page
        self.view = WebKit2.WebView(user_content_manager=content, settings=WebKit2.Settings(
            enable_javascript_markup=False, enable_developer_extras=False, default_font_family=panel.font.get_family() or "sans-serif",
            hardware_acceleration_policy=WebKit2.HardwareAccelerationPolicy.NEVER,  # drawn like any other widget
            default_font_size=round(panel.letter), default_monospace_font_size=round(panel.letter)))
        if not _brain.get("pictures"):
            _brain["pictures"] = True
            self.view.get_context().register_uri_scheme("pig", serve_picture)
        self.view.set_zoom_level(panel.zoom)
        self.view.get_find_controller().connect("counted-matches", lambda _, n: panel.counted(n))
        self.view.drag_dest_unset()  # a file dropped here is for the reply box, not a page to go to
        self.view.connect("decide-policy", self.policy)
        self.view.connect("load-changed", self.loaded)
        self.view.connect("context-menu", self.menu)
        self.apply_theme(force=True)
        self.view.connect("web-process-terminated", lambda *_: self.view.load_html(self.page, None))
        self.view.load_html(self.page, None)

    def palette(self):
        ctx = self.panel.get_style_context()
        def rgba(name, fallback=None):
            ok, c = ctx.lookup_color(name)
            if not ok and fallback:
                ok, c = ctx.lookup_color(fallback)
            return c
        def css(c, alpha=1.0):
            return f"rgba({c.red * 255:.0f},{c.green * 255:.0f},{c.blue * 255:.0f},{alpha})"
        fg = rgba("theme_text_color", "theme_fg_color")
        bg = rgba("theme_base_color", "theme_bg_color")
        accent = rgba("theme_selected_bg_color")
        dark = fg.red + fg.green + fg.blue > bg.red + bg.green + bg.blue
        return bg, dict(
            scheme="dark" if dark else "light", fg=css(fg), bg=css(bg),
            muted=css(fg, 0.64 if dark else 0.74), line=css(fg, 0.2), code=css(fg, 0.08),
            tint=css(accent, 0.3), accent=css(accent), link="#6cb0ff" if dark else "#0969da",
        )

    def apply_theme(self, force=False):
        """Match the OS light/dark theme live without reloading the page or losing scroll/selection."""
        bg, colors = self.palette()
        if not force and colors == self.palette_now:
            return
        self.palette_now = colors
        self.view.set_background_color(bg)
        self.page = PAGE % dict(colors, column=COLUMN, size=f"{self.panel.letter:.3f}")
        if self.ready:
            self.run(f"pig.theme({json.dumps(colors)})")

    def run(self, script):
        self.view.evaluate_javascript(script, -1, None, None, None, None, None)

    def loaded(self, _, event):
        from gi.repository import WebKit2
        if event == WebKit2.LoadEvent.FINISHED:
            self.ready, self.shown, self.first = True, {}, True
            self.apply_theme(force=True)
            self.draw(self.result, self.pending)
            GLib.idle_add(lambda: self.panel.find_in_thread() and False)  # words a search found it by, now that there is a page

    def policy(self, _, decision, kind):
        """The page is the conversation and stays it: a click is an action or goes to the browser, nothing loads here."""
        from gi.repository import WebKit2
        if kind == WebKit2.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION and uri == "about:blank" \
                and action.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
            return False  # our own page being put there
        decision.ignore()
        if action.get_navigation_type() != WebKit2.NavigationType.LINK_CLICKED:
            pass
        elif uri.startswith("act:"):
            self.actions.get(uri[4:], lambda: None)()
        elif uri.startswith(("http://", "https://", "mailto:")):
            subprocess.Popen(["xdg-open", uri], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    def menu(self, _, menu, event, hit):
        from gi.repository import WebKit2
        keep = [WebKit2.ContextMenuAction.COPY, WebKit2.ContextMenuAction.SELECT_ALL]
        if (hit.get_link_uri() or "").startswith(("http", "mailto")):  # a button's own address is nobody's business
            keep.append(WebKit2.ContextMenuAction.COPY_LINK_TO_CLIPBOARD)
        for item in menu.get_items():
            if item.get_stock_action() not in keep:
                menu.remove(item)
        return not menu.get_n_items()

    def act(self, text, action, *args, body=None, style=None, tip=None):
        key = hashlib.sha256(repr((self.secret, text, args)).encode()).hexdigest()[:24]
        self.actions[key] = lambda: action(*args)
        return (f'<a href="act:{key}"' + f' class="{style}"' * bool(style) + f' title="{html.escape(tip or "")}"' * bool(tip)
                + f'>{body or html.escape(text)}</a>')

    def file(self, ref, name):
        """A file in the conversation: a picture is shown, anything else is a button that opens it."""
        if is_picture(name):
            where = f"pig:{ref}/{urllib.parse.quote(name)}"
            return '<div class="picture">' + self.act(name, self.panel.attachment, ref, name, tip="Open at full size",
                                                      body=f'<img src="{where}" alt="{html.escape(named(name))}">') + "</div>"
        return '<div class="files">' + self.act(named(name), self.panel.attachment, ref, name) + "</div>"

    def message(self, m, cont, pending=False, answered=False):
        mine, text, when = m["author"] in brain()["HIM"], m["text"] or "", moment(m["at"])
        parts = []
        if not cont:
            told = html.escape(f"{when:%A %-d %B %Y, %H:%M}" + (f" · {m['model']}" if m.get("model") else ""))
            parts.append(f'<header title="{told}">{when:%H:%M}</header>')
        if mine:
            files = [Path(f).name for f in re.findall(r"\[file: ([^\]]+)\]", text)] + [p.name for p in m.get("files", [])]
            text = re.sub(r"^\(\w+, no caption\)$", "", re.sub(r"\s*\[file: [^\]]+\]", "", text).strip())
            body = "".join(f'<a href="{html.escape(piece)}">{html.escape(piece)}</a>' if is_url else html.escape(piece)
                           for piece, is_url in addresses(text))
            parts.append(f'<div class="said">{body}</div>' * bool(text))
            for path in m.get("files", []) if pending else ():  # on their way: shown from where they are
                if is_picture(path.name):
                    _brain.setdefault("sending", set()).add(str(path))
                    parts.append(f'<div class="picture"><a><img src="pig:local/{urllib.parse.quote(str(path))}" alt=""></a></div>')
                else:
                    parts.append(f'<div class="files"><a>{html.escape(path.name)}</a></div>')
            parts += [self.file("inbox", name) for name in files if not pending]
        else:
            def copy(code, shown):  # a block's Copy button, or a code in the text that is its own button
                return self.act("Copy", self.panel.copy, code, body=shown if shown != "Copy" else None,
                                style="copy" if shown == "Copy" else "code", tip=None if shown == "Copy" else "Click to copy")
            parts.append(f'<div class="said">{md().render(text, {"copy": copy})}</div>' * bool(text))
            if m["attachment"]:
                parts.append(self.file(m["attachment"], m["file"]))
            held = self.panel.held and self.panel.held[1] == m.get("question") and self.panel.held[2]
            gone = self.panel.going.get(m.get("question"))
            if held or gone:  # the answer he just gave: for a few seconds it can still be taken back, then it is on its way
                parts.append('<div class="acts">' + self.act(held or gone, lambda *_: None, "held", style="chosen")
                             + (self.act("Undo", self.panel.undo, style="undo", tip="Ctrl+Z") if held else "") + "</div>")
            elif m.get("question") and not answered:
                choices = [c for c in m["options"].split("|") if c]
                parts.append('<div class="acts">' + "".join(self.act(c, self.panel.answer, m["question"], c, tip=f"Alt+{i}" * (i < 10))
                                                            for i, c in enumerate(choices, 1)) + "</div>")
            if text:
                parts.append('<div class="tools">' + self.act("Copy", self.panel.copy, text) + "</div>")
        if not mine and given_up(text):  # a run that was given up on, not an answer: one line until asked for
            why = html.escape(given_up(text)[1])
            return ["mochi notice", f'<details><summary>{when:%H:%M} · gave up' + f" · {why}" * bool(why)
                    + f'</summary><div class="said">{md().render(text)}</div></details>']
        return [("him" if mine else "mochi") + " cont" * cont + " pending" * pending, "".join(parts)]

    def draw(self, result, pending=()):
        """result: what the leader says the conversation is; pending: what he just sent that has not come back yet."""
        self.result, self.pending = result, list(pending)
        if not self.ready:
            return
        if result is None:  # another conversation is coming: an empty page
            self.actions, self.shown, self.first, self.new = {}, {}, True, None
            return self.run("pig.update([], {}, false)")
        messages = result["messages"]
        have = {m["id"] for m in messages}
        waiting = [p for p in self.pending if p["id"] not in have]
        if self.first:  # where what he has not seen begins, kept there while this conversation is open
            self.new = next((m["id"] for i, m in enumerate(messages) if m.get("new") and i), None)
        order, now, last = [], {}, None
        for m in messages + waiting:
            when, side = moment(m["at"]), m["author"] in brain()["HIM"]
            if not last or last[0].date() != when.date():
                order.append(f"day{when:%Y%m%d}")
                now[order[-1]], last = ["day", day(when)], None
            if m["id"] == self.new:
                if not last and order:  # the day just began above it: one line says both
                    now.pop(order.pop())
                order.append("new")
                now["new"], last = ["new", "New" if last else f"New · {day(when)}"], None
            order.append("m" + re.sub(r"\W", "", m["id"]))
            now[order[-1]] = self.message(m, bool(last) and last[1] == side and (when - last[0]).total_seconds() < 300, m in waiting,
                                          bool(waiting))  # what he is saying in words answers what was asked
            last = (when, side)
        working = result.get("working") or (waiting and {"since": waiting[0]["at"], "model": None})
        if working:
            order.append("working")
            now["working"] = ["working", '<span class="dots"><i></i><i></i><i></i></span>Working '
                              f'<span data-since="{moment(working["since"]).timestamp():.0f}"></span>'
                              + f" · {engine(working.get('model'))}" * bool(working.get("model")) + self.act("Stop", self.panel.stop)]
        fresh = {k: v for k, v in now.items() if self.shown.get(k) != v}
        self.shown = now
        self.run(f"pig.update({json.dumps(order)}, {json.dumps(fresh)}, {json.dumps(self.first)})")
        self.first = False

    def question(self):
        """The question in this conversation that is still his to answer: (its number, its answers)."""
        asked = [m for m in (self.result or {}).get("messages", []) if m.get("question")]
        return (asked[-1]["question"], [c for c in asked[-1]["options"].split("|") if c]) if asked else (None, [])


class Panel(Gtk.ApplicationWindow):
    def __init__(self, app):
        from gi.repository import Handy
        super().__init__(application=app, title="Mochi", name="mochi")
        self.set_icon_name("xpet-mochi")
        kept, display = remembered(), Gdk.Display.get_default()
        self.set_default_size(kept.get("w", 580), kept.get("h", 700))
        screens = [display.get_monitor(i).get_geometry() for i in range(display.get_n_monitors())]
        if "x" in kept and any(m.x <= kept["x"] < m.x + m.width - 80 and m.y <= kept["y"] < m.y + m.height - 80 for m in screens):
            self.move(kept["x"], kept["y"])
        self.font = Pango.FontDescription.from_string(Gtk.Settings.get_default().props.gtk_font_name)
        self.points = max(8, self.font.get_size() / Pango.SCALE)
        dots = Gdk.Screen.get_default().get_resolution()
        self.letter = self.points * (dots if dots > 0 else 96) / 72  # the text's size in pixels
        self.zoom, self.sizes = kept.get("zoom", 1.0), Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.sizes, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

        self.bar = Gtk.HeaderBar(title="Mochi", show_close_button=True)
        self.set_titlebar(self.bar)
        self.back, inside = button("", self.show_list, None, None, "Back to the list (Esc)"), Gtk.Box(spacing=2)
        self.back.remove(self.back.get_child())
        self.waits = Gtk.Label()  # how many questions wait for him out there
        self.waits.get_style_context().add_class("count")
        inside.add(Gtk.Image.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.MENU))
        inside.add(self.waits)
        inside.show_all()
        self.back.add(inside)
        self.finder = Gtk.ToggleButton(image=Gtk.Image.new_from_icon_name("edit-find-symbolic", Gtk.IconSize.MENU),
                                       tooltip_text="Find in everything said (Ctrl+K)")
        self.fresh = button("", self.new_ask, None, "document-new-symbolic", "Ask something new (Ctrl+N)")
        for widget in (self.back, self.finder, self.fresh):
            widget.set_no_show_all(True)
            self.bar.pack_start(widget)

        over = Gtk.Overlay()
        self.add(over)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        over.add(main)
        self.toast_label = Gtk.Label(halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=64, no_show_all=True)
        self.toast_label.get_style_context().add_class("toast")
        over.add_overlay(self.toast_label)
        over.set_overlay_pass_through(self.toast_label, True)
        self.notice = label("", "banner", True)
        self.notice.set_no_show_all(True)
        main.pack_start(self.notice, False, False, 0)
        self.leaflet = Handy.Leaflet(child_transition_duration=0, mode_transition_duration=0)  # no slide: it left the list blank at times
        main.pack_start(self.leaflet, True, True, 0)

        # the list
        self.side = Pane(340, 420)
        self.side.set_hexpand(False)
        self.leaflet.add(self.side)
        self.search = Gtk.SearchEntry(placeholder_text="Find in everything said…", width_request=316)
        self.searchbar = Gtk.SearchBar()
        self.searchbar.add(self.search)
        self.searchbar.connect_entry(self.search)
        self.side.pack_start(self.searchbar, False, False, 0)
        self.finder.bind_property("active", self.searchbar, "search-mode-enabled", GObject.BindingFlags.BIDIRECTIONAL)
        self.search.connect("search-changed", lambda *_: self.find(self.search.get_text().strip()))
        self.searchbar.connect("notify::search-mode-enabled", lambda *_: self.searchbar.get_search_mode() or self.find(""))
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.side.pack_start(self.scroll, True, True, 0)
        self.rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.rows.connect("row-activated", lambda _, row: self.show_thread(row.item["conv"], row.item["title"]))
        self.rows.connect("button-press-event", self.row_menu)
        self.rows.set_header_func(self.heading)
        self.nothing = self.placeholder("")
        self.rows.set_placeholder(self.nothing)
        self.scroll.add(self.rows)
        self.ask = Composer("Ask Mochi something new…", self.send)
        self.ask.get_style_context().add_class("under")
        self.ask.show_all()
        self.ask.set_no_show_all(True)  # only while the window is narrow: wide, he writes under the conversation
        self.side.pack_end(self.ask, False, False, 0)

        line = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.leaflet.add(line)
        self.leaflet.child_set_property(line, "navigatable", False)

        # the conversation
        self.pane = Pane(430, 430)
        self.pane.set_hexpand(True)
        self.leaflet.add(self.pane)
        self.findbar, self.needle = Gtk.SearchBar(), Gtk.SearchEntry(placeholder_text="Find in this conversation…", width_request=380)
        found = Gtk.Box(spacing=8)
        self.count = label("", "when")
        found.add(self.needle)
        found.add(self.count)
        self.findbar.add(found)
        self.findbar.connect_entry(self.needle)
        self.pane.pack_start(self.findbar, False, False, 0)
        self.needle.connect("search-changed", lambda *_: self.find_in_thread(True))
        self.needle.connect("activate", lambda *_: self.thread and self.thread.view.get_find_controller().search_next())
        self.findbar.connect("notify::search-mode-enabled", lambda *_: self.findbar.get_search_mode() or self.unfind())
        self.stack, self.thread = Gtk.Stack(), None
        self.stack.add_named(self.placeholder(""), "none")
        self.pane.pack_start(self.stack, True, True, 0)
        self.reply = Composer("Reply…", self.send)
        self.clamp = Handy.Clamp(maximum_size=10, tightening_threshold=10)  # the reply box as wide as the lines above it
        self.clamp.add(self.reply)
        self.clamp.show_all()
        self.clamp.set_no_show_all(True)
        self.pane.pack_end(self.clamp, False, False, 0)

        self.cid, self.query, self.listed, self.threaded, self.pending = None, "", None, None, []
        self.drafts = {(int(k) if k != "new" else None): (v, [], None) for k, v in (kept.get("drafts") or {}).items()}
        self.ask.put(kept.get("ask", ""), [], None)
        self.reply.put(*self.drafts.pop(None, ("", [], None)))
        self.busy, self.asked, self.sticky, self.opened, self.settling = set(), {"list": 0, "thread": 0}, 0, False, 0
        self.held, self.sought, self.marked = None, "", None  # an answer he can still take back; words to show, and where they are shown
        self.going, self.closing = {}, False  # answers on their way to the leader; the window is being closed
        self.again, self.became = None, {}  # a conversation whose last ask goes back in the box; lone messages that became conversations
        self.theme_pending = 0
        self.resize_text()
        self.timer = GLib.timeout_add_seconds(2, self.tick)
        self.connect("destroy", self.closed)
        self.connect("key-press-event", self.key)
        self.connect("configure-event", self.moved)
        self.connect("style-updated", self.retheme)
        settings = Gtk.Settings.get_default()
        self._theme_hooks = [
            (settings, settings.connect("notify::gtk-theme-name", self.retheme)),
            (settings, settings.connect("notify::gtk-application-prefer-dark-theme", self.retheme)),
        ]
        self.leaflet.connect("notify::folded", lambda *_: self.arrange())
        self.leaflet.connect("notify::visible-child", lambda *_: self.arrange())
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", lambda _, context, x, y, data, info, when: self.composer().attach(
            GLib.filename_from_uri(u)[0] for u in data.get_uris() or [] if u.startswith("file://")))

    def placeholder(self, text):
        widget = Gtk.Label(label=text, justify=Gtk.Justification.CENTER, valign=Gtk.Align.CENTER)
        widget.get_style_context().add_class("empty")
        widget.show()
        return widget

    # ---- the window itself

    def wide(self):
        return not self.leaflet.get_folded()

    def in_thread(self):
        """A conversation is on screen (beside the list when the window is wide, instead of it when narrow)."""
        return self.cid is not None and (self.wide() or self.leaflet.get_visible_child() is self.pane)

    def composer(self):
        """Where he would write right now: under the conversation, or (narrow, on the list) under the list."""
        return self.reply if self.wide() or self.in_thread() else self.ask

    def arrange(self):
        """Narrow, the window is the list or one conversation; wide, both, and the one box to write in is on the right."""
        wide = self.wide()
        if not wide and self.cid is None and self.leaflet.get_visible_child() is not self.side:
            self.leaflet.set_visible_child(self.side)  # nothing open and no room for an empty half: the list
        # The new ask he was writing is in the box he can see: under the list when narrow, on the right when wide.
        if not wide and self.cid is None:
            shown, kept = self.ask, (self.reply.text(), self.reply.files, self.reply.retry)
        elif not wide:
            shown, kept = self.ask, self.drafts.get(None, ("", [], None))
        elif self.cid is None:
            shown, kept = self.reply, (self.ask.text(), self.ask.files, self.ask.retry)
        else:
            shown, kept = None, None
        if shown and (kept[0] or kept[1]) and not (shown.text() or shown.files):
            shown.put(*kept)
            self.drafts.pop(None, None) if self.cid is not None else (self.reply if shown is self.ask else self.ask).put("", [], None)
        alone = not wide and self.in_thread()  # the conversation has the whole window
        self.back.set_visible(alone)
        self.finder.set_visible(not alone)
        self.fresh.set_visible(wide)
        self.fresh.set_sensitive(self.cid is not None)
        self.ask.set_visible(not wide)
        self.clamp.set_visible(wide or self.in_thread())
        title = subject(plain((self.threaded or {}).get("title") or ""))[0] if self.cid is not None else ""
        self.reply.hint.set_text("Reply…" if self.cid is not None else "Ask Mochi something new…")
        self.reply.target.set_text(("↳ " + title) if title else "New ask")
        self.reply.target.set_visible(wide)  # narrow, the title bar already says it
        self.bar.set_title(title if alone and title else "Mochi")
        others = sum(1 for g in (self.listed or {}).get("groups", []) if g["name"] == "Needs you"
                     for i in g["items"] if i["conv"] != self.cid)
        self.waits.set_text(str(others) if others else "")
        self.waits.set_visible(bool(others))
        self.waits.set_tooltip_text("Questions that wait for you in other conversations" if others else None)

    def resize_text(self):
        """Ctrl +/- makes all of it larger or smaller: the list, the boxes and the conversation."""
        self.sizes.load_from_data(f"#mochi {{ font-size: {self.points * self.zoom:.2f}pt; }}".encode())
        self.clamp.set_maximum_size(int(COLUMN * self.letter * self.zoom) + 20)  # its box edge to edge with the text
        self.clamp.set_tightening_threshold(int(COLUMN * self.letter * self.zoom) + 20)
        if self.thread:
            self.thread.view.set_zoom_level(self.zoom)

    def moved(self, *_):
        if not self.settling:
            def save():
                self.settling = 0
                if not self.is_maximized() and self.get_window():
                    (w, h), (x, y) = self.get_size(), self.get_position()
                    remembered(w=w, h=h, x=x, y=y)
            self.settling = GLib.timeout_add(600, save)  # once it has stopped moving

    def retheme(self, *_):
        """Follow OS light/dark changes live (GTK widgets update themselves; the WebKit conversation matches them)."""
        if self.theme_pending or self.closing:
            return
        def apply():
            self.theme_pending = 0
            if not self.closing and self.thread:
                self.thread.apply_theme()
            return False
        self.theme_pending = GLib.idle_add(apply)

    def closed(self, *_):
        """What he was writing waits for the next time the window opens."""
        self.closing = True
        GLib.source_remove(self.timer)
        if self.theme_pending:
            GLib.source_remove(self.theme_pending)
            self.theme_pending = 0
        for obj, hid in self._theme_hooks:
            obj.disconnect(hid)
        self._theme_hooks.clear()
        self.sizes.load_from_data(b"")
        self.undo(False)  # an answer still on hold goes out now
        drafts = dict(self.drafts)
        drafts[self.cid] = (self.reply.text(), [], None)
        remembered(ask=self.ask.text(), drafts={("new" if k is None else str(k)): v[0] for k, v in drafts.items() if v[0]})

    def message(self, text):
        """What is wrong with reaching the leader, until it is reached again."""
        if not self.sticky:
            self.notice.set_text(text or "")
            self.notice.set_visible(bool(text))

    def problem(self, text):
        """Something he did went wrong: said for a while, whatever the next refresh says."""
        if self.sticky:
            GLib.source_remove(self.sticky)
        def over():
            self.sticky = 0
            self.message(None)
        self.sticky = 0
        self.message(text)
        self.sticky = GLib.timeout_add_seconds(9, over) if text else 0

    def toast(self, text):
        self.toast_label.set_text(text)
        self.toast_label.set_margin_bottom(self.composer().get_allocated_height() + 14)  # clear of what he is writing
        self.toast_label.show()
        self.toasted = getattr(self, "toasted", 0) + 1
        mine = self.toasted
        GLib.timeout_add(1500, lambda: mine == self.toasted and self.toast_label.hide() and False)

    def undo(self, taken_back=True, timed_out=False):
        """The answer he just gave waits a few seconds before it goes: taken back, or sent now."""
        if self.held:
            timer, sid, choice = self.held
            self.held = None
            timed_out or GLib.source_remove(timer)
            taken_back or self.deliver(sid, choice)
            self.answers_changed()

    def counted(self, n):
        self.count.set_text(f"{n} found" if self.needle.get_text() else "")

    def copy(self, text):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        self.toast("Copied")

    def key(self, _, e):
        ctrl, alt, focus = e.state & Gdk.ModifierType.CONTROL_MASK, e.state & Gdk.ModifierType.MOD1_MASK, self.get_focus()
        key = latin(e) if ctrl or alt else e.keyval
        if key == Gdk.KEY_Escape:
            if self.findbar.get_search_mode() or self.sought:
                self.findbar.set_search_mode(False)
                self.unfind()
            elif not self.wide() and self.in_thread():
                self.show_list()
            elif self.searchbar.get_search_mode():
                self.searchbar.set_search_mode(False)
            else:
                self.destroy()
        elif ctrl and key in (Gdk.KEY_w, Gdk.KEY_q):
            self.destroy()
        elif ctrl and key == Gdk.KEY_z and self.held:
            self.undo()
        elif key == Gdk.KEY_F1 or ctrl and key in (Gdk.KEY_slash, Gdk.KEY_question):
            self.keys()
        elif ctrl and (key == Gdk.KEY_k or key == Gdk.KEY_f and not self.in_thread()):
            self.leaflet.set_visible_child(self.side)
            self.searchbar.set_search_mode(True)
            GLib.idle_add(lambda: self.search.grab_focus() and False)
        elif ctrl and key == Gdk.KEY_f:
            words = self.sought
            self.findbar.set_search_mode(True)
            words and self.needle.set_text(words)  # carry on from what the search showed
            GLib.idle_add(lambda: self.needle.grab_focus() and False)
        elif ctrl and key == Gdk.KEY_n:
            self.new_ask()
        elif alt and key == Gdk.KEY_Left and not self.wide():
            self.show_list()
        elif alt and key in (Gdk.KEY_Up, Gdk.KEY_Down):
            self.neighbour(-1 if key == Gdk.KEY_Up else 1)
        elif alt and Gdk.KEY_1 <= key <= Gdk.KEY_9:
            self.answer_by_number(key - Gdk.KEY_1)
        elif ctrl and key in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_minus, Gdk.KEY_0, Gdk.KEY_KP_Add, Gdk.KEY_KP_Subtract):
            self.zoom = 1.0 if key == Gdk.KEY_0 else round(min(2.0, max(0.7, self.zoom + (
                -0.1 if key in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract) else 0.1))), 2)
            self.resize_text()
            remembered(zoom=self.zoom)
        elif key in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down) and self.in_thread() and focus is self.reply.view:
            self.thread.run(f"pig.page({-1 if key == Gdk.KEY_Page_Up else 1})")
        elif not isinstance(focus, (Gtk.Entry, Gtk.TextView)) and not (ctrl or alt) and Gdk.keyval_to_unicode(key) > 32 \
                and not (self.thread and focus is self.thread.view):
            self.composer().view.grab_focus()  # just start typing: it goes where he would write
            return False
        else:
            return False
        return True

    def keys(self):
        """What the keyboard does here, for the day he wonders."""
        card = Gtk.MessageDialog(transient_for=self, modal=True, buttons=Gtk.ButtonsType.CLOSE, text="Keys")
        card.format_secondary_text("\n".join(f"{k:<22}{v}" for k, v in (
            ("Just type", "write in the box"), ("Enter / Shift+Enter", "send / new line"), ("↑ ↓ Enter", "walk the list, open"),
            ("Alt+↑ / Alt+↓", "previous / next conversation"), ("Alt+1 … 9", "that answer to the question"),
            ("Ctrl+Z", "take an answer back (4 s)"), ("Ctrl+N", "ask something new"), ("Ctrl+K", "find in everything said"),
            ("Ctrl+F", "find in this conversation"), ("Ctrl + / − / 0", "text size"), ("PgUp / PgDn", "scroll while writing"),
            ("Esc", "back, then close"), ("Ctrl+W", "close"))))
        for child in card.get_message_area().get_children()[1:]:
            child.get_style_context().add_class("monospace")
        card.connect("response", lambda *_: card.destroy())
        card.show_all()

    # ---- asking the leader

    def tick(self):
        if self.get_visible():
            self.load_list()
            self.load_thread()
            for row in self.rows.get_children():  # how long each has been at it
                if row.item["working"]:
                    row.when.set_text(elapsed(row.item["working"]["since"]))
            now = dt.datetime.now().astimezone()  # what never came back is not on its way any more
            self.pending = [p for p in self.pending if (now - moment(p["at"])).total_seconds() < 600]
        return True

    def ask_leader(self, what, route, payload, done, now=False):
        """One refresh of a kind at a time (now: this one regardless, after something he did); only the answer to
        the latest question of its kind counts."""
        if what in self.busy and not now:
            return
        self.busy.add(what)
        self.asked[what] += 1
        mine = self.asked[what]
        def finished(result, error):
            if mine != self.asked[what] or not self.get_application():
                return
            self.busy.discard(what)
            self.message(error)
            if not error:
                done(result)
        background(lambda: request(route, payload), finished)

    def load_list(self, mark=None, now=False):
        query = self.query
        def done(result):
            if result != self.listed or mark:
                self.listed = result
                self.draw_list(result)
        payload = dict(mark or {}, **({"find": query} if query else {}))
        self.ask_leader("list", "/pet-mark" if mark else "/pet-list", payload, done, now or bool(mark))

    def load_thread(self, now=False):
        if not self.in_thread():  # nothing to keep fresh while it is out of sight
            return
        cid = self.cid
        def done(result):
            if cid != self.cid:
                return
            if result["conv"] != cid:  # a lone message has become a conversation: what was his there goes with it
                self.cid = self.became[cid] = result["conv"]
                for sent in self.pending:
                    sent["conv"] = self.cid if sent["conv"] == cid else sent["conv"]
                if cid in self.drafts:
                    self.drafts[self.cid] = self.drafts.pop(cid)
            if self.again == cid:  # asked for again: what he last said there is back in the box, his to send
                self.again = None
                last = next((m["text"] for m in reversed(result["messages"]) if m["author"] in brain()["HIM"]), "")
                last and not self.reply.text() and self.reply.put(re.sub(r"\s*\[file: [^\]]+\]", "", last), [], None)
            have = {m["id"] for m in result["messages"]}
            self.pending = [p for p in self.pending if p["id"] not in have]
            mine = [p for p in self.pending if p["conv"] == self.cid]
            if result != self.threaded or mine != self.thread.pending:
                self.threaded = result
                self.thread.draw(result, mine)
                self.arrange()
                GLib.idle_add(lambda: self.find_in_thread() and False)
        self.ask_leader("thread", "/pet-thread", {"conv": cid, "seen": self.is_active()}, done, now)

    def find(self, query):
        if query != self.query:
            self.query, self.listed = query, None
            self.load_list(now=True)

    def find_in_thread(self, again=False):
        """Show where the words are: the ones in the find bar, or the ones a search of everything found it by."""
        from gi.repository import WebKit2
        words = self.needle.get_text() if self.findbar.get_search_mode() else self.sought
        if not (self.thread and self.thread.ready and words):
            return self.thread and not words and self.unfind()
        how, finder = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND, self.thread.view.get_find_controller()
        if again or self.marked != (self.cid, words):  # once: asking again would walk on to the next one
            self.marked = (self.cid, words)
            self.thread.run("pig.free()")
            finder.search(words, how, 200)
        finder.count_matches(words, how, 200)

    def unfind(self):
        self.sought, self.marked = "", None
        self.count.set_text("")
        if self.thread:
            self.thread.view.get_find_controller().search_finish()

    # ---- the list

    def show_list(self):
        self.unfind()
        self.leaflet.set_visible_child(self.side)
        show(self)
        self.arrange()
        self.load_list()
        row = self.rows.get_selected_row() or self.rows.get_row_at_index(0)
        if row and not isinstance(self.get_focus(), Gtk.TextView):  # the arrows walk the list; typing still lands in the box
            row.grab_focus()

    def new_ask(self):
        """Somewhere to ask something new: under the list when narrow, the empty right-hand side when wide."""
        if self.wide():
            self.leave()
        else:
            self.leaflet.set_visible_child(self.side)
        self.arrange()
        self.composer().view.grab_focus()

    def leave(self):
        """No conversation is open any more."""
        if self.cid is not None:
            self.drafts[self.cid] = (self.reply.text(), self.reply.files, self.reply.retry)
            self.reply.put(*self.drafts.pop(None, ("", [], None)))
        self.cid, self.threaded = None, None
        self.unfind()
        self.asked["thread"] += 1  # an answer still on its way is for nobody
        self.busy.discard("thread")
        self.stack.set_visible_child_name("none")
        self.findbar.set_search_mode(False)
        self.rows.unselect_all()
        if not self.wide():
            self.leaflet.set_visible_child(self.side)
        self.arrange()

    def heading(self, row, before):
        if before and before.group == row.group:
            return row.set_header(None)
        head = Gtk.Box()
        head.get_style_context().add_class("group")
        if row.group == "Needs you":
            head.get_style_context().add_class("needs")
        head.pack_start(Gtk.Label(label=row.group.upper()), False, False, 0)
        if row.group == "New":
            head.pack_end(button("Mark all read", lambda: self.load_list({"as": "read"}), "flat"), False, False, 0)
        head.show_all()
        row.set_header(head)

    def draw_list(self, result):
        first_time = not self.rows.get_children()
        focused = isinstance(self.get_focus(), Gtk.ListBoxRow) or first_time and not (
            isinstance(self.get_focus(), (Gtk.TextView, Gtk.Entry)) and self.composer().text())  # not from under his typing
        at = self.scroll.get_vadjustment().get_value()
        for child in self.rows.get_children():
            child.destroy()
        first = None
        for group in result["groups"]:
            for item in group["items"]:
                row = self.list_row(group["name"], item)
                self.rows.add(row)
                first = first or row
                if item["conv"] == self.cid:
                    self.rows.select_row(row)
                    first = row
        self.nothing.set_text(f"Nothing said about “{self.query}”." if self.query else
                              "Nothing yet.\nWhat you ask and what Mochi tells you appears here.")
        self.rows.show_all()
        if focused and first and not self.in_thread():
            first.grab_focus()
        GLib.idle_add(lambda: self.get_window() and self.scroll.get_vadjustment().set_value(at) and False)
        self.arrange()
        waiting = [i for g in result["groups"] if g["name"] == "Needs you" for i in g["items"]]
        if not self.opened and self.wide() and self.cid is None and waiting and not self.reply.text():
            self.show_thread(waiting[0]["conv"], waiting[0]["title"], present=False)  # wide, and he is asked something: it is open
        self.opened = True

    def list_row(self, group, item):
        row, when = Gtk.ListBoxRow(), moment(item["updated"])
        days = (dt.date.today() - when.date()).days
        row.item = item
        row.group = group if group != "Earlier" else "Today" if days == 0 else "Yesterday" if days == 1 else \
            "This week" if days < 7 else "Older"
        row.get_style_context().add_class("item")
        fresh = bool(item["new"] or item["question"])
        if fresh:
            row.get_style_context().add_class("fresh")
        line = Gtk.Box(spacing=4)
        row.add(line)
        mark = Gtk.Box()
        mark.set_size_request(16, -1)
        if item["working"]:
            spinner = Gtk.Spinner(valign=Gtk.Align.START, margin_top=3)
            spinner.start()
            mark.pack_start(spinner, True, False, 0)
        elif fresh:
            dot = Gtk.Label(label="●", valign=Gtk.Align.START, margin_top=2)
            dot.get_style_context().add_class("mark")
            mark.pack_start(dot, True, False, 0)
        line.pack_start(mark, False, False, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        line.pack_start(box, True, True, 0)
        top = Gtk.Box(spacing=8)
        box.add(top)
        dated = row.group in ("Today", "Yesterday")  # under a heading that names the day, the time is enough
        row.when = label(elapsed(item["working"]["since"]) if item["working"] else f"{when:%H:%M}" if not days or dated else
                         "Yesterday" if days == 1 else f"{when:%a}" if days < 7 else f"{when:%-d %b}", "when")
        row.when.set_tooltip_text(f"{when:%A %-d %B %Y, %H:%M}")
        row.when.set_valign(Gtk.Align.START)
        top.pack_end(row.when, False, False, 0)
        if item["attachment"]:  # what came with it: one click away, without a button in the row
            clip = button("", lambda: self.attachment(item["attachment"], item["file"]), "flat glyph", "mail-attachment-symbolic",
                          named(item["file"]))
            clip.set_valign(Gtk.Align.START)
            top.pack_end(clip, False, False, 0)
        if (self.drafts.get(item["conv"]) or ("",))[0]:
            draft = label("✎", "when")
            draft.set_tooltip_text("You were writing something here")
            draft.set_valign(Gtk.Align.START)
            top.pack_end(draft, False, False, 0)
        # One grammar for every row: what it is about, and under it the latest (or, when he is asked, the question).
        said, asked = plain(item["preview"]), item["question"] and plain(item["question"]["text"])
        title, rest = (plain(item["title"]) or "Conversation", "You: " * item["mine"] + said) if item["his"] else subject(asked or said)
        if asked:
            rest = ending(asked[len(title):].lstrip(" .:;") if asked.startswith(title) else asked)
        elif item["his"] and item["mine"] and said[:60].lower() == title[:60].lower():
            rest = "" if item["working"] else "No answer"  # he asked and nothing was said back: not the same words twice
        failed = given_up(item["preview"]) if not asked else None
        if failed:  # a run that was given up on, not an answer: what was tried, and dimly why
            row.get_style_context().add_class("notice")
            title, rest = subject(plain(failed[0]))[0] or title, "Given up" + f" · {failed[1]}" * bool(failed[1])
        top.pack_start(label(title, "title"), True, True, 0)
        if item.get("hit") and self.query:  # found by a search: the passage, with the words marked
            found = label("", "preview", wrap=True, lines=2)
            pieces = re.split(f"({re.escape(self.query)})", plain(item["hit"]), flags=re.I)
            found.set_markup("".join(f"<b>{GLib.markup_escape_text(piece)}</b>" if i % 2 else GLib.markup_escape_text(piece)
                                     for i, piece in enumerate(pieces)))
            box.add(found)
        elif rest:
            box.add(label(rest, "asked" if asked else "preview", wrap=True, lines=3 if asked else 2 if group == "New" else 1))
        held = self.held and item["question"] and self.held[1] == item["question"]["id"] and self.held[2]
        gone = item["question"] and self.going.get(item["question"]["id"])
        choices = [c for c in item["question"]["options"].split("|") if c] if item["question"] and not (held or gone) else []
        pills = [button(c, lambda c=c: self.answer(item["question"]["id"], c), "pill answer", tip=f"Alt+{i}" if i < 10 else None)
                 for i, c in enumerate(choices, 1)]
        if held or gone:  # the answer he just gave: for a few seconds it can still be taken back, then it is on its way
            pills = [button(held or gone, lambda: None, "pill chosen")] + [button("Undo", self.undo, "pill", tip="Ctrl+Z")] * bool(held)
        if pills:
            box.add(wrapped(pills, (self.leaflet.get_allocated_width() if not self.wide() else 420) - 50, margin_top=3))
        return row

    def row_menu(self, rows, e):
        row = rows.get_row_at_y(int(e.y))
        if e.button != 3 or not row:
            return False
        menu, conv = Gtk.Menu(), row.item["conv"]
        for text, action in filter(None, (("Open", lambda: self.show_thread(conv, row.item["title"])),
                                          row.item["working"] and ("Stop", lambda: self.stop(conv)),
                                          row.item["his"] and not row.item["working"] and ("Ask again…", lambda: self.ask_again(conv, row.item["title"])),
                                          row.item["new"] and ("Mark as read", lambda: self.load_list({"conv": conv, "as": "read"})),
                                          ("Hide until something new is said", lambda: self.hide_conversation(conv)))):
            item = Gtk.MenuItem(label=text)
            item.connect("activate", lambda _, a=action: a())
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(e)
        return True

    def ask_again(self, conv, title):
        self.again = conv
        self.show_thread(conv, title)

    def hide_conversation(self, conv):
        if conv == self.cid:
            self.leave()
        self.load_list({"conv": conv, "as": "hidden"})

    def neighbour(self, step):
        """The conversation above or below the open one in the list, without going back to it."""
        rows = self.rows.get_children()
        at = next((i for i, row in enumerate(rows) if row.item["conv"] == self.cid), None)
        if rows and (at is None or 0 <= at + step < len(rows)):
            row = rows[0 if at is None else at + step]
            self.show_thread(row.item["conv"], row.item["title"])

    def attachment(self, ref, name):
        self.toast("Opening " + named(name) + "…")
        if is_picture(name):
            def got(path, error):
                if not self.get_application():
                    return
                try:
                    error or Picture(self.get_application(), path, named(name))
                except (OSError, GLib.Error) as exc:
                    error = str(exc)
                error and self.problem(error)
            return background(lambda: fetch(ref, name, kept=True), got)
        background(lambda: open_attachment(ref, name), lambda _, error: self.get_application() and (
            error and self.problem(error), self.load_list(now=True)))

    def answer(self, sid, choice):
        """The answer shows where he gave it, with a way to take it back; a few seconds on, it goes."""
        if self.held and self.held[1] != sid:
            self.undo(False)  # one at a time: an earlier one still on hold goes out first
        elif self.held:
            GLib.source_remove(self.held[0])  # he changed his mind about this one: the new answer is the one
        self.held = (GLib.timeout_add(4000, lambda: self.undo(False, True) and False), sid, choice)
        self.answers_changed()

    def answers_changed(self):
        if self.get_application() and not self.closing:
            self.listed and self.draw_list(self.listed)
            self.redraw(self.cid)

    def deliver(self, sid, choice):
        app = self.get_application()
        app and app.hold()  # it goes out even if this was the window closing
        self.going[sid] = choice
        def finished(_, error):
            app and app.release()
            self.going.pop(sid, None)
            if not self.get_application() or self.closing:
                return
            if error:
                self.answers_changed()
                return self.problem(error)
            self.load_list(now=True)
            self.load_thread(now=True)
        background(lambda: request("/door", {"event": "answer", "id": f"s{sid}", "answer": choice}), finished)

    def answer_by_number(self, n):
        """Alt+1…9: that answer to the question in the open conversation, or in the row the list is on."""
        row = self.rows.get_selected_row() if not self.in_thread() else None  # the row he can see is marked, nothing less
        sid, choices = self.thread.question() if self.in_thread() else \
            (row.item["question"]["id"], [c for c in row.item["question"]["options"].split("|") if c]) if row and row.item["question"] else (None, [])
        if sid and n < len(choices):
            self.answer(sid, choices[n])

    # ---- one conversation

    def show_thread(self, cid, title=None, present=True):
        already = cid == self.cid and self.thread
        if not self.thread:
            self.thread = Thread(self)
            self.stack.add_named(self.thread.view, "thread")
            self.thread.view.show()
        if cid != self.cid:
            self.drafts[self.cid] = (self.reply.text(), self.reply.files, self.reply.retry)  # what he was writing there waits
            self.cid, self.threaded = cid, {"title": title}
            self.asked["thread"] += 1
            self.busy.discard("thread")
            self.thread.draw(None)
            self.reply.put(*self.drafts.pop(cid, ("", [], None)))
            self.findbar.set_search_mode(False)
            for row in self.rows.get_children():
                if row.item["conv"] == cid:
                    self.rows.select_row(row)
        if self.query:  # found by its words: they are marked in it (once it is on the page)
            self.sought, self.marked = self.query, None
            already and self.find_in_thread()
        self.stack.set_visible_child_name("thread")
        self.leaflet.set_visible_child(self.pane)
        if present:
            show(self)
        self.arrange()
        self.load_thread(now=True)
        self.listed or self.load_list()
        if present:
            self.reply.view.grab_focus()

    def stop(self, conv=None):
        def stopped(result, error):
            if not self.get_application():
                return
            self.toast(error or ("Stopped" if result.get("stopped") else "Nothing was running"))
            self.load_list(now=True)
            self.load_thread(now=True)
        background(lambda: request("/pet-stop", {"conv": conv or self.cid}), stopped)

    def send(self, composer, eid, text, files, model):
        conv, app = self.cid if composer is self.reply else None, self.get_application()
        gone = [f for f in files if not f.is_file()]
        big = [f for f in files if f not in gone and f.stat().st_size > 25 * 2**20]
        if gone or big:
            composer.restore(eid, text, [f for f in files if f not in gone])
            return self.problem(f"{gone[0].name} is not there any more." if gone else
                                f"{big[0].name} is over 25 MB: too large to hand over here.")
        self.problem(None)
        self.findbar.set_search_mode(False)
        self.unfind()  # what he found it by has done its work
        if self.thread and conv is not None:
            self.thread.new = None  # so has the line that showed where the new began
        if conv is not None:  # shown at once, faded until the leader has it
            self.pending.append({"id": eid, "conv": conv, "at": str(dt.datetime.now().astimezone()), "author": "pig",
                                 "text": text, "files": files, "state": "new", "attachment": None})
            self.redraw(conv)
            self.thread.run("pig.end()")
        app.hold()  # it goes out even if he closes the window first
        def work():
            names = []
            for path in files:
                sent = request("/pet-upload", {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode()},
                               timeout=20 + path.stat().st_size / 200_000)
                if not sent or sent.get("error"):
                    raise OSError((sent or {}).get("error") or f"Could not hand {path.name} to Mochi.")
                names.append(sent["file"])
            return request("/pet-turn", dict(id=eid, conv=conv, text=text, files=names, backend=model, ui="ask" if conv is None else "chat"))
        def sent(result, error):
            app.release()
            failed = error or not result.get("accepted")
            if failed and not self.get_application():  # this window is gone: it waits in the one that is open, or for the next
                return app.keep(conv, text, error)
            if not self.get_application():
                return
            where = self.became.get(conv, conv)  # a lone message may have become a conversation meanwhile
            if failed:
                self.pending = [p for p in self.pending if p["id"] != eid]
                if composer is self.reply and where != self.cid:  # he has moved on: it waits where it was written
                    since = self.drafts.get(where, ("", [], None))
                    self.drafts[where] = (text + ("\n" + since[0]) * bool(since[0]), files + [f for f in since[1] if f not in files],
                                         None if since[0] or since[1] else (eid, text, tuple(files)))
                else:
                    composer.restore(eid, text, files)
                self.arrange()
                self.redraw(where)
                return self.problem((error or "Could not confirm it arrived.") + " It is back in the box: Enter tries again.")
            if conv is None:
                self.toast("Mochi is on it")
            self.load_list(now=True)
            self.load_thread(now=True)
        background(work, sent)

    def redraw(self, conv):
        """The open conversation again, with what he has sent that is not in it yet."""
        if conv is not None and conv == self.cid and self.thread and "messages" in (self.threaded or {}):
            self.thread.draw(self.threaded, [p for p in self.pending if p["conv"] == conv])


class App(Gtk.Application):
    panel = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        from gi.repository import Handy
        Handy.init()
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def window(self):
        if not self.panel or not self.panel.get_application():
            self.panel = Panel(self)
        return self.panel

    def keep(self, conv, text, error):
        """Something he sent did not go out and the window he wrote it in is gone: it waits where he will find it."""
        panel = self.panel if self.panel and self.panel.get_application() and not self.panel.closing else None
        if not panel:  # for the next time the window opens
            kept = remembered()
            drafts, key = kept.get("drafts") or {}, "new" if conv is None else str(conv)
            return remembered(drafts=dict(drafts, **{key: text + ("\n" + drafts[key] if drafts.get(key) else "")}))
        if conv is not None and conv == panel.cid or conv is None and panel.cid is None:
            panel.reply.restore(None, text, [])
        else:
            since = panel.drafts.get(conv, ("", [], None))
            panel.drafts[conv] = (text + ("\n" + since[0]) * bool(since[0]), since[1], None)
        panel.arrange()
        panel.problem((error or "Could not confirm it arrived.") + " What you wrote is kept.")

    def do_command_line(self, command):
        what, arg = (command.get_arguments()[1:] + ["list", ""])[:2]
        if what == "compose":
            AskBox(self)
        elif what == "open" and re.fullmatch(r"s\d{1,18}", arg):
            self.hold()  # no window yet, and a page opens in its own: stay until the answer is here
            def look():  # only where it is: he has not seen it until the window shows it
                result = request("/pet-thread", {"said": int(arg[1:]), "seen": False})
                if result and result.get("attachment"):
                    open_attachment(result["attachment"], result["file"])
                return result
            def opened(result, error):
                try:
                    if error:
                        self.window().show_list()
                        self.window().problem(error)
                    elif "conv" in result:
                        self.window().opened = True
                        self.window().show_thread(result["conv"], result["title"])
                finally:
                    self.release()
            background(look, opened)
        else:
            self.window().show_list()
        return 0


if __name__ == "__main__":
    sys.exit(App(application_id="local.mochi.Desktop", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE).run(sys.argv))
