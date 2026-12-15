(function () {
  var F = window.Films, el = F.el;
  var game = document.getElementById("game");
  var stage = document.getElementById("stage");
  var data = JSON.parse(document.getElementById("match-data").textContent);
  var pairs = {};          // termId -> definitionId
  var pairNumber = {};     // termId -> number shown on both items
  var selectedTerm = null, nextNumber = 1, finished = false;
  var termButtons = {}, defButtons = {};

  function defTaken(defId) { return Object.keys(pairs).find(function (t) { return pairs[t] === defId; }); }

  function refresh() {
    data.terms.forEach(function (t) {
      var b = termButtons[t.id], num = pairNumber[t.id];
      b.classList.toggle("sel", selectedTerm === t.id);
      b.classList.toggle("paired", pairs[t.id] !== undefined);
      b.querySelector(".pair").textContent = num || "";
    });
    data.definitions.forEach(function (d) {
      var owner = defTaken(d.id);
      var b = defButtons[d.id];
      b.classList.toggle("paired", owner !== undefined);
      b.querySelector(".pair").textContent = owner !== undefined ? pairNumber[owner] : "";
    });
    check.disabled = Object.keys(pairs).length !== data.terms.length;
    status.textContent = Object.keys(pairs).length + " of " + data.terms.length + " matched";
  }

  function clickTerm(t) {
    if (finished) return;
    if (pairs[t.id] !== undefined) { delete pairs[t.id]; delete pairNumber[t.id]; selectedTerm = t.id; }
    else selectedTerm = selectedTerm === t.id ? null : t.id;
    refresh();
  }

  function clickDef(d) {
    if (finished) return;
    var owner = defTaken(d.id);
    if (owner !== undefined) { owner = Number(owner); delete pairs[owner]; delete pairNumber[owner]; selectedTerm = owner; refresh(); return; }
    if (selectedTerm === null) return;
    pairs[selectedTerm] = d.id;
    pairNumber[selectedTerm] = nextNumber++;
    selectedTerm = null;
    refresh();
  }

  var status = el("span", { class: "muted", "aria-live": "polite" });
  var check = el("button", { class: "btn", type: "button", text: "Check my matches", disabled: "disabled", onclick: submit });
  var termCol = el("div", {}, [el("h3", { text: "Terms" })]);
  var defCol = el("div", {}, [el("h3", { text: "Meanings" })]);

  data.terms.forEach(function (t) {
    var b = el("button", { class: "m-item", type: "button", onclick: function () { clickTerm(t); } }, [el("span", { class: "pair", "aria-hidden": "true" }), el("span", { text: t.text })]);
    termButtons[t.id] = b; termCol.appendChild(b);
  });
  data.definitions.forEach(function (d) {
    var b = el("button", { class: "m-item", type: "button", onclick: function () { clickDef(d); } }, [el("span", { class: "pair", "aria-hidden": "true" }), el("span", { text: d.text })]);
    defButtons[d.id] = b; defCol.appendChild(b);
  });

  stage.appendChild(el("p", { class: "muted", text: "Pick a term, then pick its meaning. Pick a matched item again to undo it." }));
  stage.appendChild(el("div", { class: "match" }, [termCol, defCol]));
  stage.appendChild(el("div", { class: "row", style: "margin-top:1rem" }, [check, status]));

  function submit() {
    if (finished) return;
    finished = true; check.disabled = true;
    var matches = {};
    Object.keys(pairs).forEach(function (t) { matches[t] = pairs[t]; });
    F.post(game.dataset.submitUrl, { matches: matches }).then(function (res) {
      if (!res.ok) { finished = false; check.disabled = false; F.showError(stage, res.data.error || "Your result could not be saved.", null); return; }
      res.data.results.forEach(function (r) {
        var tb = termButtons[r.term_id];
        tb.classList.add(r.correct ? "right" : "wrong");
        if (!r.correct) {
          var fix = el("span", { class: "fix", text: "Correct meaning: " + r.correct_definition });
          tb.lastChild.appendChild(fix);
        }
        var chosen = defButtons[pairs[r.term_id]];
        if (chosen) chosen.classList.add(r.correct ? "right" : "wrong");
      });
      var summary = el("div", { class: "row", style: "margin-top:1rem" }, [el("button", { class: "btn", type: "button", text: "See my score", onclick: function () { F.showResult(stage, res.data, game.dataset.backUrl, "the module"); } })]);
      stage.appendChild(summary);
    }).catch(function () { finished = false; check.disabled = false; F.showError(stage, "Your result could not be saved. Check your connection.", null); });
  }
  refresh();
})();
