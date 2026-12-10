/**
 * MusicSplit Web 控制台逻辑。
 * 只依赖浏览器原生 API：fetch + XMLHttpRequest（上传进度）+ EventSource（任务进度）。
 */

const state = {
  file: null,
  jobId: null,
  polling: null,
  uploadXhr: null,
  engine: null,
  settings: null,
  stemMode: "vocals",
  outputFormat: "wav",
  busy: false,
};

const el = {
  dropzone: document.getElementById("dropzone"),
  fileInput: document.getElementById("fileInput"),
  dropSub: document.getElementById("dropSub"),
  fileCard: document.getElementById("fileCard"),
  fileName: document.getElementById("fileName"),
  fileDetail: document.getElementById("fileDetail"),
  clearFile: document.getElementById("clearFile"),
  stemMode: document.getElementById("stemMode"),
  outputFormat: document.getElementById("outputFormat"),
  startBtn: document.getElementById("startBtn"),
  startHint: document.getElementById("startHint"),
  cancelBtn: document.getElementById("cancelBtn"),
  idleState: document.getElementById("idleState"),
  progressBlock: document.getElementById("progressBlock"),
  progressBar: document.getElementById("progressBar"),
  progressText: document.getElementById("progressText"),
  stageText: document.getElementById("stageText"),
  progressSub: document.getElementById("progressSub"),
  errorBlock: document.getElementById("errorBlock"),
  errorText: document.getElementById("errorText"),
  stemList: document.getElementById("stemList"),
  historyList: document.getElementById("historyList"),
  enginePill: document.getElementById("enginePill"),
  engineText: document.getElementById("engineText"),
  openSettings: document.getElementById("openSettings"),
  settingsDialog: document.getElementById("settingsDialog"),
  lanList: document.getElementById("lanList"),
  engineLogs: document.getElementById("engineLogs"),
  limitHint: document.getElementById("limitHint"),
  toast: document.getElementById("toast"),
  authDialog: document.getElementById("authDialog"),
  authInput: document.getElementById("authTokenInput"),
  authSave: document.getElementById("authSave"),
};

// ---------------- 访问令牌 ----------------

function getToken() {
  return localStorage.getItem("msToken") ?? "";
}

function setToken(value) {
  if (value) {
    localStorage.setItem("msToken", value.trim());
  } else {
    localStorage.removeItem("msToken");
  }
}

/** 为 /api 请求附加 Authorization 头。 */
function withAuth(options = {}) {
  const token = getToken();
  if (!token) return options;
  return { ...options, headers: { ...(options.headers ?? {}), Authorization: `Bearer ${token}` } };
}

function showAuthDialog() {
  el.authDialog.hidden = false;
  el.authInput.focus();
}

function hideAuthDialog() {
  el.authDialog.hidden = true;
}

el.authSave.addEventListener("click", () => {
  const value = el.authInput.value.trim();
  if (!value) {
    toast("请输入访问令牌", "error");
    return;
  }
  setToken(value);
  el.authInput.value = "";
  hideAuthDialog();
  toast("令牌已保存");
  refreshEngine();
  loadHistory();
});

