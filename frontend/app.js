const API = location.origin.startsWith("http") ? "" : "http://127.0.0.1:8000";
const $ = (s) => document.querySelector(s);
const inr = (n) => "Rs " + Math.round(n).toLocaleString("en-IN");

let lastCoords = null;
let lastCity = "Chennai";
let autoSpeak = true;
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

function getLang() {
  return $("#voice-lang")?.value || "en";
}

function speakText(text, langCode) {
  if (!autoSpeak || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = langCode === "ta" ? "ta-IN" : "en-IN";
  utter.rate = 1;
  window.speechSynthesis.speak(utter);
}

function startMic(targetInput, btn) {
  if (!SpeechRec) {
    say("Voice input is not supported in this browser. Please use Google Chrome or Edge.", "warn");
    return;
  }
  const rec = new SpeechRec();
  rec.lang = getLang() === "ta" ? "ta-IN" : "en-IN";
  rec.interimResults = false;
  rec.maxAlternatives = 1;

  btn.classList.add("listening");
  rec.onresult = (e) => {
    const transcript = e.results[0][0].transcript;
    targetInput.value = transcript;
    send(transcript);
  };
  rec.onerror = () => {
    say("Could not hear clearly. Please allow microphone access and try again.", "warn");
  };
  rec.onend = () => btn.classList.remove("listening");
  rec.start();
}

function step(name) {
  const order = ["query", "triage", "location", "hospital", "funding"];
  const idx = order.indexOf(name);
  document.querySelectorAll("#path li").forEach((li, k) => {
    li.className = k < idx ? "done" : k === idx ? "on" : "";
  });
}

function addBubble(target, text, cls = "") {
  if (!target) return;
  const d = document.createElement("div");
  d.className = "m " + cls;
  d.textContent = text;
  target.append(d);
  target.scrollTop = target.scrollHeight;
}

function say(text, cls = "") {
  addBubble($("#log"), text, cls);
  addBubble($("#bot-log"), text, cls);
}

async function loadHistory() {
  const log = $("#log");
  const botLog = $("#bot-log");
  log.innerHTML = "";
  botLog.innerHTML = "";
  try {
    const res = await fetch(API + "/api/history");
    const rows = await res.json();
    if (!rows.length) {
      say("Welcome to MedAssist. Describe your symptoms or ask for emergency hospitals and financial schemes.");
      return;
    }
    rows.forEach((r) => {
      const cls = r.role === "user" ? "me" : r.mode === "emergency" ? "warn" : "";
      say(r.message, cls);
    });
  } catch {
    say("Welcome to MedAssist. Start the FastAPI server to enable live responses.", "warn");
  }
}

async function send(text) {
  const msg = text.trim();
  if (!msg) return;
  const lang = getLang();
  say(msg, "me");
  step("triage");
  try {
    const res = await fetch(API + "/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, lang }),
    });
    const r = await res.json();
    document.body.classList.toggle("alert", r.mode === "emergency");
    say(r.reply, r.mode === "emergency" ? "warn" : "");
    speakText(r.reply, r.lang || lang);
    if (r.ask_location) {
      step("location");
      askLocation();
    } else {
      step("query");
    }
  } catch {
    say("Unable to reach the server. Confirm that FastAPI is running on port 8000.", "warn");
  }
}

function askLocation() {
  step("location");
  const panel = $("#panel");
  panel.innerHTML = `
    <div class="fin">
      <button type="button" class="btn-primary" id="loc">Use GPS Location</button>
      <select id="city-sel">
        <option value="Chennai">Chennai</option>
        <option value="Vellore">Vellore</option>
        <option value="Coimbatore">Coimbatore</option>
        <option value="Madurai">Madurai</option>
        <option value="Salem">Salem</option>
        <option value="Bengaluru">Bengaluru</option>
        <option value="Delhi">Delhi</option>
      </select>
      <button type="button" class="btn-mini" id="city-go">Find Hospitals by City</button>
    </div>`;

  $("#loc").onclick = () => {
    if (!navigator.geolocation) {
      say("Geolocation is unavailable in this browser. Select a city instead.", "warn");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        lastCoords = { lat: p.coords.latitude, lon: p.coords.longitude };
        loadHospitals();
      },
      () => say("Location access was blocked. Use the city dropdown in Care Path.", "warn")
    );
  };

  $("#city-go").onclick = () => {
    lastCity = $("#city-sel").value;
    lastCoords = null;
    loadHospitals();
  };
}

