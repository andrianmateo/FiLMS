/* Small helpers shared by the three games. All text is inserted with textContent, never innerHTML. */
(function () {
  function getCookie(name) {
    var match = document.cookie.split("; ").find(function (row) { return row.indexOf(name + "=") === 0; });
    return match ? decodeURIComponent(match.split("=")[1]) : "";
  }

  function el(tag, props, kids) {
    var node = document.createElement(tag);
    Object.keys(props || {}).forEach(function (key) {
      if (key === "class") node.className = props[key];
      else if (key === "text") node.textContent = props[key];
      else if (key.indexOf("on") === 0) node.addEventListener(key.slice(2), props[key]);
      else node.setAttribute(key, props[key]);
    });
    (kids || []).forEach(function (kid) { if (kid) node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid); });
    return node;
  }

  function post(url, data) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": getCookie("csrftoken") },
      body: JSON.stringify(data),
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (body) { return { ok: res.ok, status: res.status, data: body }; });
    });
  }

  function showResult(stage, result, backUrl, noun) {
    stage.textContent = "";
    var pct = result.total ? Math.round((100 * result.score) / result.total) : 0;
    var headline = pct === 100 ? "Perfect." : pct >= 70 ? "Nice work." : pct >= 40 ? "Good start. Try again to improve." : "Review the summary, then try again.";
    var hero = el("div", { class: "panel result-hero" }, [
      el("div", { class: "big", text: result.score + " / " + result.total }),
      el("h2", { text: headline }),
      el("p", { class: "muted", text: "You earned " + result.points + " point" + (result.points === 1 ? "" : "s") + "." }),
    ]);
    if (result.new_badges && result.new_badges.length) {
      var list = el("div", { class: "new-badges" });
      result.new_badges.forEach(function (b) {
        list.appendChild(el("div", { class: "new-badge" }, [
          el("span", { class: "icon", text: b.icon, "aria-hidden": "true" }),
          el("div", {}, [el("strong", { text: "New badge: " + b.name }), el("div", { class: "small", text: b.description })]),
        ]));
      });
      hero.appendChild(list);
    }
    hero.appendChild(el("div", { class: "row", style: "justify-content:center;margin-top:1.2rem" }, [
      el("button", { class: "btn", type: "button", text: "Play again", onclick: function () { window.location.reload(); } }),
      el("a", { class: "btn secondary", href: backUrl, text: "Back to " + (noun || "the module") }),
    ]));
    stage.appendChild(hero);
    hero.setAttribute("tabindex", "-1");
    hero.focus();
  }

  function showError(stage, message, retry) {
    var box = el("div", { class: "feedback no", role: "alert" }, [el("strong", { text: message })]);
    if (retry) box.appendChild(el("div", { style: "margin-top:.6rem" }, [el("button", { class: "btn small", type: "button", text: "Try again", onclick: retry })]));
    stage.appendChild(box);
  }

  window.Films = { el: el, post: post, showResult: showResult, showError: showError };
})();
