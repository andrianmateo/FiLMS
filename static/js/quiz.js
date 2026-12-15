(function () {
  var F = window.Films, el = F.el;
  var game = document.getElementById("game");
  var stage = document.getElementById("stage");
  var dotsBox = document.getElementById("dots");
  var questions = JSON.parse(document.getElementById("quiz-data").textContent);
  var seconds = parseInt(game.dataset.seconds, 10) || 30;
  var index = 0, answers = [], timerId = null, outcomes = [];

  function drawDots() {
    dotsBox.textContent = "";
    questions.forEach(function (q, i) {
      var cls = outcomes[i] === true ? "ok" : outcomes[i] === false ? "no" : i === index ? "now" : "";
      dotsBox.appendChild(el("i", { class: cls }));
    });
  }

  function stopTimer() { if (timerId) { clearInterval(timerId); timerId = null; } }

  function show() {
    stopTimer();
    stage.textContent = "";
    drawDots();
    var q = questions[index];
    var left = seconds;
    var bar = el("span");
    var timer = el("div", { class: "timer", "aria-hidden": "true" }, [bar]);
    var stem = el("div", { class: "stem-big", id: "stem", text: q.text });
    var options = el("div", { class: "options", role: "group", "aria-labelledby": "stem" });
    var feedback = el("div", { "aria-live": "polite" });
    var next = el("button", { class: "btn hidden", type: "button", text: index === questions.length - 1 ? "Finish quiz" : "Next question", onclick: advance });
    var locked = false;

    function choose(choice, button) {
      if (locked) return;
      locked = true;
      stopTimer();
      Array.prototype.forEach.call(options.children, function (b) { b.disabled = true; });
      F.post(game.dataset.checkUrl, { question_id: q.id, choice: choice }).then(function (res) {
        if (!res.ok) { locked = false; Array.prototype.forEach.call(options.children, function (b) { b.disabled = false; }); F.showError(feedback, res.data.error || "Could not check that answer.", null); return; }
        answers.push({ id: q.id, choice: choice });
        outcomes[index] = !!res.data.correct;
        var rightBtn = options.children[res.data.correct_index];
        if (rightBtn) rightBtn.classList.add("right");
        if (button && !res.data.correct) button.classList.add("wrong");
        feedback.textContent = "";
        var msg = choice === -1 ? "Time is up. The correct answer is highlighted." : res.data.correct ? "Correct." : "Not quite. The correct answer is highlighted.";
        var box = el("div", { class: "feedback " + (res.data.correct ? "ok" : "no") }, [el("strong", { text: msg })]);
        if (res.data.explanation) box.appendChild(el("div", { class: "small", style: "margin-top:.3rem", text: res.data.explanation }));
        feedback.appendChild(box);
        drawDots();
        next.classList.remove("hidden");
        next.focus();
      });
    }

    q.choices.forEach(function (text, i) {
      var b = el("button", { class: "option", type: "button", onclick: function (ev) { choose(i, ev.currentTarget); } }, [
        el("span", { class: "ltr", text: q.type === "tf" ? (i === 0 ? "T" : "F") : "ABCD"[i], "aria-hidden": "true" }),
        el("span", { text: text }),
      ]);
      options.appendChild(b);
    });

    stage.appendChild(el("div", { class: "panel" }, [timer, stem, options, feedback, el("div", { style: "margin-top:1rem" }, [next])]));
    var started = Date.now();
    timerId = setInterval(function () {
      var elapsed = (Date.now() - started) / 1000;
      left = Math.max(0, seconds - elapsed);
      bar.style.width = (100 * left / seconds) + "%";
      if (left <= 0) choose(-1, null);
    }, 250);
  }

  function advance() {
    if (index < questions.length - 1) { index += 1; show(); return; }
    finish();
  }

  function finish() {
    stopTimer();
    drawDots();
    stage.textContent = "";
    stage.appendChild(el("p", { class: "muted", text: "Saving your score…" }));
    F.post(game.dataset.submitUrl, { answers: answers }).then(function (res) {
      stage.textContent = "";
      if (res.ok) F.showResult(stage, res.data, game.dataset.backUrl, "the module");
      else F.showError(stage, res.data.error || "Your score could not be saved.", finish);
    }).catch(function () { stage.textContent = ""; F.showError(stage, "Your score could not be saved. Check your connection.", finish); });
  }

  show();
})();
