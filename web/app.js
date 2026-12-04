let appState = null;
let selectedWanMode = "PPPoE";
let pendingScanData = null;

function esc(str) {
  return String(str ?? "").replace(/[&<>"']/g, s => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[s]));
}

function showToast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3000);
}

async function api(path, body = null) {
  const opts = body !== null
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

function setStatus(kind, msg) {
  const dot = document.getElementById("statusDot");
  dot.className = "dot " + (kind === "online" ? "dot-online" : kind === "err" ? "dot-err" : "dot-idle");
  document.getElementById("statusText").textContent = msg;
}

function switchTab(name) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + name));
}

function setWanMode(mode) {
  selectedWanMode = mode;
  document.getElementById("modePPPoE").classList.toggle("active", mode === "PPPoE");
  document.getElementById("modeDynamic").classList.toggle("active", mode === "Dynamic IP");
  document.getElementById("pppoeFields").style.display = mode === "PPPoE" ? "block" : "none";
  document.getElementById("dynamicHint").style.display = mode === "Dynamic IP" ? "block" : "none";
}

function deviceIcon(dtype) {
  const d = (dtype || "").toLowerCase();
  if (d.includes("cctv") || d.includes("dvr")) return "📹";
  if (d.includes("tv")) return "📺";
  if (d.includes("pc") || d.includes("laptop")) return "💻";
  if (d.includes("printer")) return "🖨️";
  return "📱";
}

function renderState(st) {
  appState = st;
  const btnConn = document.getElementById("btnConnect");
  const btnRef = document.getElementById("btnPageRefresh");

  if (st.connected) {
    setStatus("online", `GW: ${st.gw_ip} • ${st.saved_view.model || "Router"}`);
    btnConn.textContent = "Logout";
    btnConn.className = "btn btn-danger";
    btnRef.disabled = false;
  } else {
    setStatus(st.error ? "err" : "idle", st.error || (st.gw_ip ? `GW: ${st.gw_ip} (সংযুক্ত নয়)` : "ডিসকানেক্টেড"));
    btnConn.textContent = "Scan";
    btnConn.className = "btn btn-emerald";
    btnRef.disabled = true;
  }

  // Setup Tab
  const hasView = st.connected && st.saved_view && st.saved_view.model;
  document.getElementById("setupDisconnected").style.display = hasView ? "none" : "block";
  document.getElementById("setupConnected").style.display = hasView ? "block" : "none";
  if (!hasView && st.error) {
    document.getElementById("disconnectReason").textContent = st.error;
  }

  if (hasView) {
    const v = st.saved_view;
    document.getElementById("viewModel").textContent = v.model || "-";
    document.getElementById("viewGw").textContent = st.gw_ip || "-";
    document.getElementById("viewWanMode").textContent = v.wan_mode || "-";
    document.getElementById("viewWanStatus").textContent = v.wan_status || "-";

    if (v.wan_mode === "PPPoE" || v.wan_mode === "Dynamic IP") {
      setWanMode(v.wan_mode);
    }
    document.getElementById("inpPppUser").value = v.pppoe_username || "";
    document.getElementById("inpPppPass").value = v.pppoe_password || "";
    document.getElementById("inpSsid24").value = v.wifi_24g_ssid || "";
    document.getElementById("inpPass24").value = v.wifi_24g_password || "";

    const dbBox = document.getElementById("dualBandBox");
    dbBox.style.display = v.dual_band ? "flex" : "none";
    if (v.dual_band) {
      document.getElementById("inpSsid5").value = v.wifi_5g_ssid || "";
      document.getElementById("inpPass5").value = v.wifi_5g_password || "";
    }

    document.getElementById("fwNowText").textContent = `বর্তমান অবস্থা: ${v.firewall_enabled ? "ON" : "OFF"}`;
    document.getElementById("remNowText").textContent = `বর্তমান অবস্থা: ${v.remote_mgmt_enabled ? "ON" : "OFF"}`;
    document.getElementById("pingNowText").textContent = `বর্তমান অবস্থা: ${v.wan_ping_blocked ? "Blocked" : "Allowed"}`;
    document.getElementById("chkWanPing").checked = !!v.wan_ping_blocked;
    document.getElementById("tzNowText").textContent = `বর্তমান অবস্থা: ${v.timezone || "N/A"}`;
  }

  // Clients Tab
  const clients = st.clients || [];
  document.getElementById("clientCountBadge").textContent = clients.length;
  const listEl = document.getElementById("clientsList");
  listEl.innerHTML = "";
  if (!st.connected) {
    listEl.innerHTML = `<div class="glass-card empty-card"><p class="sw-sub">ডিভাইস দেখতে আগে রাউটারে কানেক্ট করুন।</p></div>`;
  } else if (clients.length === 0) {
    listEl.innerHTML = `<div class="glass-card empty-card"><p class="sw-sub">কোনো সক্রিয় DHCP ডিভাইস পাওয়া যায়নি।</p></div>`;
  } else {
    clients.forEach(c => {
      const card = document.createElement("div");
      card.className = "glass-card client-card";
      const statusHtml = c.is_blocked
        ? `<span class="pill-blocked">BLOCKED</span>`
        : `<span class="pill-active">ACTIVE</span>`;
      card.innerHTML = `
        <div class="client-left">
          <div class="client-ico">${deviceIcon(c.device_type)}</div>
          <div>
            <div class="client-name">${esc(c.display_name)}</div>
            <div class="client-meta">${esc(c.device_type)} • ${esc(c.connection)} • ${statusHtml}</div>
          </div>
        </div>
      `;
      const btn = document.createElement("button");
      btn.className = c.is_blocked ? "btn btn-emerald btn-sm" : "btn btn-danger btn-sm";
      btn.textContent = c.is_blocked ? "Unblock" : "Block";
      btn.addEventListener("click", () => toggleClient(c._mac, !c.is_blocked, c.display_name));
      card.appendChild(btn);
      listEl.appendChild(card);
    });
  }

  // Adapters List
  const adList = document.getElementById("adaptersList");
  adList.innerHTML = "";
  (st.adapters || []).forEach(name => {
    const li = document.createElement("li");
    li.textContent = name;
    adList.appendChild(li);
  });

  // Manual Login Modal
  if (st.need_manual_login) {
    document.getElementById("loginUserWrap").style.display = st.login_mode === "pass_only" ? "none" : "block";
    document.getElementById("loginPass").value = "";
    document.getElementById("loginModal").style.display = "flex";
  } else {
    document.getElementById("loginModal").style.display = "none";
  }
}