async function apiFetch(url, options = {}) {
  const response = await fetch(url, withAuth(options));
  if (response.status === 401) {
    showAuthDialog("请输入访问令牌");
    throw new Error("需要访问令牌（登录后自动重试）");
  }
  return response;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let index = 0;
  let value = bytes;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 100 || index === 0 ? 0 : 1)} ${units[index]}`;
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return "—";
  const total = Math.round(seconds);
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

let toastTimer = null;
function toast(message, kind = "info") {
  el.toast.textContent = message;
  el.toast.dataset.kind = kind;
  el.toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.toast.classList.remove("show"), 4200);
}

function setStatus(stateName, text) {
  el.enginePill.dataset.state = stateName;
  el.engineText.textContent = text;
}

function updateStartState() {
  const hasFile = Boolean(state.file);
  const engineReady = Boolean(state.engine?.reachable);
  el.startBtn.disabled = !hasFile || state.busy || !engineReady;
  el.startBtn.querySelector(".btn-label").textContent = state.busy ? "分离中…" : "开始分离";
  el.startBtn.querySelector(".spinner").hidden = !state.busy;
  if (state.busy) {
    el.startHint.textContent = "正在处理，请保持页面打开。";
  } else if (!hasFile) {
    el.startHint.textContent = "请先选择文件";
  } else if (!engineReady) {
    el.startHint.textContent = "分离引擎未就绪，请点击右上角「引擎设置」启动。";
  } else {
    el.startHint.textContent = "点击开始，人声与伴奏会自动分离。";
  }
}

// ---------------- 引擎状态 ----------------

async function refreshEngine() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    state.engine = { reachable: true, data };
    // 服务开启鉴权且本地还没有令牌时，弹出登录框
    if (data.auth_required && !getToken()) {
      showAuthDialog("本服务已开启访问控制，请输入访问令牌");
    }
    const engine = data.engine ?? {};
    if (data.limits?.max_upload_mb) {
      el.limitHint.textContent = `单文件上限 ${data.limits.max_upload_mb} MB · ${data.limits.formats.join(" / ").toUpperCase()}`;
    }
    if (engine.running && engine.ready) {
      setStatus("ok", `引擎就绪 · ${(engine.device ?? "cpu").toUpperCase()}`);
    } else if (engine.running) {
      setStatus("busy", "引擎加载模型中…");
    } else {
      setStatus("busy", "引擎正在启动…");
    }
    if (state.busy && engine.current_job && engine.current_job === state.jobId) {
      setStatus("busy", "正在分离当前任务");
    }
  } catch (error) {
    state.engine = { reachable: false, error: error.message };
    setStatus("down", "引擎未连接");
  }
  updateStartState();
}

async function refreshGatewayInfo() {
  try {
    const response = await fetch("/gw/info", { cache: "no-store" });
    if (!response.ok) return;
    state.settings = await response.json();
    renderLanList();
  } catch (error) {
    console.warn("读取网关信息失败", error);
  }
}

function renderLanList() {
  const items = state.settings?.access ?? [];
  el.lanList.innerHTML = "";
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = "未检测到局域网地址（请确认已联网）。";
    el.lanList.append(li);
    return;
  }
  for (const item of items) {
    const li = document.createElement("li");
    li.textContent = item;
    el.lanList.append(li);
  }
}

setInterval(refreshEngine, 3000);

// ---------------- 文件选择 ----------------

function describeFile(file) {
  const type = file.type || "未知类型";
  return `${type} · ${formatBytes(file.size)}`;
}

function setFile(file) {
  if (!file) return;
  const maxMb = state.engine?.data?.limits?.max_upload_mb ?? 300;
  if (file.size > maxMb * 1024 * 1024) {
    toast(`文件超过 ${maxMb} MB 上限`, "error");
    return;
  }
  state.file = file;
  el.fileName.textContent = file.name;
  el.fileDetail.textContent = describeFile(file);
  el.fileCard.hidden = false;
  el.dropSub.textContent = "已选择文件，可重新拖入替换";
  updateStartState();
}

function clearFile() {
  state.file = null;
  el.fileInput.value = "";
  el.fileCard.hidden = true;
  el.dropSub.textContent = "也可以直接从资源管理器拖入";
  updateStartState();
}

el.fileInput.addEventListener("change", () => {
  setFile(el.fileInput.files?.[0] ?? null);
});

el.clearFile.addEventListener("click", (event) => {
  event.preventDefault();
  clearFile();
});

for (const type of ["dragenter", "dragover"]) {
  el.dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    el.dropzone.classList.add("dragover");
  });
}

for (const type of ["dragleave", "drop"]) {
  el.dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    el.dropzone.classList.remove("dragover");
  });
}

el.dropzone.addEventListener("drop", (event) => {
  const file = event.dataTransfer?.files?.[0];
  if (file) setFile(file);
});

// 整页拖入也接受
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => {
  event.preventDefault();
  const file = event.dataTransfer?.files?.[0];
  if (file) setFile(file);
});

// ---------------- 分段选择 ----------------

function bindSegmented(container, onChange) {
  container.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-value]");
    if (!button || state.busy) return;
    for (const item of container.querySelectorAll("button")) {
      item.classList.toggle("active", item === button);
    }
    onChange(button.dataset.value);
  });
}

bindSegmented(el.stemMode, (value) => {
  state.stemMode = value;
});

bindSegmented(el.outputFormat, (value) => {
  state.outputFormat = value;
});

// ---------------- 任务进度 ----------------

function resetResultPanel() {
  el.errorBlock.hidden = true;
  el.stemList.innerHTML = "";
  el.progressBar.style.width = "0%";
  el.progressText.textContent = "0%";
  el.stageText.textContent = "准备中…";
  el.progressSub.textContent = "";
  el.cancelBtn.hidden = true;
  el.idleState.hidden = true;
  el.progressBlock.hidden = false;
}

function renderProgress(job) {
  const percent = Math.round((job.progress ?? 0) * 100);
  el.progressBar.style.width = `${percent}%`;
  el.progressText.textContent = `${percent}%`;
  el.stageText.textContent = job.stage || "处理中…";
  const parts = [];
  if (job.duration_sec) parts.push(`时长 ${formatDuration(job.duration_sec)}`);
  if (job.sample_rate) parts.push(`${job.sample_rate} Hz`);
  if (job.device) parts.push(job.device.toUpperCase());
  if (job.elapsed_sec) parts.push(`已用时 ${job.elapsed_sec}s`);
  el.progressSub.textContent = parts.join(" · ");
}

function renderStems(job) {
  el.stemList.innerHTML = "";
  for (const item of job.outputs ?? []) {
    const card = document.createElement("article");
    card.className = "stem-card";

    const head = document.createElement("div");
    head.className = "stem-head";

    const title = document.createElement("div");
    title.className = "stem-title";

    const badge = document.createElement("span");
    badge.className = `stem-badge${item.stem === "no_vocals" ? " accent-pink" : ""}`;
    badge.textContent = item.stem === "vocals" ? "VOX" : item.label.slice(0, 1);

    const nameWrap = document.createElement("div");
    const strong = document.createElement("div");
    strong.textContent = item.label;
    const meta = document.createElement("div");
    meta.className = "stem-meta";
    meta.textContent = `${item.format.toUpperCase()} · ${formatBytes(item.size_bytes)} · ${formatDuration(item.duration_sec)}`;
    nameWrap.append(strong, meta);
    title.append(badge, nameWrap);

    const actions = document.createElement("div");
    actions.className = "stem-actions";

    const download = document.createElement("a");
    download.className = "ghost-btn small";
    download.href = `/api/jobs/${job.job_id}/files/${item.stem}`;
    download.textContent = "下载";
    download.setAttribute("download", "");

    actions.append(download);
    head.append(title, actions);

    const audio = document.createElement("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = `/api/jobs/${job.job_id}/audio/${item.stem}`;

    card.append(head, audio);
    el.stemList.append(card);
  }
}

function finishJob(job) {
  state.busy = false;
  el.cancelBtn.hidden = true;
  if (job.status === "done") {
    el.progressBlock.hidden = true;
    renderStems(job);
    toast("分离完成，可试听或下载。", "info");
  } else if (job.status === "failed") {
    el.progressBlock.hidden = true;
    el.errorBlock.hidden = false;
    el.errorText.textContent = job.message || "未知错误";
    toast("分离失败", "error");
  } else if (job.status === "canceled") {
    el.progressBlock.hidden = true;
    el.idleState.hidden = false;
    toast("任务已取消");
  }
  updateStartState();
  loadHistory();
  refreshEngine();
}

function subscribeJob(jobId) {
  if (state.polling) {
    clearInterval(state.polling);
    state.polling = null;
  }
  const tick = async () => {
    try {
      const response = await apiFetch(`/api/jobs/${jobId}`);
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const { job } = await response.json();
      renderProgress(job);
      if (state.jobId === jobId && ["done", "failed", "canceled"].includes(job.status)) {
        clearInterval(state.polling);
        state.polling = null;
        finishJob(job);
      }
    } catch (error) {
      console.warn("轮询任务失败", error);
    }
  };
  tick();
  state.polling = setInterval(tick, 900);
}

// ---------------- 上传并提交 ----------------

function uploadFile(file, formData) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    state.uploadXhr = xhr;
    xhr.open("POST", "/api/jobs");
    xhr.responseType = "json";
    const token = getToken();
    if (token) {
      xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    }

    xhr.upload.addEventListener("progress", (event) => {
      if (!event.lengthComputable) return;
      const percent = Math.round((event.loaded / event.total) * 100);
      el.progressBar.style.width = `${Math.min(percent, 12)}%`;
      el.progressText.textContent = `${percent}% 上传中`;
      el.stageText.textContent = "上传文件";
      el.progressSub.textContent = `${formatBytes(event.loaded)} / ${formatBytes(event.total)}`;
    });

    xhr.addEventListener("load", () => {
      state.uploadXhr = null;
      const body = xhr.response ?? safeParse(xhr.responseText);
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body);
      } else {
        reject(new Error(body?.detail ?? `上传失败 (HTTP ${xhr.status})`));
      }
    });

    xhr.addEventListener("error", () => {
      state.uploadXhr = null;
      reject(new Error("上传失败，请检查网关与引擎是否运行。"));
    });

    xhr.addEventListener("abort", () => {
      state.uploadXhr = null;
      reject(new Error("上传已取消"));
    });

    xhr.send(formData);
  });
}

function safeParse(text) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function startSeparation() {
  if (!state.file || state.busy) return;
  if (!state.engine?.reachable) {
    toast("分离引擎未连接", "error");
    return;
  }

  state.busy = true;
  state.jobId = null;
  updateStartState();
  resetResultPanel();
  el.cancelBtn.hidden = false;

  const formData = new FormData();
  formData.append("file", state.file, state.file.name);
  formData.append("stem_mode", state.stemMode);
  formData.append("output_format", state.outputFormat);

  try {
    const body = await uploadFile(state.file, formData);
    const job = body?.job;
    if (!job?.job_id) {
      throw new Error("服务端未返回任务编号");
    }
    state.jobId = job.job_id;
    renderProgress(job);
    subscribeJob(job.job_id);
  } catch (error) {
    state.busy = false;
    el.progressBlock.hidden = true;
    el.idleState.hidden = false;
    el.cancelBtn.hidden = true;
    toast(error.message, "error");
    updateStartState();
  }
}

el.startBtn.addEventListener("click", startSeparation);

el.cancelBtn.addEventListener("click", async () => {
  if (!state.jobId) {
    state.uploadXhr?.abort();
    return;
  }
  try {
    await apiFetch(`/api/jobs/${state.jobId}/cancel`, { method: "POST" });
    toast("已请求取消");
  } catch (error) {
    toast(`取消失败: ${error.message}`, "error");
  }
});

// ---------------- 历史记录 ----------------

async function loadHistory() {
  try {
    const response = await apiFetch("/api/jobs?limit=12");
    if (!response.ok) return;
    const { jobs } = await response.json();
    el.historyList.innerHTML = "";
    if (!jobs?.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "暂无记录";
      el.historyList.append(p);
      return;
    }
    for (const job of jobs) {
      const row = document.createElement("div");
      row.className = "history-item";

      const info = document.createElement("span");
      const name = document.createElement("span");
      name.textContent = job.source_name;
      const meta = document.createElement("span");
      meta.className = "muted";
      meta.textContent = ` · ${statusLabel(job.status)} · ${new Date(job.created_at * 1000).toLocaleTimeString()}`;
      info.append(name, meta);

      const open = document.createElement("button");
      open.type = "button";
      open.textContent = job.status === "done" ? "查看结果" : "查看进度";
      open.addEventListener("click", async () => {
        if (job.status === "done") {
          el.idleState.hidden = true;
          el.progressBlock.hidden = true;
          el.errorBlock.hidden = true;
          renderStems(job);
        } else if (["queued", "running"].includes(job.status)) {
          state.jobId = job.job_id;
          state.busy = true;
          resetResultPanel();
          el.cancelBtn.hidden = false;
          subscribeJob(job.job_id);
        } else {
          toast(job.message || statusLabel(job.status), "error");
        }
      });

      row.append(info, open);
      el.historyList.append(row);
    }
  } catch (error) {
    console.warn("读取历史失败", error);
  }
}

function statusLabel(status) {
  return { queued: "排队中", running: "分离中", done: "已完成", failed: "失败", canceled: "已取消" }[status] ?? status;
}

// ---------------- 设置弹窗 ----------------

let enginePoll = null;

async function openSettings() {
  const cfg = await fetch("/gw/config").then((r) => r.json());
  document.getElementById("cfgEngineHost").value = cfg.config.engineHost ?? "";
  document.getElementById("cfgEnginePort").value = cfg.config.enginePort ?? "";
  document.getElementById("cfgEnginePython").value = cfg.config.enginePython ?? "";
  document.getElementById("cfgAutoStart").checked = Boolean(cfg.config.autoStartEngine);
  el.settingsDialog.showModal();
  await refreshGatewayInfo();
  await refreshEngineLogs();
  enginePoll = setInterval(refreshEngineLogs, 2500);
}

async function refreshEngineLogs() {
  try {
    const response = await fetch("/gw/engine", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    el.engineLogs.textContent = (data.logs ?? []).join("\n") || "（暂无日志）";
    if (data.lastError) {
      el.engineLogs.textContent += `\n\n[最近错误] ${data.lastError}`;
    }
  } catch (error) {
    console.warn("读取引擎日志失败", error);
  }
}

el.openSettings.addEventListener("click", openSettings);
el.settingsDialog.addEventListener("close", () => {
  clearInterval(enginePoll);
  enginePoll = null;
});

document.getElementById("btnSaveConfig").addEventListener("click", async () => {
  const payload = {
    engineHost: document.getElementById("cfgEngineHost").value.trim(),
    enginePort: Number(document.getElementById("cfgEnginePort").value),
    enginePython: document.getElementById("cfgEnginePython").value.trim(),
    autoStartEngine: document.getElementById("cfgAutoStart").checked,
  };
  try {
    const response = await fetch("/gw/config", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail ?? "保存失败");
    }
    toast("设置已保存");
    await refreshEngine();
  } catch (error) {
    toast(error.message, "error");
  }
});

async function engineAction(path, label) {
  toast(`${label}中…`);
  try {
    const response = await fetch(path, { method: "POST" });
    const data = await response.json();
    if (data.result?.error) {
      toast(`${label}失败：${data.result.error}`, "error");
    } else {
      toast(`${label}成功`);
    }
    await refreshEngine();
    await refreshEngineLogs();
  } catch (error) {
    toast(`${label}失败: ${error.message}`, "error");
  }
}

document.getElementById("btnEngineStart").addEventListener("click", () => engineAction("/gw/engine/start", "启动引擎"));
document.getElementById("btnEngineStop").addEventListener("click", () => engineAction("/gw/engine/stop", "停止引擎"));
document.getElementById("btnEngineRestart").addEventListener("click", () => engineAction("/gw/engine/restart", "重启引擎"));

// ---------------- 初始化 ----------------

(async function init() {
  await refreshEngine();
  await refreshGatewayInfo();
  await loadHistory();
})();