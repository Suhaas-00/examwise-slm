(function () {
  "use strict";

  function getSessionId() {
    var root = document.getElementById("chat-app");
    return root ? root.getAttribute("data-session-id") || "" : "";
  }

  function renderSlots(payload) {
    var box = document.getElementById("understanding-chips");
    if (!box) return;
    var parts = [];
    if (payload.topic) parts.push("Topic: " + payload.topic);
    if (payload.course) parts.push("Course: " + payload.course);
    if (payload.semester) parts.push("Semester: " + payload.semester);
    box.innerHTML = parts
      .map(function (txt) {
        return '<span class="slot-chip">' + escapeHtml(txt) + "</span>";
      })
      .join(" ");
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderStage(text) {
    var el = document.getElementById("stage-progress");
    if (el) el.textContent = text;
  }

  function renderResultCard(payload) {
    var sid = getSessionId();
    return fetch("/ui/result-card", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Session-Id": sid,
      },
      body: JSON.stringify(payload),
    })
      .then(function (r) {
        return r.text();
      })
      .then(function (html) {
        var region = document.getElementById("result-region");
        if (region) region.innerHTML = html;
      });
  }

  function handleSseText(rawText) {
    var lines = rawText.split(/\r?\n/);
    var currentEvent = null;
    var lastResult = null;
    for (var i = 0; i < lines.length; i += 1) {
      var line = lines[i];
      if (line.indexOf("event: ") === 0) {
        currentEvent = line.slice(7).trim();
      } else if (line.indexOf("data: ") === 0 && currentEvent) {
        var data = JSON.parse(line.slice(6));
        if (currentEvent === "understood") {
          renderSlots(data);
        } else if (currentEvent === "stage") {
          renderStage("Checking: " + (data.stage || ""));
        } else if (currentEvent === "clause") {
          renderStage("Checked clause: " + (data.clause || ""));
        } else if (currentEvent === "result" || currentEvent === "error") {
          lastResult = data;
        }
        currentEvent = null;
      }
    }
    if (lastResult) {
      renderStage("Complete");
      return renderResultCard(lastResult);
    }
    return Promise.resolve();
  }

  function submitQuestion(questionText) {
    var sid = getSessionId();
    var semSel = document.getElementById("semester-select");
    var sem = semSel ? semSel.value : null;
    renderStage("Submitting...");
    return fetch("/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Session-Id": sid,
      },
      body: JSON.stringify({ question: questionText, semester: sem }),
    })
      .then(function (r) {
        return r.text();
      })
      .then(handleSseText);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var form = document.getElementById("chat-form");
    var input = document.getElementById("question-input");
    if (form && input) {
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var q = input.value.trim();
        if (!q) return;
        submitQuestion(q);
      });
    }

    var chips = document.querySelectorAll(".suggestion-chip");
    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        if (input) {
          input.value = chip.getAttribute("data-prompt") || chip.textContent || "";
          input.focus();
        }
      });
    });
  });
})();
