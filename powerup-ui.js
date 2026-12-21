/* ==========================================================================
   DUYK POWER UP AI ASSISTANT — FRONTEND CONTROLLER & LIVE 32-BEAT PLAYER (v4.0)
   Tách biệt hoàn toàn khỏi app.js của stylefit.vn để bảo toàn tính năng ghép nhạc.
   ========================================================================== */
(function () {
  "use strict";

  const puState = {
    initialized: false,
    authenticated: false,
    shareMode: false,
    shareCode: "",
    coach: null,
    quota: null,
    lockedExercises: [],
    history: [],
    modeOptions: [],
    equipmentOptions: [],
    focusOptions: [],

    builderOpen: true,
    trainingMode: "music", // "music" | "intensive"
    workSec: 45,
    restSec: 15,
    rounds: 3,

    focus: "upper",
    numExercises: 4,
    equipment: ["dumbbell_1kg", "dumbbell_2kg", "dumbbell_3kg", "step_bench", "stick", "mini_band", "pull_band", "bodyweight"],
    avoidJoints: [],
    promptText: "",
    deepMode: false,
    useCustomMusic: false,
    customMusic: null, // { title, bpm, durationSec, sessionId }

    plan: null,
    activeSlot: 0,
    showHanaEmbed: false,
    isGenerating: false,
    pollTimer: null,
    animTimer: null,
    animShowingStart: false,

    // Live Workout Player (32-Beat Metronome OR 3-Color Intensive Countdown)
    liveOpen: false,
    livePlaying: false,
    liveBpm: 125.0,
    liveElapsedSec: 0,
    audioCtx: null,
    nextNoteTime: 0,
    schedulerTimer: null,
    beatIndex: 0, // 0..31
    muteClick: false,
    enableVoiceCue: true,
    wakeLock: null,
    bgAudioUrl: null,

    intQueue: [],
    intIdx: 0,
    intRemSec: 0,
    intTimer: null,
    intTotalSec: 0,
    intElapsedSec: 0,
    intTargetKcal: 180,
  };

  const ICONS = {
    play: '<polygon points="6 4 20 12 6 20 6 4"/>',
    pause: '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    prev: '<polyline points="15 18 9 12 15 6"/>',
    next: '<polyline points="9 18 15 12 9 6"/>',
    skipPrev: '<polygon points="19 20 9 12 19 4 19 20"/><line x1="5" y1="19" x2="5" y2="5"/>',
    skipNext: '<polygon points="5 4 15 12 5 20 5 4"/><line x1="19" y1="5" x2="19" y2="19"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    bolt: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    history: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    lock: '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    youtube: '<polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/>',
    alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    chevDown: '<polyline points="6 9 12 15 18 9"/>',
    volumeOn: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    volumeOff: '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/>',
    close: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    ext: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
  };

  function puIcon(name, cls = "") {
    const body = ICONS[name] || "";
    return `<svg class="pu-ico ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function splitExerciseName(nameVi) {
    const s = String(nameVi || "").trim();
    const m = s.match(/^(.+?)\s*\(([^)]+)\)\s*$/);
    if (m) {
      return { main: m[1].trim(), sub: m[2].trim() };
    }
    return { main: s, sub: "" };
  }

  function mediaUrl(url, ex) {
    if (!url) return "";
    if (ex && (ex.media_source === "hana_real_video_mp4" || ex.media_source === "studio_real_video_mp4")) {
      return url + (url.includes("?") ? "&" : "?") + "v=hana36";
    }
    return url;
  }

  function showToast(msg, isError = false) {
    const el = document.getElementById("puToastBanner");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("is-error", Boolean(isError));
    el.classList.remove("hidden");
    clearTimeout(el._hideTimer);
    el._hideTimer = setTimeout(() => el.classList.add("hidden"), 4200);
  }

  const TOKEN_STORAGE_KEY = "duyk_pu_session_token";
  let memorySessionToken = "";

  function getStoredToken() {
    if (memorySessionToken) return memorySessionToken;
    try {
      const saved = window.localStorage.getItem(TOKEN_STORAGE_KEY) || "";
      if (saved) {
        memorySessionToken = saved;
        return saved;
      }
    } catch (_) {}
    return "";
  }

  function setStoredToken(tok) {
    memorySessionToken = String(tok || "").trim();
    try {
      if (memorySessionToken) {
        window.localStorage.setItem(TOKEN_STORAGE_KEY, memorySessionToken);
      } else {
        window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    } catch (_) {}
  }

  async function apiJson(url, options = {}) {
    const mergedHeaders = {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    };
    const tok = getStoredToken();
    if (tok && !mergedHeaders["X-PowerUp-Token"]) {
      mergedHeaders["X-PowerUp-Token"] = tok;
    }
    const opts = {
      credentials: "same-origin",
      ...options,
      headers: mergedHeaders,
    };
    const res = await fetch(url, opts);
    let data = {};
    try {
      data = await res.json();
    } catch (_) {}
    if (!res.ok) {
      if (res.status === 401 && !String(url).includes("/api/powerup/auth/login")) {
        setStoredToken("");
        puState.authenticated = false;
        puState.coach = null;
        puState.isGenerating = false;
        renderApp();
      }
      const detail = data.detail || data.error || `Lỗi HTTP ${res.status}`;
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // --------------------------------------------------------------------------
  // KHỞI TẠO & CHUYỂN TAB AN TOÀN (KHÔNG ĐỤNG APP.JS)
  // --------------------------------------------------------------------------
  const origSwitch = window.switchSuiteTab;
  window.switchSuiteTab = function (tabKey, btn, autoScroll = false) {
    if (typeof origSwitch === "function") {
      origSwitch(tabKey, btn, autoScroll);
    }
    const isPu = tabKey === "powerup";
    document.body.classList.toggle("pu-tab-active", isPu);
    const tabBtn = document.getElementById("tabBtnPowerup");
    const pane = document.getElementById("suitePanePowerup");
    if (tabBtn) tabBtn.classList.toggle("active", isPu);
    if (pane) {
      pane.classList.toggle("hidden", !isPu);
      pane.classList.toggle("active", isPu);
    }
    if (isPu && !puState.initialized) {
      initPowerupModule();
    }
  };

  function checkPowerupRoute() {
    const params = new URLSearchParams(window.location.search);
    const shareCode = (params.get("powerup_share") || "").trim();
    const h = window.location.hash;
    const p = window.location.pathname;
    if (shareCode) {
      puState.shareCode = shareCode;
      puState.shareMode = true;
      window.switchSuiteTab("powerup", null, true);
      loadSharedPlan(shareCode);
      return;
    }
    if (h === "#power-up" || h === "#powerup" || p === "/powerup") {
      window.switchSuiteTab("powerup", null, true);
    }
  }

  document.addEventListener("DOMContentLoaded", checkPowerupRoute);
  window.addEventListener("hashchange", checkPowerupRoute);

  async function initPowerupModule() {
    puState.initialized = true;
    if (puState.shareMode && puState.shareCode) return;
    try {
      const me = await apiJson("/api/powerup/me", { method: "GET", headers: {} });
      applySessionPayload(me);
    } catch (err) {
      renderApp();
    }
  }

  function applySessionPayload(data) {
    if (data && data.session_token) {
      setStoredToken(data.session_token);
    } else if (data && data.authenticated === false) {
      setStoredToken("");
    }
    puState.authenticated = Boolean(data.authenticated);
    puState.coach = data.coach || null;
    puState.quota = data.quota || null;
    puState.lockedExercises = data.locked_exercises || [];
    puState.history = data.history || [];
    puState.modeOptions = data.mode_options || [];
    puState.equipmentOptions = data.equipment_options || [];
    puState.focusOptions = data.focus_options || [];
    if (puState.coach && Array.isArray(puState.coach.equipment) && puState.coach.equipment.length) {
      puState.equipment = [...puState.coach.equipment];
    }
    renderApp();
  }

  async function loadSharedPlan(code) {
    puState.initialized = true;
    const root = document.getElementById("puRootContainer");
    if (root) {
      root.innerHTML = `<div class="pu-card pu-empty-state">Đang tải giáo án từ HLV StyleFit...</div>`;
    }
    try {
      const res = await apiJson(`/api/powerup/share/${encodeURIComponent(code)}`, { method: "GET", headers: {} });
      puState.shareMode = true;
      puState.plan = res.plan;
      puState.builderOpen = false;
      puState.activeSlot = 0;
      renderApp();
    } catch (err) {
      puState.shareMode = false;
      if (root) {
        root.innerHTML = `<div class="pu-card pu-empty-state">
          <h3 style="color:#FCA5A5;margin:0 0 8px;">Không mở được link giáo án</h3>
          <p style="margin:0 0 14px;">${esc(err.message)}</p>
          <button type="button" class="pu-btn-primary" onclick="window.puExitShareMode()">${puIcon("lock")} Đăng nhập chế độ HLV</button>
        </div>`;
      }
    }
  }

  window.puExitShareMode = function () {
    puState.shareMode = false;
    puState.shareCode = "";
    puState.plan = null;
    puState.builderOpen = true;
    const url = new URL(window.location.href);
    url.searchParams.delete("powerup_share");
    window.history.replaceState({}, "", url.pathname + "#power-up");
    initPowerupModule();
  };

  // --------------------------------------------------------------------------
  // AUTH ACTIONS (PIN & LOGOUT)
  // --------------------------------------------------------------------------
  window.puLoginWithPin = async function () {
    const input = document.getElementById("puPinInput");
    const errBox = document.getElementById("puPinError");
    const btn = document.getElementById("puLoginBtn");
    const pin = (input?.value || "").trim();
    if (!pin) {
      if (errBox) {
        errBox.textContent = "Vui lòng nhập mã PIN Huấn luyện viên.";
        errBox.classList.remove("hidden");
      }
      input?.focus();
      return;
    }
    if (errBox) errBox.classList.add("hidden");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Đang xác thực...";
    }
    try {
      const data = await apiJson("/api/powerup/auth/login", {
        method: "POST",
        body: JSON.stringify({ pin }),
      });
      if (input) input.value = "";
      applySessionPayload(data);
      showToast(`Chào ${data.coach.name}. Trợ lý Power Up đã sẵn sàng.`);
    } catch (err) {
      if (errBox) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
      input?.focus();
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = `${puIcon("lock")} Mở Khóa Trợ Lý HLV`;
      }
    }
  };

  window.puLogout = async function () {
    stopPreviewAnim();
    stopLivePlayer();
    await apiJson("/api/powerup/auth/logout", { method: "POST", body: "{}" }).catch(() => {});
    setStoredToken("");
    puState.authenticated = false;
    puState.coach = null;
    puState.plan = null;
    puState.builderOpen = true;
    renderApp();
  };

  // --------------------------------------------------------------------------
  // BUILDER CONTROLS
  // --------------------------------------------------------------------------
  window.puToggleBuilder = function (forceState) {
    puState.builderOpen = typeof forceState === "boolean" ? forceState : !puState.builderOpen;
    renderApp();
  };

  window.puSelectMode = function (modeId) {
    puState.trainingMode = modeId === "intensive" ? "intensive" : "music";
    renderApp();
  };

  window.puSelectTimerPreset = function (w, r, rnd) {
    puState.workSec = Number(w) || 45;
    puState.restSec = Number(r) || 15;
    puState.rounds = Number(rnd) || 3;
    renderBuilderChips();
  };

  window.puSelectFocus = function (fid) {
    puState.focus = fid;
    renderBuilderChips();
  };

  window.puSetNumExercises = function (n) {
    puState.numExercises = n;
    renderBuilderChips();
  };

  window.puToggleEquipment = function (eid) {
    const idx = puState.equipment.indexOf(eid);
    if (idx >= 0) {
      if (puState.equipment.length === 1) {
        showToast("Cần giữ ít nhất 1 loại dụng cụ hoặc Thảm / Tay không.", true);
        return;
      }
      puState.equipment.splice(idx, 1);
    } else {
      puState.equipment.push(eid);
    }
    renderBuilderChips();
    apiJson("/api/powerup/profile", {
      method: "PUT",
      body: JSON.stringify({ equipment: puState.equipment }),
    }).catch(() => {});
  };

  window.puToggleAvoidJoint = function (j) {
    const idx = puState.avoidJoints.indexOf(j);
    if (idx >= 0) puState.avoidJoints.splice(idx, 1);
    else puState.avoidJoints.push(j);
    renderBuilderChips();
  };

  window.puFillQuickPrompt = function (txt) {
    const el = document.getElementById("puPromptInput");
    if (el) {
      el.value = txt;
      puState.promptText = txt;
      el.focus();
    }
  };

  window.puToggleCustomMusic = function (enable) {
    puState.useCustomMusic = Boolean(enable);
    const box = document.getElementById("puCustomMusicPanel");
    if (box) box.classList.toggle("hidden", !puState.useCustomMusic);
    document.getElementById("puBtnMusicAuto")?.classList.toggle("active", !puState.useCustomMusic);
    document.getElementById("puBtnMusicCustom")?.classList.toggle("active-cyan", puState.useCustomMusic);
  };

  window.puAnalyzeCustomMusic = async function () {
    const fileEl = document.getElementById("puMusicFile");
    const urlEl = document.getElementById("puMusicUrl");
    const statusEl = document.getElementById("puMusicStatus");
    const urlVal = (urlEl?.value || "").trim();
    const fileObj = fileEl?.files?.[0];
    if (!fileObj && !urlVal) {
      showToast("Chọn file MP3 hoặc dán link YouTube/SoundCloud trước.", true);
      return;
    }
    const fd = new FormData();
    if (fileObj) fd.append("file", fileObj);
    else fd.append("url", urlVal);

    if (statusEl) statusEl.textContent = "Đang đo BPM tự động...";
    try {
      const res = await fetch("/api/tempo/analyze", { method: "POST", body: fd, credentials: "same-origin" });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || "Không đo được BPM.");
      puState.customMusic = {
        title: data.filename,
        bpm: data.bpm,
        durationSec: data.durationSec,
        sessionId: data.sessionId,
      };
      if (statusEl) {
        statusEl.innerHTML = `<span style="color:#4ade80;">Đã khóa <strong>${esc(data.filename)}</strong> · <span class="pu-num">${esc(data.bpm)} BPM</span> (${Math.round(data.durationSec)}s)</span>`;
      }
    } catch (err) {
      if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">${esc(err.message)}</span>`;
    }
  };

  window.puClearAntiRepeat = async function () {
    try {
      await apiJson("/api/powerup/history/clear-lock", { method: "POST", body: "{}" });
      puState.lockedExercises = [];
      showToast("Đã mở khóa toàn bộ bài tập cũ (xóa sổ chống lặp 72h).");
      renderApp();
    } catch (err) {
      showToast(err.message, true);
    }
  };

  // --------------------------------------------------------------------------
  // GỌI AI TẠO GIÁO ÁN (JOB POLLING AN TOÀN QUA CLOUDFLARE TUNNEL)
  // --------------------------------------------------------------------------
  window.puGeneratePlan = async function (forceFresh = false) {
    if (puState.isGenerating) return;
    const promptEl = document.getElementById("puPromptInput");
    if (promptEl) puState.promptText = promptEl.value.trim();

    const customBpmInput = document.getElementById("puManualBpmInput");
    let customMusicPayload = null;
    if (puState.useCustomMusic) {
      if (puState.customMusic) {
        customMusicPayload = puState.customMusic;
      } else if (customBpmInput && parseFloat(customBpmInput.value) > 0) {
        customMusicPayload = {
          title: "Nhạc tự chọn theo BPM",
          bpm: parseFloat(customBpmInput.value),
          durationSec: 190,
        };
      }
    }

    const deepChk = document.getElementById("puDeepModeChk");
    puState.deepMode = Boolean(deepChk?.checked);

    const excludeIds = forceFresh && puState.plan
      ? (puState.plan.exercises || []).map((e) => e.id)
      : [];

    puState.isGenerating = true;
    setGeneratingProgress(true, 10, "Đang gửi yêu cầu tới Trợ lý Power Up...");
    try {
      const startRes = await apiJson("/api/powerup/generate", {
        method: "POST",
        body: JSON.stringify({
          training_mode: puState.trainingMode,
          work_sec: puState.workSec,
          rest_sec: puState.restSec,
          rounds: puState.rounds,
          focus: puState.focus,
          num_exercises: puState.numExercises,
          equipment: puState.equipment,
          avoid_joints: puState.avoidJoints,
          prompt: puState.promptText,
          deep_mode: puState.deepMode,
          force_fresh: Boolean(forceFresh),
          exclude_ids: excludeIds,
          custom_music: puState.trainingMode === "music" ? customMusicPayload : null,
        }),
      });
      await pollPowerupJob(startRes.jobId);
    } catch (err) {
      puState.isGenerating = false;
      setGeneratingProgress(false);
      showToast(err.message, true);
    }
  };

  async function pollPowerupJob(jobId) {
    return new Promise((resolve, reject) => {
      let attempts = 0;
      const tick = async () => {
        attempts += 1;
        if (attempts > 90) {
          puState.isGenerating = false;
          setGeneratingProgress(false);
          reject(new Error("Quá thời gian chờ AI phản hồi."));
          return;
        }
        try {
          const data = await apiJson(`/api/powerup/jobs/${encodeURIComponent(jobId)}`, {
            method: "GET",
            headers: {},
          });
          if (data.status === "running") {
            setGeneratingProgress(true, data.progress || 40, data.stepText || "Đang xử lý...");
            puState.pollTimer = setTimeout(tick, 1100);
          } else if (data.status === "done" && data.result?.plan) {
            puState.isGenerating = false;
            puState.plan = data.result.plan;
            if (data.result.quota) puState.quota = data.result.quota;
            puState.activeSlot = 0;
            puState.showHanaEmbed = false;
            puState.builderOpen = false;
            apiJson("/api/powerup/history", { method: "GET", headers: {} })
              .then((h) => {
                puState.history = h.history || [];
                puState.lockedExercises = h.locked_exercises || [];
                renderApp();
              })
              .catch(() => renderApp());
            renderApp();
            showToast(`Đã tạo giáo án "${puState.plan.title}".`);
            resolve(data);
          } else {
            puState.isGenerating = false;
            setGeneratingProgress(false);
            reject(new Error(data.detail || "Không tạo được giáo án."));
          }
        } catch (err) {
          if (err.status === 404 || attempts > 5) {
            puState.isGenerating = false;
            setGeneratingProgress(false);
            reject(err);
          } else {
            puState.pollTimer = setTimeout(tick, 1400);
          }
        }
      };
      puState.pollTimer = setTimeout(tick, 800);
    });
  }

  function setGeneratingProgress(visible, pct = 0, text = "") {
    const box = document.getElementById("puGenProgressBox");
    const bar = document.getElementById("puGenProgressBar");
    const label = document.getElementById("puGenProgressText");
    const btn = document.getElementById("puGenerateBtn");
    if (btn) btn.disabled = visible;
    if (!box) return;
    box.classList.toggle("hidden", !visible);
    if (bar) bar.style.width = `${pct}%`;
    if (label) label.textContent = text;
  }

  // --------------------------------------------------------------------------
  // PLAN ACTIONS: SWAP 1 BÀI, ĐỔI TẠ, COMMIT, FEEDBACK, SHARE
  // --------------------------------------------------------------------------
  window.puSwitchExercise = function (idx) {
    const total = (puState.plan?.exercises || []).length;
    if (!total) return;
    const bounded = Math.max(0, Math.min(total - 1, Number(idx) || 0));
    stopPreviewAnim();
    puState.activeSlot = bounded;
    puState.showHanaEmbed = false;
    renderPlanViewer();

    const activeChip = document.querySelector("#puSlotRail .pu-slot-chip.active");
    if (activeChip && typeof activeChip.scrollIntoView === "function") {
      activeChip.scrollIntoView({ inline: "center", block: "nearest", behavior: "smooth" });
    }
    if (window.innerWidth <= 768) {
      const stage = document.getElementById("puMediaStage");
      if (stage) {
        const rect = stage.getBoundingClientRect();
        if (rect.top < 95 || rect.top > window.innerHeight * 0.6) {
          const topY = window.scrollY + rect.top - 108;
          window.scrollTo({ top: Math.max(0, topY), behavior: "smooth" });
        }
      }
    }
  };

  window.puToggleHanaEmbed = function () {
    puState.showHanaEmbed = !puState.showHanaEmbed;
    renderPlanViewer();
  };

  window.puSwapCurrentExercise = async function () {
    if (!puState.plan || puState.shareMode) return;
    const btn = document.getElementById("puSwapBtn");
    const reason = prompt("Lý do muốn đổi bài này (để trống nếu chỉ muốn đổi bài khác):", "");
    if (reason === null) return;
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Đang đổi...";
    }
    try {
      const data = await apiJson("/api/powerup/swap", {
        method: "POST",
        body: JSON.stringify({
          session_id: puState.plan.session_id,
          slot_index: puState.activeSlot,
          reason: reason.trim(),
        }),
      });
      puState.plan = data.plan;
      if (data.quota) puState.quota = data.quota;
      renderApp();
      showToast("Đã đổi sang bài tập mới cân bằng nhóm cơ.");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = `${puIcon("refresh")} Đổi bài`;
      }
    }
  };

  window.puChangeSlotWeight = async function (weightKg) {
    if (!puState.plan || puState.shareMode) return;
    try {
      const data = await apiJson(`/api/powerup/sessions/${encodeURIComponent(puState.plan.session_id)}/weight`, {
        method: "POST",
        body: JSON.stringify({
          slot_index: puState.activeSlot,
          weight_kg: weightKg,
        }),
      });
      puState.plan = data.plan;
      renderPlanViewer();
      showToast(weightKg > 0 ? `Đã chuyển sang Tạ đơn ${weightKg}kg.` : "Đã chuyển sang Thảm / Tay không.");
    } catch (err) {
      showToast(err.message, true);
    }
  };

  window.puCommitCurrentPlan = async function () {
    if (!puState.plan || puState.shareMode) return;
    try {
      const res = await apiJson(`/api/powerup/sessions/${encodeURIComponent(puState.plan.session_id)}/commit`, {
        method: "POST",
        body: "{}",
      });
      puState.plan.committed = true;
      if (res.locked_exercises) puState.lockedExercises = res.locked_exercises;
      renderApp();
      showToast("Đã chốt tập. Hệ thống sẽ không lặp các bài này trong 72 giờ tới.");
    } catch (err) {
      showToast(err.message, true);
    }
  };

  window.puSendFeedback = async function (kind) {
    if (!puState.plan || puState.shareMode) return;
    const ex = (puState.plan.exercises || [])[puState.activeSlot];
    if (!ex) return;
    try {
      const res = await apiJson("/api/powerup/feedback", {
        method: "POST",
        body: JSON.stringify({ exercise_id: ex.id, kind }),
      });
      if (kind === "great") showToast(`Đã ghi nhận bạn hợp bài "${splitExerciseName(ex.name_vi).main}".`);
      else if (kind === "too_light") showToast("Đã ghi nhận. Lần sau AI sẽ tăng nhịp hoặc nâng mức tạ.");
      else if (kind === "joint_pain") showToast(`Đã tạm ẩn bài này trong ${res.blocked_days || 30} ngày để bảo vệ khớp.`);
    } catch (err) {
      showToast(err.message, true);
    }
  };

  window.puCopyShareLink = function () {
    if (!puState.plan?.share_code) return;
    const url = `${window.location.origin}/?powerup_share=${encodeURIComponent(puState.plan.share_code)}#power-up`;
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(url).then(() => {
        showToast("Đã sao chép link giáo án gửi Hội viên (không cần PIN).");
      });
    } else {
      prompt("Sao chép link gửi Hội viên:", url);
    }
  };

  window.puOpenTempoFromPlan = function () {
    const ex = (puState.plan?.exercises || [])[puState.activeSlot];
    window.switchSuiteTab("tempo", null, true);
    if (ex?.bpm) {
      const targetBpmEl = document.getElementById("tempoTargetBpmInput");
      if (targetBpmEl) targetBpmEl.value = ex.bpm;
      showToast(`Đã chuyển sang Chỉnh Tempo (gợi ý ${ex.bpm} BPM).`);
    }
  };

  // --------------------------------------------------------------------------
  // VIDEO MOTION CONTROLS & FALLBACK BPM ANIMATION
  // --------------------------------------------------------------------------
  window.puSetVideoSpeed = function (rate) {
    const vid = document.getElementById("puStageVideo");
    if (vid) {
      vid.playbackRate = rate;
      if (vid.paused) vid.play().catch(() => {});
    }
    document.querySelectorAll(".pu-speed-pill[data-rate]").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.rate) === Number(rate));
    });
    const toggleBtn = document.getElementById("puVideoPlayBtn");
    if (toggleBtn) toggleBtn.innerHTML = puIcon("pause");
  };

  window.puToggleStageVideo = function () {
    const vid = document.getElementById("puStageVideo");
    const btn = document.getElementById("puVideoPlayBtn");
    if (!vid) return;
    if (vid.paused) {
      vid.play().catch(() => {});
      if (btn) btn.innerHTML = puIcon("pause");
    } else {
      vid.pause();
      if (btn) btn.innerHTML = puIcon("play");
    }
  };

  window.puTogglePreviewAnim = function () {
    if (puState.animTimer) {
      stopPreviewAnim();
    } else {
      const ex = (puState.plan?.exercises || [])[puState.activeSlot];
      if (!ex) return;
      const bpm = Math.max(60, Math.min(180, Number(ex.bpm || 125)));
      const beatMs = Math.round((60000 / bpm) * 2);
      const imgEl = document.getElementById("puStageMainImg");
      const badgeEl = document.getElementById("puStageMainBadge");
      const btnEl = document.getElementById("puAnimToggleBtn");
      if (btnEl) btnEl.innerHTML = `${puIcon("stop")} Dừng nhịp mẫu`;

      puState.animTimer = setInterval(() => {
        puState.animShowingStart = !puState.animShowingStart;
        if (imgEl) imgEl.src = puState.animShowingStart ? ex.img_start : ex.img_peak;
        if (badgeEl) {
          badgeEl.textContent = puState.animShowingStart ? "Tư thế chuẩn bị (Start)" : "Điểm siết cơ (Peak)";
        }
      }, beatMs);
    }
  };

  function stopPreviewAnim() {
    if (puState.animTimer) {
      clearInterval(puState.animTimer);
      puState.animTimer = null;
    }
    puState.animShowingStart = false;
    const btnEl = document.getElementById("puAnimToggleBtn");
    if (btnEl) btnEl.innerHTML = `${puIcon("play")} Chạy nhịp mẫu theo BPM`;
  }

  // --------------------------------------------------------------------------
  // HISTORY & MASTER ADMIN MODALS
  // --------------------------------------------------------------------------
  window.puOpenHistoryModal = async function () {
    const modal = document.getElementById("puHistoryModal");
    const listEl = document.getElementById("puHistoryModalBody");
    if (!modal || !listEl) return;
    modal.classList.remove("hidden");
    listEl.innerHTML = `<div class="pu-empty-state">Đang tải lịch sử của ${esc(puState.coach?.name)}...</div>`;
    try {
      const res = await apiJson("/api/powerup/history", { method: "GET", headers: {} });
      const rows = res.history || [];
      if (!rows.length) {
        listEl.innerHTML = `<div class="pu-empty-state">Bạn chưa tạo giáo án nào trên tài khoản này.</div>`;
        return;
      }
      listEl.innerHTML = rows.map((r) => {
        const dt = new Date(r.created_at * 1000).toLocaleString("vi-VN");
        return `<div class="pu-modal-row">
          <div>
            <div class="pu-modal-row-title">${esc(r.title)}</div>
            <div class="pu-modal-row-meta">${dt} · ${r.num_exercises} bài · ${r.committed ? '<span style="color:#4ade80;">Đã chốt 72h</span>' : "Bản nháp"}</div>
          </div>
          <button type="button" class="pu-btn-ghost" onclick="window.puLoadHistorySession('${esc(r.session_id)}')">Mở lại</button>
        </div>`;
      }).join("");
    } catch (err) {
      listEl.innerHTML = `<p style="color:#FCA5A5;">${esc(err.message)}</p>`;
    }
  };

  window.puLoadHistorySession = async function (sid) {
    try {
      const res = await apiJson(`/api/powerup/sessions/${encodeURIComponent(sid)}`, { method: "GET", headers: {} });
      puState.plan = res.plan;
      puState.activeSlot = 0;
      puState.builderOpen = false;
      document.getElementById("puHistoryModal")?.classList.add("hidden");
      renderApp();
    } catch (err) {
      showToast(err.message, true);
    }
  };

  window.puOpenAdminModal = async function () {
    const modal = document.getElementById("puAdminModal");
    if (!modal) return;
    modal.classList.remove("hidden");
    await refreshAdminCoaches();
  };

  async function refreshAdminCoaches() {
    const listEl = document.getElementById("puAdminCoachList");
    if (!listEl) return;
    listEl.innerHTML = '<div class="pu-empty-state">Đang tải danh sách HLV...</div>';
    try {
      const res = await apiJson("/api/powerup/admin/coaches", { method: "GET", headers: {} });
      const coaches = res.coaches || [];
      listEl.innerHTML = coaches.map((c) => `
        <div class="pu-modal-row">
          <div>
            <div class="pu-modal-row-title">${esc(c.name)} <span class="pu-pill-badge ${c.role === "master" ? "accent" : "info"}">${esc(c.coach_id)}</span></div>
            <div class="pu-modal-row-meta">${esc(c.branch)} · Hôm nay: <strong>${c.calls_today}/${c.daily_quota}</strong> · ${c.active ? '<span style="color:#4ade80;">Đang mở</span>' : '<span style="color:#FCA5A5;">Đang khóa</span>'}</div>
          </div>
          <button type="button" class="pu-btn-ghost" onclick="window.puPrefillCoachForm('${esc(c.coach_id)}','${esc(c.name)}','${esc(c.branch)}',${c.daily_quota},${c.active})">${puIcon("edit")} Sửa / Đổi PIN</button>
        </div>
      `).join("");
    } catch (err) {
      listEl.innerHTML = `<p style="color:#FCA5A5;">${esc(err.message)}</p>`;
    }
  }

  window.puPrefillCoachForm = function (id, name, branch, quota, active) {
    document.getElementById("puAdmCoachId").value = id;
    document.getElementById("puAdmCoachName").value = name;
    document.getElementById("puAdmCoachBranch").value = branch;
    document.getElementById("puAdmCoachQuota").value = quota;
    document.getElementById("puAdmCoachPin").value = "";
    document.getElementById("puAdmCoachActive").checked = Boolean(active);
  };

  window.puSaveCoachAdmin = async function () {
    const coach_id = document.getElementById("puAdmCoachId").value.trim();
    const name = document.getElementById("puAdmCoachName").value.trim();
    const branch = document.getElementById("puAdmCoachBranch").value.trim();
    const pin = document.getElementById("puAdmCoachPin").value.trim();
    const daily_quota = parseInt(document.getElementById("puAdmCoachQuota").value || "25", 10);
    const active = document.getElementById("puAdmCoachActive").checked;
    try {
      await apiJson("/api/powerup/admin/coaches", {
        method: "POST",
        body: JSON.stringify({ coach_id, name, branch, pin: pin || null, daily_quota, active }),
      });
      showToast(`Đã lưu tài khoản HLV "${name}".`);
      await refreshAdminCoaches();
    } catch (err) {
      showToast(err.message, true);
    }
  };

  // --------------------------------------------------------------------------
  // LIVE STAGE WORKOUT PLAYER — CHRIS WILSON WEB AUDIO LOOKAHEAD CLOCK
  // --------------------------------------------------------------------------
  const LOOKAHEAD_SEC = 0.16;
  const SCHEDULER_TICK_MS = 25;
  const AUDIO_LEAD_SEC = 0.2;

  function ensureAudioCtx() {
    if (!puState.audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      puState.audioCtx = new AC();
    }
    if (puState.audioCtx.state === "suspended") {
      puState.audioCtx.resume();
    }
    return puState.audioCtx;
  }

  function scheduleBeatSound(timeSec, beatIn32) {
    if (puState.muteClick || !puState.audioCtx) return;
    const ctx = puState.audioCtx;
    const beatIn8 = beatIn32 % 8;

    if (beatIn8 === 0 || beatIn8 === 4) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      const freqStart = beatIn32 === 0 ? 155 : 125;
      osc.frequency.setValueAtTime(freqStart, timeSec);
      osc.frequency.exponentialRampToValueAtTime(46, timeSec + 0.11);
      gain.gain.setValueAtTime(beatIn32 === 0 ? 0.85 : 0.6, timeSec);
      gain.gain.exponentialRampToValueAtTime(0.001, timeSec + 0.13);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(timeSec);
      osc.stop(timeSec + 0.14);
    } else {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      const isPrep = beatIn32 >= 28;
      osc.frequency.setValueAtTime(isPrep ? 1320 : 880, timeSec);
      gain.gain.setValueAtTime(isPrep ? 0.34 : 0.18, timeSec);
      gain.gain.exponentialRampToValueAtTime(0.001, timeSec + 0.05);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(timeSec);
      osc.stop(timeSec + 0.06);
    }
  }

  function speakShortCue(text) {
    if (!puState.enableVoiceCue || typeof window.speechSynthesis === "undefined") return;
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = "vi-VN";
      utter.rate = 1.25;
      utter.volume = 0.9;
      window.speechSynthesis.speak(utter);
    } catch (_) {}
  }

  function lookaheadPump() {
    if (!puState.livePlaying || !puState.audioCtx) return;
    const ctx = puState.audioCtx;
    const beatDur = 60.0 / Math.max(60, Math.min(190, puState.liveBpm));

    while (puState.nextNoteTime < ctx.currentTime + LOOKAHEAD_SEC) {
      const currentBeat = puState.beatIndex;
      scheduleBeatSound(puState.nextNoteTime, currentBeat);

      const delayMs = Math.max(0, (puState.nextNoteTime - ctx.currentTime) * 1000);
      const ex = (puState.plan?.exercises || [])[puState.activeSlot];
      setTimeout(() => {
        if (puState.livePlaying) {
          updateLiveBeatUi(currentBeat);
        }
      }, delayMs);

      if (currentBeat === 29 && ex?.cue) {
        const cueLeadDelay = Math.max(0, (puState.nextNoteTime - AUDIO_LEAD_SEC - ctx.currentTime) * 1000);
        setTimeout(() => {
          if (puState.livePlaying) speakShortCue("Chuẩn bị! " + ex.cue);
        }, cueLeadDelay);
      }

      puState.nextNoteTime += beatDur;
      puState.liveElapsedSec += beatDur;
      puState.beatIndex = (puState.beatIndex + 1) % 32;
    }
  }

  function updateLiveBeatUi(beatIdx) {
    for (let i = 0; i < 32; i++) {
      const cell = document.getElementById(`puBeatCell_${i}`);
      if (!cell) continue;
      cell.classList.remove("lit", "lit-prep");
      if (i === beatIdx) {
        cell.classList.add(i >= 28 ? "lit-prep" : "lit");
      }
    }
    const countLabel = document.getElementById("puLiveBeatCounter");
    if (countLabel) {
      const b8 = (beatIdx % 8) + 1;
      const bar = Math.floor(beatIdx / 8) + 1;
      countLabel.textContent = `Cụm ${bar}/4 · Phách ${b8}/8`;
    }
    const ex = (puState.plan?.exercises || [])[puState.activeSlot];
    const imgEl = document.getElementById("puLiveStageImg");
    const phaseTag = document.getElementById("puLivePoseState");
    if (ex && imgEl && beatIdx % 2 === 0) {
      const isPeak = (Math.floor(beatIdx / 2) % 2) === 1;
      imgEl.src = isPeak ? ex.img_peak : ex.img_start;
      if (phaseTag) phaseTag.textContent = isPeak ? "ĐỈNH CO CƠ (PEAK)" : "CHUẨN BỊ";
    }
    if (ex?.timeline?.length) {
      const elapsed = Math.floor(puState.liveElapsedSec);
      const timerEl = document.getElementById("puLiveTimer");
      if (timerEl) {
        const m = String(Math.floor(elapsed / 60)).padStart(2, "0");
        const s = String(elapsed % 60).padStart(2, "0");
        timerEl.textContent = `${m}:${s}`;
      }
      const phaseBox = document.getElementById("puLiveCurrentPhase");
      if (phaseBox) {
        let matched = ex.timeline[0];
        for (const row of ex.timeline) {
          const parts = (row.time || "").split("-").map((p) => p.trim());
          if (parts.length === 2) {
            const [sM, sS] = parts[0].split(":").map(Number);
            const [eM, eS] = parts[1].split(":").map(Number);
            const startSec = sM * 60 + sS;
            const endSec = eM * 60 + eS;
            if (elapsed >= startSec && elapsed <= endSec) {
              matched = row;
              break;
            }
          }
        }
        phaseBox.innerHTML = `<strong>${esc(matched.phase)}</strong> · <span style="color:#38BDF8;">${esc(matched.tempo)}</span> — ${esc(matched.action)}`;
      }
    }
  }

  function playTimerBeep(kind) {
    if (puState.muteClick) return;
    try {
      const ctx = ensureAudioCtx();
      const now = ctx.currentTime + 0.01;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      if (kind === "go") {
        osc.type = "triangle";
        osc.frequency.setValueAtTime(1046, now);
        gain.gain.setValueAtTime(0.45, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.28);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.3);
      } else if (kind === "rest" || kind === "finish") {
        osc.type = "sine";
        osc.frequency.setValueAtTime(kind === "finish" ? 1318 : 660, now);
        gain.gain.setValueAtTime(0.4, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.27);
      } else {
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, now);
        gain.gain.setValueAtTime(0.24, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.08);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.09);
      }
    } catch (_) {}
  }

  function buildIntensiveQueue(plan) {
    const cfg = plan.intensive_config || {};
    const workSec = Number(cfg.work_sec || 45);
    const restSec = Number(cfg.rest_sec || 15);
    const rounds = Number(cfg.rounds || 3);
    const warmupSec = Number(cfg.warmup_sec || 120);
    const cooldownSec = Number(cfg.cooldown_sec || 120);
    const exs = plan.exercises || [];
    const queue = [];
    if (exs.length) {
      queue.push({
        type: "WARMUP",
        color: "blue",
        label: "KHỞI ĐỘNG LÀM NÓNG KHỚP",
        duration: warmupSec,
        round: 0,
        rounds,
        ex: exs[0],
        nextEx: exs[0],
      });
    }
    for (let r = 1; r <= rounds; r++) {
      for (let i = 0; i < exs.length; i++) {
        const cur = exs[i];
        const nextIdx = i + 1 < exs.length ? i + 1 : (r < rounds ? 0 : -1);
        const nxt = nextIdx >= 0 ? exs[nextIdx] : null;
        queue.push({
          type: "WORK",
          color: "red",
          label: r === rounds ? `FINAL ROUND ${r}/${rounds}` : `VÒNG ${r}/${rounds} · TẬP CHUYÊN SÂU`,
          duration: workSec,
          round: r,
          rounds,
          ex: cur,
          nextEx: nxt,
        });
        const isVeryLast = r === rounds && i === exs.length - 1;
        if (!isVeryLast) {
          queue.push({
            type: "REST",
            color: "yellow",
            label: "NGHỈ & CHUẨN BỊ BÀI TIẾP THEO",
            duration: restSec,
            round: r,
            rounds,
            ex: cur,
            nextEx: nxt,
          });
        }
      }
    }
    if (exs.length) {
      queue.push({
        type: "COOLDOWN",
        color: "blue",
        label: "GIÃN CƠ PHỤC HỒI CUỐI BUỔI",
        duration: cooldownSec,
        round: rounds,
        rounds,
        ex: exs[exs.length - 1],
        nextEx: null,
      });
    }
    return queue;
  }

  function startIntensiveTick() {
    if (puState.intTimer) clearInterval(puState.intTimer);
    puState.intTimer = setInterval(() => {
      if (!puState.livePlaying) return;
      puState.intRemSec -= 1;
      puState.intElapsedSec += 1;
      if (puState.intRemSec > 0 && puState.intRemSec <= 3) {
        playTimerBeep("tick");
      }
      if (puState.intRemSec <= 0) {
        if (puState.intIdx + 1 < puState.intQueue.length) {
          puState.intIdx += 1;
          const curItem = puState.intQueue[puState.intIdx];
          puState.intRemSec = curItem.duration;
          if (curItem.ex && puState.plan?.exercises) {
            const slotIdx = puState.plan.exercises.findIndex((e) => e.id === curItem.ex.id);
            if (slotIdx >= 0) puState.activeSlot = slotIdx;
          }
          if (curItem.type === "WORK") {
            playTimerBeep("go");
            speakShortCue(`Bắt đầu! ${curItem.ex?.cue || ""}`);
          } else if (curItem.type === "REST") {
            playTimerBeep("rest");
            speakShortCue(curItem.nextEx ? `Nghỉ ${curItem.duration} giây! Chuẩn bị ${splitExerciseName(curItem.nextEx.name_vi).main}` : "Nghỉ ngơi!");
          } else {
            playTimerBeep("finish");
            speakShortCue("Giãn cơ phục hồi cuối buổi!");
          }
          renderIntensiveLivePlayer();
        } else {
          puState.livePlaying = false;
          clearInterval(puState.intTimer);
          puState.intTimer = null;
          playTimerBeep("finish");
          speakShortCue("Chúc mừng bạn đã hoàn thành giáo án!");
          const btn = document.getElementById("puLivePlayBtn");
          if (btn) btn.innerHTML = `${puIcon("refresh")} Tập lại từ đầu`;
        }
      } else {
        updateIntensiveCountdownOnly();
      }
    }, 1000);
  }

  function updateIntensiveCountdownOnly() {
    const cur = puState.intQueue[puState.intIdx];
    if (!cur) return;
    const remEl = document.getElementById("puIntBigClock");
    if (remEl) {
      const m = String(Math.floor(Math.max(0, puState.intRemSec) / 60)).padStart(2, "0");
      const s = String(Math.max(0, puState.intRemSec) % 60).padStart(2, "0");
      remEl.textContent = `${m}:${s}`;
    }
    const calFill = document.getElementById("puCalFillBar");
    const calVal = document.getElementById("puCalValue");
    const calMeter = document.querySelector(".pu-cal-meter");
    const pct = puState.intTotalSec > 0 ? Math.min(100, Math.round((puState.intElapsedSec / puState.intTotalSec) * 100)) : 0;
    const kcal = Math.round((pct / 100) * puState.intTargetKcal);
    if (calMeter) calMeter.style.setProperty("--cal-pct", `${pct}%`);
    if (calFill) calFill.style.height = `${pct}%`;
    if (calVal) calVal.textContent = `${kcal}`;
  }

  function renderIntensiveLivePlayer() {
    const overlay = document.getElementById("puLiveModal");
    const item = puState.intQueue[puState.intIdx];
    if (!overlay || !item) return;
    overlay.classList.remove("hidden");
    const ex = item.ex;
    const isRest = item.type === "REST";
    const pct = puState.intTotalSec > 0 ? Math.min(100, Math.round((puState.intElapsedSec / puState.intTotalSec) * 100)) : 0;
    const kcal = Math.round((pct / 100) * puState.intTargetKcal);
    const m = String(Math.floor(Math.max(0, puState.intRemSec) / 60)).padStart(2, "0");
    const s = String(Math.max(0, puState.intRemSec) % 60).padStart(2, "0");
    const phaseMap = {
      blue: { cls: "pu-live-phase-blue", tag: item.type === "WARMUP" ? "WARM UP" : "COOL DOWN", hex: "#38BDF8" },
      red: { cls: "pu-live-phase-red", tag: item.round === item.rounds ? `FINAL ROUND ${item.round}/${item.rounds}` : `WORK · VÒNG ${item.round}/${item.rounds}`, hex: "#EF4444" },
      yellow: { cls: "pu-live-phase-yellow", tag: `REST · NGHỈ ${item.duration}S`, hex: "#F59E0B" },
    };
    const pStyle = phaseMap[item.color] || phaseMap.red;
    const displayEx = isRest && item.nextEx ? item.nextEx : ex;
    const dName = displayEx ? splitExerciseName(displayEx.name_vi).main : "Thư giãn cuối buổi";

    overlay.innerHTML = `
      <div class="pu-live-inner">
        <div class="pu-live-topbar">
          <div>
            <span class="pu-pill-badge pu-num" style="border-color:${pStyle.hex};color:${pStyle.hex};">${esc(pStyle.tag)} · PHA ${puState.intIdx + 1}/${puState.intQueue.length}</span>
            <h2 class="pu-live-title">${esc(dName)}</h2>
          </div>
          <div class="pu-live-controls">
            <button type="button" id="puLiveMuteBtn" class="pu-btn-ghost" onclick="window.puToggleMuteClick()">${puState.muteClick ? `${puIcon("volumeOff")} Tắt bíp` : `${puIcon("volumeOn")} Tiếng bíp`}</button>
            <button type="button" class="pu-btn-ghost danger" onclick="window.puCloseLivePlayer()">${puIcon("close")} Thoát</button>
          </div>
        </div>

        <div class="pu-int-grid ${pStyle.cls}">
          <div class="pu-live-img-box" data-source="${esc(displayEx?.media_source || "")}" style="border-color:${pStyle.hex};">
            <div style="display:flex;justify-content:space-between;width:100%;margin-bottom:8px;">
              <span class="pu-pill-badge" style="border-color:${pStyle.hex};color:${pStyle.hex};">${isRest ? "CHUẨN BỊ BÀI KẾ TIẾP" : esc(item.label)}</span>
              ${displayEx ? `<span class="pu-pill-badge success">${esc(displayEx.load_label)}</span>` : ""}
            </div>
            ${isRest && item.nextEx ? `
              <div class="pu-next-preview-box" data-source="${esc(item.nextEx.media_source || "")}">
                <div style="font-size:0.74rem;font-weight:700;color:#F59E0B;text-transform:uppercase;margin-bottom:4px;" class="pu-num">BÀI TIẾP (${puState.intRemSec}s)</div>
                <div style="font-weight:700;font-size:1rem;margin-bottom:8px;">${esc(splitExerciseName(item.nextEx.name_vi).main)}</div>
                ${item.nextEx.video_url
                  ? `<video src="${esc(mediaUrl(item.nextEx.video_url, item.nextEx))}" poster="${esc(mediaUrl(item.nextEx.img_peak, item.nextEx))}" autoplay muted loop playsinline webkit-playsinline></video>`
                  : `<img src="${esc(mediaUrl(item.nextEx.img_peak, item.nextEx))}" alt="${esc(item.nextEx.name_vi)}" />`
                }
                <div style="font-size:0.82rem;margin-top:8px;opacity:0.85;">Setup: ${esc(item.nextEx.setup)}</div>
              </div>
            ` : `
              ${ex?.video_url
                ? `<video id="puLiveStageVideo" src="${esc(mediaUrl(ex.video_url, ex))}" poster="${esc(mediaUrl(ex.img_peak, ex))}" autoplay muted loop playsinline webkit-playsinline preload="auto"></video>`
                : `<img id="puLiveStageImg" src="${esc(mediaUrl(ex?.img_peak || "", ex))}" alt="${esc(ex?.name_vi || "")}" />`
              }
            `}
          </div>

          <div class="pu-live-stack">
            <div class="pu-int-clock-card">
              <div style="font-size:0.76rem;font-weight:700;letter-spacing:0.06em;color:${pStyle.hex};">${esc(pStyle.tag)}</div>
              <div id="puIntBigClock" class="pu-int-big-clock" style="color:${pStyle.hex};">${m}:${s}</div>
              <div style="font-size:0.84rem;color:#D4D4D8;">${esc(item.label)}</div>
            </div>

            ${displayEx ? `
              <div class="pu-live-cue-card">
                <div class="pu-sheet-kicker">Điểm cảm nhận cơ</div>
                <div class="pu-sheet-text" style="font-weight:600;">${esc(displayEx.feel_target || displayEx.metaphor)}</div>
              </div>
              <div class="pu-easy-row">
                <div class="pu-sheet-kicker">Easy Option</div>
                <div class="pu-sheet-text">${esc(displayEx.easy_option || "")}</div>
              </div>
              <div class="pu-stop-alert">
                ${puIcon("alert")}
                <div>
                  <div class="pu-stop-title">STOP Bảo vệ khớp</div>
                  <div class="pu-stop-body">${esc(displayEx.stop)}</div>
                </div>
              </div>
            ` : ""}
          </div>

          <div class="pu-cal-meter" style="--cal-pct:${pct}%;" title="Ước tính năng lượng tiêu hao">
            <div class="pu-cal-label">KCAL</div>
            <div class="pu-cal-track">
              <div id="puCalFillBar" class="pu-cal-fill" style="height:${pct}%;"></div>
            </div>
            <div id="puCalValue" class="pu-cal-num">${kcal}</div>
          </div>
        </div>

        <div class="pu-live-footer-nav">
          <button type="button" class="pu-btn-ghost" onclick="window.puLiveStepExercise(-1)">${puIcon("skipPrev")} Pha trước</button>
          <button type="button" id="puLivePlayBtn" class="pu-btn-primary" style="min-width:200px;" onclick="window.puToggleLivePlay()">
            ${puState.livePlaying ? `${puIcon("pause")} Tạm dừng` : `${puIcon("play")} Bắt đầu đếm giờ`}
          </button>
          <button type="button" class="pu-btn-ghost" onclick="window.puLiveStepExercise(1)">Bỏ qua pha ${puIcon("skipNext")}</button>
        </div>
      </div>
    `;
  }

  window.puOpenLivePlayer = async function () {
    const ex = (puState.plan?.exercises || [])[puState.activeSlot];
    if (!ex) return;
    stopPreviewAnim();
    puState.liveOpen = true;
    puState.livePlaying = false;
    puState.beatIndex = 0;
    puState.liveElapsedSec = 0;
    puState.liveBpm = Number(ex.bpm || 125);

    if (puState.plan?.training_mode === "intensive") {
      puState.intQueue = buildIntensiveQueue(puState.plan);
      puState.intIdx = 0;
      puState.intElapsedSec = 0;
      puState.intTotalSec = puState.intQueue.reduce((acc, q) => acc + q.duration, 0);
      puState.intRemSec = puState.intQueue[0]?.duration || 45;
      puState.intTargetKcal = Number(puState.plan.intensive_config?.estimated_kcal || 180);
      renderIntensiveLivePlayer();
    } else {
      renderLivePlayerModal();
    }
    try {
      if (navigator.wakeLock?.request) {
        puState.wakeLock = await navigator.wakeLock.request("screen");
      }
    } catch (_) {}
  };

  window.puToggleLivePlay = function () {
    const btn = document.getElementById("puLivePlayBtn");
    const bgAudio = document.getElementById("puLiveBgAudio");
    const isIntensive = puState.plan?.training_mode === "intensive";

    if (puState.livePlaying) {
      puState.livePlaying = false;
      clearInterval(puState.schedulerTimer);
      clearInterval(puState.intTimer);
      puState.schedulerTimer = null;
      puState.intTimer = null;
      if (bgAudio && !bgAudio.paused) bgAudio.pause();
      if (btn) btn.innerHTML = `${puIcon("play")} Tiếp tục`;
    } else {
      const ctx = ensureAudioCtx();
      puState.livePlaying = true;
      if (isIntensive) {
        if (puState.intRemSec <= 0 && puState.intQueue.length) {
          puState.intIdx = 0;
          puState.intElapsedSec = 0;
          puState.intRemSec = puState.intQueue[0].duration;
          renderIntensiveLivePlayer();
        }
        playTimerBeep("go");
        startIntensiveTick();
        if (btn) btn.innerHTML = `${puIcon("pause")} Tạm dừng`;
      } else {
        puState.nextNoteTime = ctx.currentTime + 0.08;
        puState.schedulerTimer = setInterval(lookaheadPump, SCHEDULER_TICK_MS);
        if (bgAudio && bgAudio.src) {
          bgAudio.play().catch(() => {});
        }
        if (btn) btn.innerHTML = `${puIcon("pause")} Tạm dừng`;
      }
    }
  };

  window.puAdjustLiveBpm = function (delta) {
    puState.liveBpm = Math.max(70, Math.min(180, Math.round((puState.liveBpm + delta) * 10) / 10));
    const el = document.getElementById("puLiveBpmDisplay");
    if (el) el.textContent = `${puState.liveBpm} BPM`;
  };

  window.puToggleMuteClick = function () {
    puState.muteClick = !puState.muteClick;
    const btn = document.getElementById("puLiveMuteBtn");
    const isIntensive = puState.plan?.training_mode === "intensive";
    if (btn) {
      btn.innerHTML = isIntensive
        ? (puState.muteClick ? `${puIcon("volumeOff")} Tắt bíp` : `${puIcon("volumeOn")} Tiếng bíp`)
        : (puState.muteClick ? `${puIcon("volumeOff")} Tắt nhịp` : `${puIcon("volumeOn")} Tiếng nhịp`);
    }
  };

  window.puLoadLiveBgMp3 = function (inputEl) {
    const file = inputEl?.files?.[0];
    if (!file) return;
    if (puState.bgAudioUrl) URL.revokeObjectURL(puState.bgAudioUrl);
    puState.bgAudioUrl = URL.createObjectURL(file);
    const bgAudio = document.getElementById("puLiveBgAudio");
    if (bgAudio) {
      bgAudio.src = puState.bgAudioUrl;
      bgAudio.classList.remove("hidden");
    }
    showToast(`Đã nạp nhạc nền "${file.name}".`);
  };

  window.puLiveStepExercise = function (dir) {
    if (puState.plan?.training_mode === "intensive") {
      if (!puState.intQueue.length) return;
      const newIdx = Math.max(0, Math.min(puState.intQueue.length - 1, puState.intIdx + dir));
      puState.intIdx = newIdx;
      puState.intRemSec = puState.intQueue[newIdx].duration;
      puState.intElapsedSec = puState.intQueue.slice(0, newIdx).reduce((a, q) => a + q.duration, 0);
      renderIntensiveLivePlayer();
      return;
    }
    const total = (puState.plan?.exercises || []).length;
    if (!total) return;
    const wasPlaying = puState.livePlaying;
    if (puState.livePlaying) window.puToggleLivePlay();
    puState.activeSlot = (puState.activeSlot + dir + total) % total;
    puState.beatIndex = 0;
    puState.liveElapsedSec = 0;
    const ex = puState.plan.exercises[puState.activeSlot];
    puState.liveBpm = Number(ex.bpm || 125);
    renderLivePlayerModal();
    renderPlanViewer();
    if (wasPlaying) window.puToggleLivePlay();
  };

  function stopLivePlayer() {
    puState.liveOpen = false;
    puState.livePlaying = false;
    clearInterval(puState.schedulerTimer);
    clearInterval(puState.intTimer);
    puState.schedulerTimer = null;
    puState.intTimer = null;
    if (puState.wakeLock) {
      puState.wakeLock.release().catch(() => {});
      puState.wakeLock = null;
    }
    const overlay = document.getElementById("puLiveModal");
    if (overlay) overlay.classList.add("hidden");
  }
  window.puCloseLivePlayer = stopLivePlayer;

  function renderLivePlayerModal() {
    const overlay = document.getElementById("puLiveModal");
    const ex = (puState.plan?.exercises || [])[puState.activeSlot];
    if (!overlay || !ex) return;
    overlay.classList.remove("hidden");

    const cellsHtml = Array.from({ length: 32 }, (_, i) => {
      const b8 = (i % 8) + 1;
      const isDown = b8 === 1 || b8 === 5;
      return `<div id="puBeatCell_${i}" class="pu-beat-cell ${isDown ? "downbeat" : ""}">${b8}</div>`;
    }).join("");

    const total = puState.plan.exercises.length;
    const nameParts = splitExerciseName(ex.name_vi);
    overlay.innerHTML = `
      <div class="pu-live-inner">
        <div class="pu-live-topbar">
          <div>
            <span class="pu-pill-badge accent pu-num">LIVE · BÀI ${puState.activeSlot + 1}/${total}</span>
            <h2 class="pu-live-title">${esc(nameParts.main)}</h2>
          </div>
          <div class="pu-live-controls">
            <span id="puLiveTimer" class="pu-live-timer-pill">00:00</span>
            <button type="button" class="pu-btn-ghost" onclick="window.puAdjustLiveBpm(-1)">-1 BPM</button>
            <strong id="puLiveBpmDisplay" class="pu-live-bpm-readout">${puState.liveBpm} BPM</strong>
            <button type="button" class="pu-btn-ghost" onclick="window.puAdjustLiveBpm(1)">+1 BPM</button>
            <button type="button" id="puLiveMuteBtn" class="pu-btn-ghost" onclick="window.puToggleMuteClick()">${puState.muteClick ? `${puIcon("volumeOff")} Tắt nhịp` : `${puIcon("volumeOn")} Tiếng nhịp`}</button>
            <button type="button" class="pu-btn-ghost danger" onclick="window.puCloseLivePlayer()">${puIcon("close")} Thoát</button>
          </div>
        </div>

        <div class="pu-card" style="padding:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;font-size:0.80rem;">
            <span style="font-weight:700;color:#FF8A4C;">Lưới 32 phách (4 cụm × 8 nhịp)</span>
            <span id="puLiveBeatCounter" class="pu-num" style="font-weight:700;color:#38BDF8;">Cụm 1/4 · Phách 1/8</span>
          </div>
          <div class="pu-beat-grid-32">${cellsHtml}</div>
          <div id="puLiveCurrentPhase" style="margin-top:10px;font-size:0.86rem;color:#E4E4E7;">
            <strong>${esc(ex.timeline?.[0]?.phase || "Intro")}</strong> · ${esc(ex.setup)}
          </div>
        </div>

        <div class="pu-live-stage-grid">
          <div class="pu-live-img-box" data-source="${esc(ex.media_source || "")}">
            <div style="display:flex;justify-content:space-between;width:100%;margin-bottom:8px;">
              <span id="puLivePoseState" class="pu-pill-badge">${ex.media_source === "hana_real_video_mp4" ? "Hana Giang Anh" : (ex.video_url ? "Mô phỏng 3D" : "Đỉnh co cơ")}</span>
              <span class="pu-pill-badge success">${esc(ex.load_label)}</span>
            </div>
            ${ex.video_url
              ? `<video id="puLiveStageVideo" src="${esc(mediaUrl(ex.video_url, ex))}" poster="${esc(mediaUrl(ex.img_peak, ex))}" autoplay muted loop playsinline webkit-playsinline preload="auto"></video>`
              : `<img id="puLiveStageImg" src="${esc(mediaUrl(ex.img_peak, ex))}" alt="${esc(ex.name_vi)}" />`
            }
          </div>

          <div class="pu-live-stack">
            <div class="pu-live-cue-card">
              <div class="pu-sheet-kicker">Khẩu lệnh phách 1</div>
              <div class="pu-live-cue-giant">"${esc(ex.cue)}"</div>
              <div class="pu-cue-metaphor">${esc(ex.metaphor)}</div>
            </div>

            <div class="pu-stop-alert">
              ${puIcon("alert")}
              <div>
                <div class="pu-stop-title">STOP Bảo vệ khớp</div>
                <div class="pu-stop-body">${esc(ex.stop)}</div>
              </div>
            </div>

            <div class="pu-live-cue-card" style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;">
              <div style="font-size:0.82rem;color:#A1A1AA;">
                ${puIcon("music")} <strong style="color:#F4F4F5;">${esc(ex.song_title)}</strong>
              </div>
              <label class="pu-btn-ghost" style="cursor:pointer;">
                Nạp MP3 nhạc nền
                <input type="file" accept="audio/*,.mp3,.m4a,.wav" style="display:none" onchange="window.puLoadLiveBgMp3(this)">
              </label>
              <audio id="puLiveBgAudio" controls class="${puState.bgAudioUrl ? "" : "hidden"}" style="width:100%;height:36px;margin-top:4px;"></audio>
            </div>
          </div>
        </div>

        <div class="pu-live-footer-nav">
          <button type="button" class="pu-btn-ghost" onclick="window.puLiveStepExercise(-1)">${puIcon("skipPrev")} Bài trước</button>
          <button type="button" id="puLivePlayBtn" class="pu-btn-primary" style="min-width:200px;" onclick="window.puToggleLivePlay()">${puIcon("play")} Bắt đầu đếm nhịp</button>
          <button type="button" class="pu-btn-ghost" onclick="window.puLiveStepExercise(1)">Bài tiếp theo ${puIcon("skipNext")}</button>
        </div>
      </div>
    `;
    const bgAudio = document.getElementById("puLiveBgAudio");
    if (bgAudio && puState.bgAudioUrl) bgAudio.src = puState.bgAudioUrl;
  }

  // --------------------------------------------------------------------------
  // RENDER CHÍNH (AUTH GATE / COACH WORKSPACE / READ-ONLY SHARE VIEW)
  // --------------------------------------------------------------------------
  function renderApp() {
    const root = document.getElementById("puRootContainer");
    if (!root) return;

    const hasPlan = Boolean(puState.plan && puState.plan.exercises?.length);
    document.body.classList.toggle("pu-has-plan", hasPlan);

    if (puState.shareMode && puState.plan) {
      root.innerHTML = `
        <div class="pu-shell">
          <div class="pu-card pu-share-bar">
            <div class="pu-share-meta">
              <span class="pu-pill-badge info">Giáo án Hội viên</span>
              <span style="margin-left:8px;">Biên soạn: <strong>${esc(puState.plan.coach_name)}</strong> (${esc(puState.plan.coach_branch)})</span>
            </div>
            <button type="button" class="pu-btn-ghost" onclick="window.puExitShareMode()">${puIcon("lock")} Đăng nhập HLV</button>
          </div>
          <div id="puPlanViewerMount"></div>
        </div>`;
      renderPlanViewer();
      return;
    }

    if (!puState.authenticated) {
      root.innerHTML = `
        <div class="pu-shell">
          <div class="pu-card pu-auth-box">
            <h2 class="pu-auth-title">Trợ Lý Biên Đạo Power Up</h2>
            <p class="pu-auth-desc">
              Nhập mã PIN Huấn luyện viên để tạo giáo án kháng lực theo nhạc hoặc đồng hồ chuyên sâu.
            </p>
            <input id="puPinInput" type="password" inputmode="numeric" maxlength="12" autocomplete="off"
              class="pu-pin-input" placeholder="••••"
              onkeydown="if(event.key==='Enter')window.puLoginWithPin()" />
            <div id="puPinError" class="pu-auth-err hidden"></div>
            <button type="button" id="puLoginBtn" class="pu-btn-primary" style="width:100%;" onclick="window.puLoginWithPin()">
              ${puIcon("lock")} Mở Khóa Trợ Lý HLV
            </button>
            <p class="pu-auth-foot">Lưu phiên đăng nhập 30 ngày trên thiết bị này.</p>
          </div>
        </div>`;
      return;
    }

    const c = puState.coach;
    const q = puState.quota || { remaining_today: 25, daily_quota: 25 };
    const initials = (c.name || "DK").trim().split(/\s+/).slice(-2).map((w) => w[0]?.toUpperCase() || "").join("");
    const isIntensive = puState.trainingMode === "intensive";
    const showBuilder = !hasPlan || puState.builderOpen;

    const modeOpts = puState.modeOptions.length ? puState.modeOptions : [
      { id: "music", label: "Kháng Lực Với Nhạc", badge: "32 Phách · 107 Playlists", desc: "Biên đạo theo nhạc 4×8 nhịp, Drop Pulse 3x & đồng bộ Spotify." },
      { id: "intensive", label: "Kháng Lực Chuyên Sâu", badge: "Đồng Hồ · Cảm Nhận Cơ", desc: "Tập theo hiệp 45s/15s × 3 vòng, khóa điểm cảm nhận cơ & Easy Option." },
    ];
    const modeSwitcherHtml = modeOpts.map((m) => `
      <button type="button" class="pu-mode-card ${puState.trainingMode === m.id ? "active" : ""}" onclick="window.puSelectMode('${esc(m.id)}')">
        <div class="pu-mode-top">
          <span class="pu-mode-title">${puIcon(m.id === "intensive" ? "clock" : "music")} ${esc(m.label)}</span>
          <span class="pu-pill-badge ${puState.trainingMode === m.id ? "accent" : ""}">${esc(m.badge)}</span>
        </div>
        <div class="pu-mode-desc">${esc(m.desc)}</div>
      </button>
    `).join("");

    const focusLabels = {
      upper: "Thân trên",
      lower: "Chân & Mông",
      core: "Core & Eo",
      fullbody: "Toàn thân",
      posture: "Mở vai chống gù",
      glutes_no_quad: "Mông cao gọn đùi",
      recovery: "Phục hồi & Giãn cơ",
    };

    const summaryBarHtml = hasPlan && !showBuilder ? `
      <div class="pu-builder-summary">
        <div class="pu-builder-summary-info">
          <span class="pu-pill-badge ${puState.plan.training_mode === "intensive" ? "info" : "accent"}">${esc(puState.plan.mode_label || (puState.plan.training_mode === "intensive" ? "Kháng Lực Chuyên Sâu" : "Kháng Lực Với Nhạc"))}</span>
          <span>${esc(focusLabels[puState.focus] || puState.focus)}</span>
          <span>·</span>
          <span>${puState.plan.exercises.length} bài</span>
        </div>
        <button type="button" class="pu-btn-ghost accent" onclick="window.puToggleBuilder(true)">
          ${puIcon("sliders")} Tạo mới / Chỉnh cấu hình
        </button>
      </div>
    ` : "";

    const builderBodyHtml = showBuilder ? `
      <div class="pu-builder-body">
        <div class="pu-section-label">
          <span>Trường phái tập luyện</span>
          <span class="pu-section-hint">Dùng chung kho động tác Hana Giang Anh</span>
        </div>
        <div class="pu-mode-switcher">${modeSwitcherHtml}</div>

        <div class="pu-builder-grid" style="margin-top:14px;">
          <div>
            <div class="pu-section-label"><span>Mục tiêu buổi tập</span></div>
            <div id="puFocusChips" class="pu-chip-row"></div>

            <div class="pu-section-label">
              <span>Dụng cụ hiện có</span>
              <span class="pu-section-hint">Tự chia tạ 1kg / 2kg / 3kg</span>
            </div>
            <div id="puEquipmentChips" class="pu-chip-row"></div>
          </div>

          <div>
            <div class="pu-section-label"><span>Số bài &amp; Bảo vệ khớp</span></div>
            <div id="puCountChips" class="pu-chip-row" style="margin-bottom:8px;"></div>
            <div id="puJointChips" class="pu-chip-row"></div>

            ${isIntensive ? `
              <div class="pu-section-label"><span>Hiệp tập Chuyên Sâu</span></div>
              <div id="puTimerPresetChips" class="pu-chip-row"></div>
              <div class="pu-info-note">
                Live Stage chạy đồng hồ 3 màu: Khởi động/Giãn cơ · Tập (${puState.workSec}s) · Nghỉ (${puState.restSec}s) kèm ô bài kế tiếp &amp; Kcal.
              </div>
            ` : `
              <div class="pu-section-label"><span>Nguồn nhạc &amp; BPM</span></div>
              <div class="pu-chip-row">
                <button type="button" id="puBtnMusicAuto" class="pu-chip ${!puState.useCustomMusic ? "active" : ""}" onclick="window.puToggleCustomMusic(false)">${puIcon("music")} Chọn từ 107 Playlists</button>
                <button type="button" id="puBtnMusicCustom" class="pu-chip ${puState.useCustomMusic ? "active-cyan" : ""}" onclick="window.puToggleCustomMusic(true)">Nhập nhạc / BPM riêng</button>
              </div>
              <div id="puCustomMusicPanel" class="pu-music-panel ${puState.useCustomMusic ? "" : "hidden"}">
                <div class="pu-music-row">
                  <input type="file" id="puMusicFile" accept="audio/*,video/*,.mp3,.m4a,.wav,.mp4" style="flex:1;min-width:160px;font-size:0.78rem;color:#D4D4D8;" />
                  <input type="url" id="puMusicUrl" placeholder="Hoặc link YouTube / SoundCloud" class="pu-input" style="flex:1;min-width:160px;" />
                  <button type="button" class="pu-btn-ghost" onclick="window.puAnalyzeCustomMusic()">Đo BPM</button>
                </div>
                <div style="margin-top:8px;display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:0.78rem;color:#A1A1AA;">
                  <span>Hoặc gõ nhanh BPM:</span>
                  <input type="number" id="puManualBpmInput" min="60" max="190" step="0.5" placeholder="126" class="pu-input pu-input-xs pu-num" />
                  <span id="puMusicStatus"></span>
                </div>
              </div>
            `}
          </div>
        </div>

        <div class="pu-section-label"><span>Ghi chú riêng cho DuyK AI (không bắt buộc)</span></div>
        <textarea id="puPromptInput" class="pu-prompt-area" placeholder="${isIntensive
          ? "Ví dụ: Lên 4 bài mông cao không to đùi với bục StepHi và Mini Band..."
          : "Ví dụ: Lên 4 bài thân trên đổi mới hoàn toàn, chia tạ 1kg 2kg 3kg theo khớp..."}">${esc(puState.promptText)}</textarea>
        <div class="pu-quick-prompts">
          ${isIntensive ? `
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Mông cao tròn nhưng không to đùi trước với bục StepHi và Mini Band, ưu tiên cảm nhận mông sâu')">Gợi ý: Mông cao gọn đùi</button>
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Bài tập trị cổ rùa, vai rụt, gù lưng và võng lưng cho học viên văn phòng mới tập')">Gợi ý: Trị cổ rùa – gù lưng</button>
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Kéo lưng giữa tạo rãnh lưng với dây kháng lực tập tại nhà cực vào cơ xô')">Gợi ý: Kéo lưng dây kháng lực</button>
          ` : `
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Lên 4 bài thân trên chia tạ 3kg đa khớp và 1kg cô lập vai sau chống gù')">Gợi ý: Chia tạ 3kg &amp; 1kg</button>
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Kết hợp gậy thể lực và tạ đơn để mở lưng trên chống gù cổ rùa cho học viên mới')">Gợi ý: Gậy + Tạ chống gù</button>
            <button type="button" class="pu-quick-tag" onclick="window.puFillQuickPrompt('Tập chân mông với bục StepHi, Mini Band và tạ 3kg bùng nổ nhịp Pulse 3 ở điệp khúc')">Gợi ý: StepHi + Mini Band</button>
          `}
        </div>

        <div class="pu-builder-footer">
          <label class="pu-check-label">
            <input type="checkbox" id="puDeepModeChk" ${puState.deepMode ? "checked" : ""} />
            <span>Chế độ phân tích chuyên sâu (chi tiết kỹ thuật hơn)</span>
          </label>
          <div class="pu-builder-btns">
            ${hasPlan ? `<button type="button" class="pu-btn-ghost" onclick="window.puToggleBuilder(false)">Thu gọn</button>` : ""}
            ${hasPlan ? `<button type="button" class="pu-btn-ghost" onclick="window.puGeneratePlan(true)">${puIcon("refresh")} Đổi bộ khác</button>` : ""}
            <button type="button" id="puGenerateBtn" class="pu-btn-primary" onclick="window.puGeneratePlan(false)">
              ${puIcon(isIntensive ? "clock" : "bolt")}
              ${isIntensive ? "Tạo Giáo Án Chuyên Sâu" : "Tạo Giáo Án Theo Nhạc"}
            </button>
          </div>
        </div>

        <div id="puGenProgressBox" class="pu-progress-box ${puState.isGenerating ? "" : "hidden"}">
          <div class="pu-progress-head">
            <span id="puGenProgressText">Đang khởi tạo...</span>
            <span>DuyK AI</span>
          </div>
          <div class="pu-progress-track">
            <div id="puGenProgressBar" class="pu-progress-fill" style="width:15%;"></div>
          </div>
        </div>
      </div>
    ` : "";

    root.innerHTML = `
      <div class="pu-shell">
        <div class="pu-card pu-topbar-card">
          <div class="pu-topbar">
            <div class="pu-coach-identity">
              <div class="pu-avatar">${esc(initials || "DK")}</div>
              <div>
                <div class="pu-coach-name">
                  <span>${esc(c.name)}</span>
                  <span class="pu-pill-badge ${c.role === "master" ? "accent" : "info"}">${c.role === "master" ? "Master Admin" : esc(c.branch)}</span>
                </div>
                <div class="pu-coach-stats">
                  Còn <strong style="color:#4ADE80;">${q.remaining_today}/${q.daily_quota} lượt</strong> hôm nay · Khóa 72h: <strong>${puState.lockedExercises.length} bài</strong>
                  ${puState.lockedExercises.length ? `<button type="button" class="pu-btn-link" onclick="window.puClearAntiRepeat()" style="margin-left:4px;">Mở khóa</button>` : ""}
                </div>
              </div>
            </div>

            <div class="pu-topbar-actions">
              <button type="button" class="pu-btn-ghost" onclick="window.puOpenHistoryModal()">${puIcon("history")} Lịch sử (${puState.history.length})</button>
              ${c.role === "master" ? `<button type="button" class="pu-btn-ghost accent" onclick="window.puOpenAdminModal()">${puIcon("users")} HLV</button>` : ""}
              <button type="button" class="pu-btn-ghost" onclick="window.puLogout()">${puIcon("logout")} Thoát</button>
            </div>
          </div>

          ${summaryBarHtml}
          ${builderBodyHtml}
        </div>

        <div id="puPlanViewerMount"></div>
      </div>`;

    if (showBuilder) renderBuilderChips();
    renderPlanViewer();
  }

  function renderBuilderChips() {
    const fBox = document.getElementById("puFocusChips");
    if (fBox) {
      const fOpts = puState.focusOptions.length ? puState.focusOptions : [
        { id: "upper", label: "Thân trên" },
        { id: "lower", label: "Chân & Mông" },
        { id: "core", label: "Core & Eo" },
        { id: "fullbody", label: "Toàn thân" },
        { id: "posture", label: "Mở vai chống gù" },
      ];
      fBox.innerHTML = fOpts.map((f) =>
        `<button type="button" class="pu-chip ${puState.focus === f.id ? "active" : ""}" onclick="window.puSelectFocus('${esc(f.id)}')">${esc(f.label.split("(")[0].trim())}</button>`
      ).join("");
    }

    const eqBox = document.getElementById("puEquipmentChips");
    if (eqBox) {
      const eqOpts = puState.equipmentOptions.length ? puState.equipmentOptions : [
        { id: "dumbbell_1kg", label: "Tạ đơn 1kg" },
        { id: "dumbbell_2kg", label: "Tạ đơn 2kg" },
        { id: "dumbbell_3kg", label: "Tạ đơn 3kg" },
        { id: "step_bench", label: "Bục StepHi" },
        { id: "stick", label: "Gậy thể lực" },
        { id: "mini_band", label: "Mini Band" },
        { id: "pull_band", label: "Dây kéo tay" },
        { id: "bodyweight", label: "Thảm / Tay không" },
      ];
      eqBox.innerHTML = eqOpts.map((eq) =>
        `<button type="button" class="pu-chip ${puState.equipment.includes(eq.id) ? "active" : ""}" onclick="window.puToggleEquipment('${esc(eq.id)}')">${esc(eq.label)}</button>`
      ).join("");
    }

    const tpBox = document.getElementById("puTimerPresetChips");
    if (tpBox) {
      const presets = [
        { w: 45, r: 15, rnd: 3, lbl: "45s / 15s × 3 vòng" },
        { w: 40, r: 20, rnd: 3, lbl: "40s / 20s × 3 vòng" },
        { w: 30, r: 15, rnd: 3, lbl: "30s / 15s × 3 vòng" },
        { w: 45, r: 15, rnd: 4, lbl: "45s / 15s × 4 vòng" },
      ];
      tpBox.innerHTML = presets.map((p) => {
        const isAct = puState.workSec === p.w && puState.restSec === p.r && puState.rounds === p.rnd;
        return `<button type="button" class="pu-chip pu-num ${isAct ? "active-cyan" : ""}" onclick="window.puSelectTimerPreset(${p.w}, ${p.r}, ${p.rnd})">${p.lbl}</button>`;
      }).join("");
    }

    const cntBox = document.getElementById("puCountChips");
    if (cntBox) {
      cntBox.innerHTML = [
        { n: 1, lbl: "1 bài (~3p)" },
        { n: 4, lbl: "4 bài (~14p)" },
        { n: 6, lbl: "6 bài (~22p)" },
      ].map((it) =>
        `<button type="button" class="pu-chip pu-num ${puState.numExercises === it.n ? "active" : ""}" onclick="window.puSetNumExercises(${it.n})">${it.lbl}</button>`
      ).join("");
    }

    const jBox = document.getElementById("puJointChips");
    if (jBox) {
      jBox.innerHTML = [
        { id: "neck", lbl: "Né mỏi cổ" },
        { id: "lower_back", lbl: "Né thắt lưng" },
        { id: "shoulder", lbl: "Né khớp vai" },
        { id: "knee", lbl: "Né khớp gối" },
      ].map((j) =>
        `<button type="button" class="pu-chip ${puState.avoidJoints.includes(j.id) ? "active-red" : ""}" onclick="window.puToggleAvoidJoint('${j.id}')">${puIcon("shield")} ${j.lbl}</button>`
      ).join("");
    }
  }

  function renderPlanViewer() {
    const mount = document.getElementById("puPlanViewerMount");
    if (!mount) return;
    const plan = puState.plan;
    if (!plan || !plan.exercises?.length) {
      mount.innerHTML = `<div class="pu-card pu-empty-state">
        Chọn mục tiêu và dụng cụ ở trên rồi bấm <strong>Tạo Giáo Án</strong> để AI biên đạo chuẩn form &amp; khớp nhạc 107 Playlists.
      </div>`;
      return;
    }

    if (puState.activeSlot >= plan.exercises.length) puState.activeSlot = 0;
    const total = plan.exercises.length;
    const ex = plan.exercises[puState.activeSlot];
    const nameParts = splitExerciseName(ex.name_vi);
    const isIntensive = plan.training_mode === "intensive";
    const intCfg = plan.intensive_config || { work_sec: 45, rest_sec: 15, rounds: 3, estimated_kcal: 180 };
    const modeLabel = plan.mode_label || (isIntensive ? "Kháng Lực Chuyên Sâu" : "Kháng Lực Với Nhạc");
    const hasHanaYt = Boolean(ex.hana_youtube && ex.hana_youtube.embed_url);

    // Sticky 1-Row Horizontal Exercise Rail
    const railHtml = plan.exercises.map((item, idx) => {
      const shortName = splitExerciseName(item.name_vi).main;
      const loadShort = item.weight_kg > 0 ? `${item.weight_kg}kg` : item.load_label.split(" ")[0];
      return `
        <button type="button" class="pu-slot-chip ${idx === puState.activeSlot ? "active" : ""}" onclick="window.puSwitchExercise(${idx})">
          <span class="pu-slot-idx">${idx + 1}</span>
          <span class="pu-slot-name">${esc(shortName)}</span>
          <span class="pu-slot-load">${esc(loadShort)}</span>
        </button>`;
    }).join("");

    // Media Stage (Video-First!)
    let stageMediaHtml = "";
    if (puState.showHanaEmbed && hasHanaYt) {
      stageMediaHtml = `
        <div class="pu-stage-frame" data-source="hana_youtube_embed">
          <iframe src="${esc(ex.hana_youtube.embed_url)}" title="Hana Giang Anh — ${esc(nameParts.main)}" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>
        </div>
        <div class="pu-video-bar">
          <div class="pu-speed-group">
            <button type="button" class="pu-speed-pill active" onclick="window.puToggleHanaEmbed()">${puIcon("refresh")} Quay lại clip lặp</button>
            <a href="${esc(ex.hana_youtube.watch_url)}" target="_blank" rel="noopener noreferrer" class="pu-speed-pill">${puIcon("ext")} Mở YouTube</a>
          </div>
          <div class="pu-source-meta">
            <span class="pu-source-tag hana">YouTube Hana Giang Anh</span>
          </div>
        </div>`;
    } else if (ex.video_url) {
      const isHana = ex.media_source === "hana_real_video_mp4";
      const isStudioReal = ex.media_source === "studio_real_video_mp4";
      const isRealVideo = isHana || isStudioReal;
      const sourceLabel = isHana ? "Hana Giang Anh" : (isStudioReal ? "Video mẫu thực tế" : "Mô phỏng 3D");
      stageMediaHtml = `
        <div class="pu-stage-frame" data-source="${esc(ex.media_source || "")}">
          <video id="puStageVideo" src="${esc(mediaUrl(ex.video_url, ex))}" poster="${esc(mediaUrl(ex.img_peak, ex))}" autoplay muted loop playsinline webkit-playsinline preload="auto"></video>
        </div>
        <div class="pu-video-bar">
          <div class="pu-speed-group">
            <button type="button" class="pu-speed-pill" data-rate="0.75" onclick="window.puSetVideoSpeed(0.75)">0.75x</button>
            <button type="button" class="pu-speed-pill active" data-rate="1" onclick="window.puSetVideoSpeed(1)">1.0x</button>
            <button type="button" class="pu-speed-pill" data-rate="1.25" onclick="window.puSetVideoSpeed(1.25)">1.25x</button>
            <button type="button" id="puVideoPlayBtn" class="pu-speed-pill" onclick="window.puToggleStageVideo()" title="Tạm dừng / Phát tiếp">${puIcon("pause")}</button>
          </div>
          <div class="pu-source-meta">
            ${hasHanaYt ? `<button type="button" class="pu-speed-pill" onclick="window.puToggleHanaEmbed()">${puIcon("youtube")} YouTube gốc</button>` : ""}
            <span class="pu-source-tag ${isRealVideo ? "hana" : ""}">${sourceLabel}</span>
          </div>
        </div>`;
    } else {
      stageMediaHtml = `
        <div class="pu-stage-frame" data-source="${esc(ex.media_source || "still")}">
          <img id="puStageMainImg" src="${esc(mediaUrl(ex.img_peak, ex))}" alt="${esc(nameParts.main)}" />
        </div>
        <div class="pu-video-bar">
          <div class="pu-speed-group">
            <button type="button" id="puAnimToggleBtn" class="pu-speed-pill" onclick="window.puTogglePreviewAnim()">${puIcon("play")} Chạy nhịp mẫu theo BPM</button>
          </div>
          <div class="pu-source-meta">
            <span id="puStageMainBadge" class="pu-source-tag">Ảnh chuẩn form</span>
          </div>
        </div>`;
    }

    // Weight quick pills
    const weightBtnsHtml = !puState.shareMode && ex.equipment_tags?.some((t) => t.startsWith("dumbbell_"))
      ? `<div class="pu-weight-row">
           <span class="pu-weight-lbl">Mức tạ:</span>
           ${[0, 1, 2, 3].map((kg) => `
             <button type="button" class="pu-w-pill ${ex.weight_kg === kg ? "active" : ""}" onclick="window.puChangeSlotWeight(${kg})">
               ${kg === 0 ? "Tay không" : `${kg}kg`}
             </button>
           `).join("")}
         </div>`
      : "";

    // Stills grid (Start + Peak side by side)
    const stillsGridHtml = `
      <div class="pu-stills-grid">
        <div>
          <div class="pu-still-item-label">1. Tư thế chuẩn bị (Start)</div>
          <div class="pu-still-thumb" data-source="${esc(ex.media_source || "")}">
            <img src="${esc(mediaUrl(ex.img_start, ex))}" alt="Tư thế chuẩn bị" loading="lazy" />
          </div>
        </div>
        <div>
          <div class="pu-still-item-label">2. Điểm siết cơ (Peak)</div>
          <div class="pu-still-thumb" data-source="${esc(ex.media_source || "")}">
            <img src="${esc(mediaUrl(ex.img_peak, ex))}" alt="Điểm siết cơ Peak" loading="lazy" />
          </div>
        </div>
      </div>`;

    const stillsSectionHtml = ex.video_url
      ? `<details class="pu-stills-details">
           <summary>
             <span>Xem ảnh tư thế Start / Peak</span>
             ${puIcon("chevDown", "pu-chev")}
           </summary>
           ${stillsGridHtml}
         </details>`
      : `<div class="pu-stills-details">${stillsGridHtml}</div>`;

    // Combo 4-step
    const comboHtml = (ex.combo_flow || []).map((step) => `
      <div class="pu-combo-step">
        <div class="pu-combo-head">
          <span>${esc(step.step)}</span>
          <span class="pu-combo-tempo">${esc(step.tempo)}</span>
        </div>
        <div class="pu-combo-name">${esc(step.name)}</div>
        <div class="pu-combo-desc">${esc(step.desc)}</div>
      </div>
    `).join("");

    // Timeline (Table on desktop, Vertical cards on mobile)
    const timelineRowsHtml = (ex.timeline || []).map((row) => `
      <tr>
        <td class="pu-tl-time">${esc(row.time)}</td>
        <td class="pu-tl-phase">${esc(row.phase)}</td>
        <td class="pu-tl-tempo">${esc(row.tempo)}</td>
        <td>${esc(row.action)}</td>
        <td class="pu-tl-cue">"${esc(row.cue)}"</td>
      </tr>
    `).join("");

    const timelineCardsHtml = (ex.timeline || []).map((row) => `
      <div class="pu-tl-card">
        <div class="pu-tl-card-head">
          <div class="pu-tl-card-title">
            <span class="pu-tl-time">${esc(row.time)}</span>
            <span>${esc(row.phase)}</span>
          </div>
          <span class="pu-pill-badge pu-num">${esc(row.tempo)}</span>
        </div>
        <div class="pu-tl-card-action">${esc(row.action)}</div>
        ${row.cue ? `<div class="pu-tl-card-cue">"${esc(row.cue)}"</div>` : ""}
      </div>
    `).join("");

    const summaryStats = isIntensive
      ? `${intCfg.work_sec}s tập / ${intCfg.rest_sec}s nghỉ · ${intCfg.rounds} vòng · ~${intCfg.estimated_kcal || 180} kcal`
      : `${esc(modeLabel)} · ${total} bài khớp nhạc`;

    const exInlineMeta = isIntensive
      ? `<span>Bài <strong>${puState.activeSlot + 1}/${total}</strong></span>
         <span>·</span>
         <span><strong>${esc(ex.load_label)}</strong></span>
         <span>·</span>
         <span>${intCfg.work_sec}s/${intCfg.rest_sec}s × ${intCfg.rounds} vòng</span>`
      : `<span>Bài <strong>${puState.activeSlot + 1}/${total}</strong></span>
         <span>·</span>
         <span><strong>${esc(ex.load_label)}</strong></span>
         <span>·</span>
         <span>${esc(ex.bpm)} BPM · ${esc(ex.song_title)}</span>`;

    mount.innerHTML = `
      <div class="pu-card pu-plan-card">
        <div class="pu-plan-header">
          <div>
            <h2 class="pu-plan-title">${esc(plan.title)}</h2>
            <p class="pu-plan-sub">${summaryStats}${plan.committed ? " · Đã chốt 72h" : ""}</p>
          </div>
          <div class="pu-plan-actions">
            <button type="button" class="pu-btn-primary pu-desktop-only-btn" onclick="window.puOpenLivePlayer()">
              ${puIcon("play")} ${isIntensive ? "Bắt đầu đếm giờ (Live)" : "Bắt đầu tập (Live)"}
            </button>
            ${!puState.shareMode ? `
              <button type="button" class="pu-btn-ghost" onclick="window.puCommitCurrentPlan()" ${plan.committed ? "disabled" : ""}>
                ${puIcon("check")} ${plan.committed ? "Đã chốt 72h" : "Chốt đã tập (72h)"}
              </button>
              <button type="button" class="pu-btn-ghost" onclick="window.puCopyShareLink()">
                ${puIcon("share")} Chia sẻ
              </button>
            ` : ""}
          </div>
        </div>

        <div id="puSlotRail" class="pu-slot-rail" role="tablist" aria-label="Danh sách bài tập">
          ${railHtml}
        </div>

        <div id="puMediaStage" class="pu-media-block">
          ${stageMediaHtml}
        </div>

        <div class="pu-ex-head">
          <h3 class="pu-ex-title">${esc(nameParts.main)}</h3>
          ${nameParts.sub ? `<div class="pu-ex-subtitle">${esc(nameParts.sub)}</div>` : ""}
          <div class="pu-ex-meta-row">${exInlineMeta}</div>
          ${ex.load_reason ? `<div class="pu-cue-metaphor" style="margin-top:6px;">${esc(ex.load_reason)}</div>` : ""}

          <div class="pu-quick-controls">
            ${weightBtnsHtml || "<div></div>"}
            <div class="pu-ex-action-btns">
              ${!isIntensive && ex.spotify_url ? `<a href="${esc(ex.spotify_url)}" target="_blank" rel="noopener noreferrer" class="pu-btn-ghost">${puIcon("ext")} Spotify</a>` : ""}
              ${!isIntensive ? `<button type="button" class="pu-btn-ghost" onclick="window.puOpenTempoFromPlan()">${puIcon("sliders")} Chỉnh Tempo</button>` : ""}
              ${!puState.shareMode ? `<button type="button" id="puSwapBtn" class="pu-btn-ghost accent" onclick="window.puSwapCurrentExercise()">${puIcon("refresh")} Đổi bài</button>` : ""}
            </div>
          </div>
        </div>

        ${stillsSectionHtml}

        <div class="pu-coaching-sheet">
          <div class="pu-sheet-row">
            <div class="pu-sheet-kicker">Khẩu lệnh đứng lớp</div>
            <div class="pu-cue-quote">"${esc(ex.cue)}"</div>
            <div class="pu-cue-metaphor">${esc(ex.metaphor)}</div>
          </div>

          <div class="pu-sheet-row pu-sheet-two-col">
            <div>
              <div class="pu-sheet-kicker">Điểm cảm nhận cơ</div>
              <div class="pu-sheet-text">${esc(ex.feel_target || ex.metaphor)}</div>
            </div>
            <div>
              <div class="pu-sheet-kicker">Tư thế chuẩn bị</div>
              <div class="pu-sheet-text">${esc(ex.setup)}</div>
            </div>
          </div>

          <div class="pu-sheet-row">
            <div class="pu-stop-alert">
              ${puIcon("alert")}
              <div>
                <div class="pu-stop-title">STOP Bảo vệ khớp</div>
                <div class="pu-stop-body">${esc(ex.stop)}</div>
              </div>
            </div>
          </div>

          <div class="pu-sheet-row">
            <div class="pu-easy-row">
              <div class="pu-sheet-kicker">Easy Option (Người mới / Giảm tải)</div>
              <div class="pu-sheet-text">${esc(ex.easy_option || "Giảm tốc độ 2-2 và bỏ tạ tập trung giữ trục thân chuẩn.")}</div>
            </div>
          </div>

          ${comboHtml ? `
            <div class="pu-sheet-row">
              <div class="pu-sheet-kicker">${isIntensive ? `Chiến lược ${intCfg.rounds} vòng` : "Tiến trình ghép Combo"}</div>
              <div class="pu-combo-grid">${comboHtml}</div>
            </div>
          ` : ""}

          <div class="pu-sheet-row">
            <div class="pu-sheet-kicker">${isIntensive ? `Lịch trình hiệp tập (${intCfg.work_sec}s / ${intCfg.rest_sec}s × ${intCfg.rounds})` : `Timeline 32 phách (${esc(ex.bpm)} BPM)`}</div>
            <div class="pu-timeline-table-wrap">
              <table class="pu-timeline-table">
                <thead>
                  <tr>
                    <th>Thời gian</th>
                    <th>${isIntensive ? "Hiệp tập" : "Đoạn nhạc"}</th>
                    <th>${isIntensive ? "Chế độ" : "Nhịp"}</th>
                    <th>Hành động</th>
                    <th>Khẩu lệnh</th>
                  </tr>
                </thead>
                <tbody>${timelineRowsHtml}</tbody>
              </table>
            </div>
            <div class="pu-timeline-cards">${timelineCardsHtml}</div>
          </div>

          ${!puState.shareMode ? `
            <div class="pu-feedback-bar">
              <span class="pu-feedback-label">Đánh giá cảm nhận sau khi tập:</span>
              <div class="pu-feedback-btns">
                <button type="button" class="pu-btn-ghost" onclick="window.puSendFeedback('great')">Vào cơ chuẩn</button>
                <button type="button" class="pu-btn-ghost" onclick="window.puSendFeedback('too_light')">Hơi nhẹ</button>
                <button type="button" class="pu-btn-ghost danger" onclick="window.puSendFeedback('joint_pain')">Mỏi khớp (Né 30 ngày)</button>
              </div>
            </div>
          ` : ""}
        </div>
      </div>

      <div class="pu-mobile-dock" role="region" aria-label="Điều khiển nhanh bài tập">
        <button type="button" class="pu-dock-nav-btn" onclick="window.puSwitchExercise(${puState.activeSlot - 1})" ${puState.activeSlot <= 0 ? "disabled" : ""} aria-label="Bài trước">
          ${puIcon("prev")}
        </button>
        <button type="button" class="pu-dock-live-btn" onclick="window.puOpenLivePlayer()">
          ${puIcon("play")} ${isIntensive ? "Bắt đầu đếm giờ" : "Bắt đầu Live"}
        </button>
        <button type="button" class="pu-dock-nav-btn" onclick="window.puSwitchExercise(${puState.activeSlot + 1})" ${puState.activeSlot >= total - 1 ? "disabled" : ""} aria-label="Bài tiếp theo">
          ${puIcon("next")}
        </button>
      </div>`;
  }
})();
