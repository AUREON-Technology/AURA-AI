// AURA plans and prices page (/plans).
//
// Reads the API's public plan list (GET /api/v3/public/plans) and draws one card per plan. That
// list is built from the same pricing service a checkout uses, so the price shown is the price a
// new subscriber pays on the web or desktop: VAT included, per month, per seat for per-seat plans.
// Nothing about any person is read, and nothing is written to the page as HTML: every value goes
// in through textContent. The page's policy allows this file and a connection to the API, nothing
// else (aura_web/nginx/security-headers-plans.conf).
"use strict";

(function () {
  var NAMES = { free: "Free", pro: "Pro", team: "Team" };
  var ORDER = { free: 0, pro: 1, team: 2 };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function planName(id) {
    return NAMES[id] || id.charAt(0).toUpperCase() + id.slice(1);
  }

  // Piastres to "EGP 171" or "EGP 171.50".
  function egp(piastres) {
    var whole = piastres % 100 === 0;
    var value = (piastres / 100).toLocaleString("en-US", {
      minimumFractionDigits: whole ? 0 : 2,
      maximumFractionDigits: 2,
    });
    return "EGP " + value;
  }

  function count(n) {
    return n.toLocaleString("en-US");
  }

  function size(bytes) {
    var gib = 1024 * 1024 * 1024;
    var mib = 1024 * 1024;
    if (bytes >= gib) return count(Math.round((bytes / gib) * 10) / 10) + " GB";
    return count(Math.round(bytes / mib)) + " MB";
  }

  function audience(plan) {
    var kinds = plan.workspace_kinds || [];
    if (kinds.indexOf("team") !== -1 && kinds.indexOf("personal") !== -1) return "For your own workspace or a team";
    if (kinds.indexOf("team") !== -1) return "For a team workspace";
    return "For one person";
  }

  function seats(plan) {
    if (plan.min_seats === plan.max_seats) return plan.min_seats === 1 ? "1 seat" : count(plan.min_seats) + " seats";
    return count(plan.min_seats) + " to " + count(plan.max_seats) + " seats";
  }

  function limits(plan) {
    var items = [];
    items.push(
      count(plan.messages_per_month) +
        (plan.messages_pooled_per_seat
          ? " messages a month per seat, shared by the whole team"
          : " messages a month"),
    );
    items.push(
      plan.tokens_per_user_per_month > 0
        ? count(plan.tokens_per_user_per_month) + " AI tokens a month for each member"
        : "No token limit",
    );
    items.push(size(plan.storage_bytes) + " of knowledge storage");
    items.push(plan.engineer ? "Engineer agent included" : "No Engineer agent");
    items.push(seats(plan));
    return items;
  }

  function card(plan) {
    var article = el("article", "plan-card");
    article.setAttribute("aria-labelledby", "plan-" + plan.id);
    var title = el("h3", null, planName(plan.id));
    title.id = "plan-" + plan.id;
    article.appendChild(title);
    article.appendChild(el("p", "plan-for", audience(plan)));

    var price = el("p", "plan-price");
    var paid = typeof plan.price_piastres === "number" && plan.price_piastres > 0;
    if (paid) {
      price.appendChild(el("span", "plan-amount", egp(plan.price_piastres)));
      price.appendChild(
        el("span", "plan-unit", plan.price_per_seat ? "per seat a month, VAT included" : "a month, VAT included"),
      );
    } else if (plan.id === "free") {
      price.appendChild(el("span", "plan-amount", "EGP 0"));
      price.appendChild(el("span", "plan-unit", "free, no payment needed"));
    } else {
      price.appendChild(el("span", "plan-unit", "Price not announced yet"));
    }
    article.appendChild(price);

    if (paid && plan.price_per_seat && plan.min_seats > 1) {
      article.appendChild(
        el(
          "p",
          "plan-extra",
          "From " + egp(plan.price_piastres * plan.min_seats) + " a month for " + count(plan.min_seats) + " seats",
        ),
      );
    }
    if (paid && typeof plan.sale_percent === "number" && plan.sale_percent > 0) {
      article.appendChild(el("p", "plan-sale", plan.sale_percent + "% off when you pay on the web or in the desktop app"));
    }

    var list = el("ul", "plan-limits");
    limits(plan).forEach(function (text) {
      list.appendChild(el("li", null, text));
    });
    article.appendChild(list);

    // The page's call to action: the site's button (.btn, install.css), not a small tag (WEB-2).
    var cta = el("a", "btn plan-cta", paid ? "Get " + planName(plan.id) + " in the app" : "Start free in the app");
    cta.href = "/app/";
    article.appendChild(cta);
    return article;
  }

  function sorted(plans) {
    return plans.slice().sort(function (a, b) {
      var ra = a.id in ORDER ? ORDER[a.id] : 99;
      var rb = b.id in ORDER ? ORDER[b.id] : 99;
      if (ra !== rb) return ra - rb;
      return (a.price_piastres || 0) - (b.price_piastres || 0);
    });
  }

  function failed(status) {
    status.textContent = "";
    status.appendChild(document.createTextNode("We couldn't load the current prices just now. Please try again later. Every plan and its price is also shown in the "));
    var link = el("a", null, "AURA app");
    link.href = "/app/";
    status.appendChild(link);
    status.appendChild(document.createTextNode(", on the Plan and usage page, before you pay."));
  }

  function start() {
    var page = document.getElementById("plans-page");
    var status = document.getElementById("plans-status");
    var grid = document.getElementById("plans");
    if (!page || !status || !grid) return;
    var api = (page.getAttribute("data-api") || "").replace(/\/+$/, "");

    fetch(api + "/api/v3/public/plans", { credentials: "omit", headers: { Accept: "application/json" } })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (body) {
        var plans = body && Array.isArray(body.plans) ? body.plans : [];
        if (plans.length === 0) throw new Error("no plans");
        sorted(plans).forEach(function (plan) {
          grid.appendChild(card(plan));
        });
        status.textContent = "";
        status.hidden = true;
        grid.hidden = false;
      })
      .catch(function () {
        failed(status);
      });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