async function loadHospitals() {
  step("hospital");
  const kind = $("#h-kind")?.value || "all";
  const q = $("#h-q")?.value || "";
  const qs = new URLSearchParams({ kind, q });
  if (lastCoords) {
    qs.set("lat", lastCoords.lat);
    qs.set("lon", lastCoords.lon);
  } else {
    qs.set("city", lastCity);
  }
  const list = await (await fetch(`${API}/api/hospitals?${qs}`)).json();
  $("#panel").innerHTML = `
    <div class="filters">
      <input id="h-q" placeholder="Search name or city" value="${q}">
      <select id="h-kind">
        <option value="all" ${kind === "all" ? "selected" : ""}>All</option>
        <option value="Government" ${kind === "Government" ? "selected" : ""}>Govt</option>
        <option value="Private" ${kind === "Private" ? "selected" : ""}>Private</option>
      </select>
      <button type="button" class="btn-mini" id="h-apply">Filter</button>
    </div>
    ${list.length ? list.map((h) => `
      <div class="card hosp">
        <b>${h.name}</b>
        <small>${h.city} · ${h.kind} · ${h.phone || ""}<br>${h.distance_km != null ? `${h.distance_km} km (~${h.eta_min} min)` : ""}</small><br>
        <a target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${h.lat},${h.lon}">Get directions →</a>
      </div>`).join("") : `<div class="card"><small>No matching hospitals found.</small></div>`}
    <button type="button" class="btn-primary" id="fund">Finance & Schemes →</button>`;

  $("#h-apply").onclick = loadHospitals;
  $("#fund").onclick = funding;
}

async function funding() {
  step("funding");
  const schemes = await (await fetch(API + "/api/schemes")).json();
  $("#panel").innerHTML = `
    <div class="fin">
      <input id="cost" type="number" placeholder="Estimated cost (Rs)" />
      <input id="sav" type="number" placeholder="Available savings (Rs)" />
      <label style="font-size:14px;"><input type="checkbox" id="ins" /> Active health insurance</label>
      <button type="button" class="btn-primary" id="calc">Calculate Shortfall</button>
    </div>
    <div id="out"></div>
    ${schemes.map((x) => `
      <div class="card sch">
        <b>${x.name}</b>
        <small>${x.covers}<br>Eligibility: ${x.who}<br>How to apply: ${x.apply}</small>
      </div>`).join("")}`;

  $("#calc").onclick = async () => {
    const r = await (await fetch(API + "/api/finance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        estimated_cost: +$("#cost").value || 0,
        savings: +$("#sav").value || 0,
        has_insurance: $("#ins").checked,
      }),
    })).json();
    $("#out").innerHTML = `<div class="card"><b>Shortfall: ${inr(r.shortfall)}</b><small>${r.tips.join("<br>")}</small></div>`;
  };
}

document.addEventListener("DOMContentLoaded", () => {
  $("#form").onsubmit = (e) => {
    e.preventDefault();
    const v = $("#msg").value;
    $("#msg").value = "";
    send(v);
  };
  $("#bot-form").onsubmit = (e) => {
    e.preventDefault();
    const v = $("#bot-msg").value;
    $("#bot-msg").value = "";
    send(v);
  };
  $("#mic-main").onclick = () => startMic($("#msg"), $("#mic-main"));
  $("#mic-bot").onclick = () => startMic($("#bot-msg"), $("#mic-bot"));
  $("#voice-speak-toggle").onclick = () => {
    autoSpeak = !autoSpeak;
    $("#voice-speak-toggle").textContent = autoSpeak ? "🔊 Auto-Speak: ON" : "🔇 Auto-Speak: OFF";
    if (!autoSpeak && "speechSynthesis" in window) window.speechSynthesis.cancel();
  };
  $("#bot-min").onclick = () => $("#side-bot").classList.add("collapsed");
  $("#bot-toggle").onclick = () => $("#side-bot").classList.remove("collapsed");
  $("#hero-chat").onclick = () => {
    $("#side-bot").classList.remove("collapsed");
    $("#bot-msg").focus();
  };
  $("#nav-hospitals").onclick = askLocation;
  $("#nav-finance").onclick = funding;
  $("#btn-print").onclick = () => window.print();
  $("#clear-log").onclick = async () => {
    await fetch(API + "/api/history", { method: "DELETE" });
    loadHistory();
  };
  document.querySelectorAll(".chips button").forEach((b) => {
    b.onclick = () => send(b.dataset.q);
  });
  document.querySelectorAll("[data-open]").forEach((btn) => {
    btn.onclick = () => {
      document.querySelector("#workspace").scrollIntoView({ behavior: "smooth" });
      if (btn.dataset.open === "hospitals") askLocation();
      if (btn.dataset.open === "finance") funding();
      if (btn.dataset.open === "triage") $("#msg").focus();
    };
  });
  loadHistory();
});