function askConfirm(title, msg, onYes) {
  document.getElementById("confirmTitle").textContent = title;
  document.getElementById("confirmMsg").textContent = msg;
  const modal = document.getElementById("confirmModal");
  modal.style.display = "flex";
  const okBtn = document.getElementById("btnConfirmOk");
  const newBtn = okBtn.cloneNode(true);
  okBtn.parentNode.replaceChild(newBtn, okBtn);
  newBtn.addEventListener("click", () => {
    modal.style.display = "none";
    onYes();
  });
}

async function doConnectOrLogout() {
  if (appState && appState.connected) {
    setStatus("idle", "Logout হচ্ছে...");
    renderState(await api("/api/logout", {}));
    showToast("সফলভাবে Logout হয়েছে");
    return;
  }
  setStatus("idle", "গেটওয়ে ও অটো-লগইন চেক হচ্ছে...");
  try {
    renderState(await api("/api/connect", {}));
  } catch (e) {
    setStatus("err", e.message);
    showToast(e.message);
  }
}

async function doPageRefresh() {
  setStatus("idle", "পেজ রিফ্রেশ হচ্ছে...");
  try {
    renderState(await api("/api/refresh", {}));
    showToast("লাইভ তথ্য রিফ্রেশ হয়েছে");
  } catch (e) {
    showToast(e.message);
  }
}

async function doFullReload() {
  setStatus("idle", "পুরো সফটওয়্যার ও অ্যাডাপ্টার রিলোড হচ্ছে...");
  document.getElementById("scanPreview").style.display = "none";
  try {
    renderState(await api("/api/reload", {}));
    showToast("Full Reload সম্পন্ন!");
  } catch (e) {
    setStatus("err", e.message);
    showToast(e.message);
  }
}

