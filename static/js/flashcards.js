(function () {
  var F = window.Films, el = F.el;
  var game = document.getElementById("game");
  var stage = document.getElementById("stage");
  var counter = document.getElementById("counter");
  var deck = JSON.parse(document.getElementById("cards-data").textContent);
  var queue = deck.slice(), requeued = {}, seen = {}, known = {}, total = deck.length, done = 0;

  function show() {
    stage.textContent = "";
    if (!queue.length) return finish();
    var card = queue[0];
    counter.textContent = "Card " + Math.min(done + 1, total) + " of " + total;
    var flipped = false;
    var front = el("div", { class: "flip-face" }, [el("span", { class: "label", text: "Term" }), el("div", { class: "term", text: card.term })]);
    var back = el("div", { class: "flip-face flip-back" }, [el("span", { class: "label", text: "Meaning" }), el("div", { class: "def", text: card.definition })]);
    var inner = el("div", { class: "flip-inner", role: "button", tabindex: "0", "aria-pressed": "false", "aria-label": "Flip card" }, [front, back]);
    var wrap = el("div", { class: "flip" }, [inner]);
    var actions = el("div", { class: "row hidden", style: "justify-content:center" }, [
      el("button", { class: "btn secondary", type: "button", text: "Still learning", onclick: function () { rate(false); } }),
      el("button", { class: "btn", type: "button", text: "Got it", onclick: function () { rate(true); } }),
    ]);
    var flipBtn = el("button", { class: "btn secondary", type: "button", text: "Show meaning", onclick: flip });

    function flip() {
      flipped = !flipped;
      wrap.classList.toggle("flipped", flipped);
      inner.setAttribute("aria-pressed", String(flipped));
      if (flipped) { actions.classList.remove("hidden"); flipBtn.classList.add("hidden"); }
    }
    inner.addEventListener("click", flip);
    inner.addEventListener("keydown", function (e) { if (e.key === " " || e.key === "Enter") { e.preventDefault(); flip(); } });
    stage.appendChild(wrap);
    stage.appendChild(el("div", { class: "row", style: "justify-content:center" }, [flipBtn]));
    stage.appendChild(actions);
  }

  function rate(gotIt) {
    var card = queue.shift();
    seen[card.id] = true;
    if (gotIt) { known[card.id] = true; done += 1; }
    else if (!requeued[card.id]) { requeued[card.id] = true; queue.push(card); }
    else { done += 1; }
    show();
  }

  function finish() {
    counter.textContent = "";
    stage.appendChild(el("p", { class: "muted", text: "Saving your result…" }));
    var payload = { seen: Object.keys(seen).map(Number), known: Object.keys(known).map(Number) };
    function send() {
      F.post(game.dataset.submitUrl, payload).then(function (res) {
        stage.textContent = "";
        if (res.ok) F.showResult(stage, res.data, game.dataset.backUrl, "the module");
        else F.showError(stage, res.data.error || "Your result could not be saved.", send);
      }).catch(function () { stage.textContent = ""; F.showError(stage, "Your result could not be saved. Check your connection.", send); });
    }
    send();
  }

  show();
})();
