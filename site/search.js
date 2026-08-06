/* Client-side search over the archive. No server, no analytics.
   Loads search-index.json once, on first interaction. */
(function () {
  var q = document.getElementById("q");
  var hits = document.getElementById("hits");
  var results = document.getElementById("results");
  var browse = document.getElementById("browse");
  var count = document.getElementById("count");
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip"));
  if (!q) return;

  var docs = null, loading = null, cat = "all";

  function load() {
    if (docs) return Promise.resolve(docs);
    if (!loading) {
      loading = fetch("search-index.json")
        .then(function (r) { return r.json(); })
        .then(function (d) { docs = d; return d; })
        .catch(function () {
          count.hidden = false;
          count.textContent = "Search index failed to load. Browsing still works.";
          return [];
        });
    }
    return loading;
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  var CODE = /^\s*(PIP|PGM|PIR|PEP|PGP)[\s\-\u2013]*(\d+|XX)\b/i;

  function row(d, snippet) {
    var m = CODE.exec(d.t || "");
    var code = m ? (m[1].toUpperCase() + "-" + m[2].toUpperCase()) : "";
    var title = m ? (d.t || "").replace(CODE, "").replace(/^[\s:\u2013-]+/, "") : (d.t || "");
    return '<li class="row">' +
      '<a href="t/' + esc(d.s) + "/" + d.i + '/">' +
      '<span class="row-code mono">' + esc(code) + "</span>" +
      '<span class="row-title">' + esc(title) +
      (snippet ? '<span class="snip">' + snippet + "</span>" : "") +
      "</span></a>" +
      '<span class="row-meta mono"><span class="cat">' + esc(d.cn || "") + "</span>" +
      '<span class="n">' + d.n + " posts</span>" +
      "<time>" + esc((d.d || "").slice(0, 10)) + "</time></span></li>";
  }

  /* Show where in the post text the match landed, not just the title. */
  function excerpt(text, terms) {
    var low = text.toLowerCase(), at = -1, hit = "";
    for (var i = 0; i < terms.length; i++) {
      var p = low.indexOf(terms[i]);
      if (p > -1 && (at === -1 || p < at)) { at = p; hit = terms[i]; }
    }
    if (at === -1) return "";
    var start = Math.max(0, at - 70), out = text.slice(start, start + 190);
    var safe = esc((start > 0 ? "\u2026" : "") + out + "\u2026");
    var re = new RegExp("(" + hit.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig");
    return safe.replace(re, "<mark>$1</mark>");
  }

  function apply() {
    var raw = q.value.trim().toLowerCase();
    var terms = raw ? raw.split(/\s+/).filter(Boolean) : [];

    if (!terms.length) {
      results.hidden = true;
      browse.hidden = false;
      count.hidden = cat === "all";
      if (cat !== "all") {
        var shown = 0;
        document.querySelectorAll("#browse .row").forEach(function (li) {
          var ok = li.getAttribute("data-cat") === cat;
          li.hidden = !ok;
          if (ok) shown++;
        });
        document.querySelectorAll("#browse .year").forEach(function (sec) {
          sec.hidden = !sec.querySelector(".row:not([hidden])");
        });
        count.textContent = shown + " topics in this category";
      } else {
        document.querySelectorAll("#browse .row, #browse .year").forEach(function (el) {
          el.hidden = false;
        });
      }
      return;
    }

    load().then(function (all) {
      var out = [];
      for (var i = 0; i < all.length; i++) {
        var d = all[i];
        if (cat !== "all" && String(d.c) !== cat) continue;
        var hayTitle = (d.t || "").toLowerCase();
        var hayAll = hayTitle + " " + (d.x || "").toLowerCase();
        var every = terms.every(function (t) { return hayAll.indexOf(t) > -1; });
        if (!every) continue;
        // Title matches first, then recency: proposals are usually looked up by code.
        var score = terms.every(function (t) { return hayTitle.indexOf(t) > -1; }) ? 0 : 1;
        out.push({ d: d, score: score });
      }
      out.sort(function (a, b) {
        return a.score - b.score || (b.d.d || "").localeCompare(a.d.d || "");
      });
      hits.innerHTML = out.map(function (o) {
        return row(o.d, o.score ? excerpt(o.d.x || "", terms) : "");
      }).join("");
      count.hidden = false;
      count.textContent = out.length + (out.length === 1 ? " topic" : " topics") +
        ' matching "' + q.value.trim() + '"';
      results.hidden = false;
      browse.hidden = true;
    });
  }

  var t;
  q.addEventListener("input", function () {
    clearTimeout(t);
    t = setTimeout(apply, 120);
  });
  q.addEventListener("focus", load);

  chips.forEach(function (c) {
    c.addEventListener("click", function () {
      chips.forEach(function (o) { o.classList.remove("on"); });
      c.classList.add("on");
      cat = c.getAttribute("data-cat");
      apply();
    });
  });

  /* Deep-link searches: /?q=PIP-33 */
  var pre = new URLSearchParams(location.search).get("q");
  if (pre) { q.value = pre; apply(); }
})();