async function toggleClient(mac, block, name) {
  setStatus("idle", `${block ? "Block" : "Unblock"} করা হচ্ছে: ${name}...`);
  try {
    renderState(await api("/api/client/toggle", { mac, block }));
    showToast(`${name} ${block ? "Blocked" : "Unblocked"} হয়েছে`);
  } catch (e) {
    showToast(e.message);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab-btn").forEach(b => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  document.getElementById("modePPPoE").addEventListener("click", () => setWanMode("PPPoE"));
  document.getElementById("modeDynamic").addEventListener("click", () => setWanMode("Dynamic IP"));

  document.querySelectorAll(".eye-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const inp = document.getElementById(btn.dataset.target);
      inp.type = inp.type === "password" ? "text" : "password";
    });
  });

  document.getElementById("btnConnect").addEventListener("click", doConnectOrLogout);
  document.getElementById("btnPageRefresh").addEventListener("click", doPageRefresh);
  document.getElementById("btnClientsRefresh").addEventListener("click", doPageRefresh);
  document.getElementById("btnFullReload").addEventListener("click", doFullReload);

  document.getElementById("btnConfirmCancel").addEventListener("click", () => {
    document.getElementById("confirmModal").style.display = "none";
  });
  document.getElementById("btnLoginCancel").addEventListener("click", () => {
    document.getElementById("loginModal").style.display = "none";
  });
  document.getElementById("btnLoginSubmit").addEventListener("click", async () => {
    const u = document.getElementById("loginUser").value.trim();
    const p = document.getElementById("loginPass").value;
    setStatus("idle", "লগইন যাচাই হচ্ছে...");
    try {
      renderState(await api("/api/connect", { username: u, password: p }));
    } catch (e) {
      showToast(e.message);
    }
  });

  document.getElementById("btnSaveSetup").addEventListener("click", () => {
    askConfirm("সেটআপ কনফার্ম", `${selectedWanMode} এবং Wi-Fi সেটিংস রাউটারে সেভ করবেন?`, async () => {
      setStatus("idle", "সেটিংস সেভ হচ্ছে...");
      try {
        const payload = {
          mode: selectedWanMode,
          pppoe_user: document.getElementById("inpPppUser").value,
          pppoe_pass: document.getElementById("inpPppPass").value,
          ssid_24: document.getElementById("inpSsid24").value,
          wifi_pass_24: document.getElementById("inpPass24").value,
          ssid_5g: document.getElementById("inpSsid5").value,
          wifi_pass_5g: document.getElementById("inpPass5").value,
          toggle_firewall: document.getElementById("chkFw").checked,
          enable_remote: document.getElementById("chkRemote").checked,
          forbid_wan_ping: document.getElementById("chkWanPing").checked,
          timezone_dhaka: document.getElementById("chkTz").checked,
        };
        renderState(await api("/api/setup", payload));
        showToast("রাউটার সেটআপ সফলভাবে সেভ হয়েছে!");
      } catch (e) {
        showToast(e.message);
      }
    });
  });

  document.getElementById("btnReboot").addEventListener("click", () => {
    askConfirm("Reboot Router", "রাউটারটি রিস্টার্ট করতে চান? প্রায় ১ মিনিট Wi-Fi বন্ধ থাকবে।", async () => {
      try {
        const res = await api("/api/system", { action: "reboot" });
        showToast(res.message);
      } catch (e) { showToast(e.message); }
    });
  });

  document.getElementById("btnFactoryReset").addEventListener("click", () => {
    askConfirm("DANGER: Factory Reset", "সব সেটিংস মুছে রাউটার ফ্যাক্টরি রিসেট করবেন?", async () => {
      try {
        const res = await api("/api/system", { action: "factory_reset" });
        showToast(res.message);
      } catch (e) { showToast(e.message); }
    });
  });

  document.getElementById("btnScanAdapter").addEventListener("click", async () => {
    const prev = document.getElementById("scanPreview");
    prev.style.display = "block";
    prev.innerHTML = "রাউটার স্ক্যান হচ্ছে...";
    try {
      const res = await api("/api/adapter/scan", {});
      pendingScanData = res;
      const s = res.signature;
      const f = res.features || {};
      const activeCount = Object.values(f).filter(Boolean).length;
      prev.innerHTML = `
        <div><b>Brand:</b> ${esc(s.brand)} | <b>Model:</b> ${esc(s.model_hint)}</div>
        <div><b>Login Mode:</b> ${esc(s.login_mode)} | <b>Protocol:</b> ${esc(s.protocol)}</div>
        <div><b>Detected Features:</b> ${activeCount}টি</div>
        <button id="btnSaveAdapterNow" class="btn btn-emerald" style="width:100%; margin-top:10px;">💾 Save New Adapter & Reload</button>
      `;
      document.getElementById("btnSaveAdapterNow").addEventListener("click", async () => {
        const saved = await api("/api/adapter/save", pendingScanData);
        showToast(`অ্যাডাপ্টার সেভ হয়েছে: ${saved.file}`);
        doFullReload();
      });
    } catch (e) {
      prev.innerHTML = `<span style="color:#f87171;">স্ক্যান ব্যর্থ: ${esc(e.message)}</span>`;
    }
  });

  doConnectOrLogout();
});
