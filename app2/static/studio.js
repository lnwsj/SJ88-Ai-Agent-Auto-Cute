"use strict";

const get = id => document.getElementById(id);
const activeStatuses = new Set(["queued", "rendering", "verifying"]);
const workingText = "กำลังทำคลิป…";
const pendingUploadKey = "sj88.pendingAutoUpload";
const state = {job: null, busy: true, pendingUpload: readPendingUpload(), retryFile: null, pollTimer: null};

function readPendingUpload() {
  try {
    return JSON.parse(sessionStorage.getItem(pendingUploadKey));
  } catch {
    return null;
  }
}

function rememberUpload(upload) {
  state.pendingUpload = upload;
  try {
    if (upload) sessionStorage.setItem(pendingUploadKey, JSON.stringify(upload));
    else sessionStorage.removeItem(pendingUploadKey);
  } catch {
    // The current page can still retry with the same upload ID if storage is unavailable.
  }
}

function failure(receipt, status, fallback) {
  const error = new Error(typeof receipt?.detail === "string" ? receipt.detail : fallback);
  error.status = status;
  error.code = receipt?.error;
  return error;
}

async function api(path, method = "GET") {
  const response = await fetch(path, {method, headers: {"X-Request-ID": crypto.randomUUID()}});
  const receipt = await response.json().catch(() => null);
  if (!response.ok) throw failure(receipt, response.status, "เชื่อมต่อไม่ได้ กรุณาลองอีกครั้ง");
  return receipt;
}

function upload(file, uploadId) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/uploads/auto");
    xhr.responseType = "json";
    xhr.timeout = 180000;
    xhr.setRequestHeader("X-Request-ID", crypto.randomUUID());
    xhr.setRequestHeader("X-Upload-ID", uploadId);
    xhr.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = event => {
      if (event.lengthComputable && event.loaded === event.total) {
        setWorkStatus("upload_check", workingText, file.name);
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve(xhr.response);
      else {
        const fallback = xhr.status === 413 ? "ไฟล์ใหญ่เกินไป กรุณาเลือกคลิปที่เล็กลง" :
          "อัปโหลดไม่สำเร็จ กรุณาลองอีกครั้ง";
        reject(failure(xhr.response, xhr.status, fallback));
      }
    };
    xhr.onerror = xhr.ontimeout = () => reject(failure(null, 0, "อัปโหลดไม่สำเร็จ ลองตรวจการเชื่อมต่อ"));
    xhr.send(file);
  });
}

function setWorkStatus(status, text, filename = "", id = "") {
  get("work").hidden = false;
  const label = get("work-status");
  label.dataset.status = status;
  if (id) label.dataset.jobId = id;
  else delete label.dataset.jobId;
  if (label.textContent !== text) label.textContent = text;
  const file = get("work-file");
  file.hidden = !filename;
  if (file.textContent !== filename) file.textContent = filename;
}

function refreshControls() {
  const job = state.job;
  const stage = get("work-status").dataset.status;
  const ready = stage === "ready";
  const processing = activeStatuses.has(job?.status) ||
    (state.busy && ["uploading", "upload_check", "retrying"].includes(stage));
  const dropzone = get("dropzone");
  dropzone.hidden = processing;
  dropzone.classList.toggle("compact", stage !== "idle");
  get("upload-mark").hidden = stage !== "idle";
  get("drop-hint").hidden = stage !== "idle";
  get("choose-file").disabled = state.busy || processing;
  get("choose-file").textContent = ready ? "เลือกคลิปถัดไป" : "เลือกวิดีโอ";
  get("retry-work").hidden = stage !== "failed" || !(job?.retryable || state.retryFile);
  get("retry-work").disabled = state.busy;
}

function clearResult() {
  get("work-result").hidden = true;
  const player = get("result-video");
  if (player.hasAttribute("src")) {
    player.removeAttribute("src");
    player.load();
  }
  get("download-video").removeAttribute("href");
}

function track(receipt) {
  const job = receipt?.job || receipt;
  if (!job?.id || (!activeStatuses.has(job.status) && !["ready", "failed"].includes(job.status))) {
    throw new Error("อ่านสถานะคลิปไม่ได้ กรุณาลองอีกครั้ง");
  }
  clearTimeout(state.pollTimer);
  state.job = job;
  if (job.status === "failed") {
    setWorkStatus("failed", job.error || "ทำคลิปไม่สำเร็จ กรุณาลองใหม่", job.name, job.id);
  } else if (job.status === "ready") {
    if (job.video_url && job.download_url) {
      get("result-video").src = job.video_url;
      get("download-video").href = job.download_url;
      get("work-result").hidden = false;
      setWorkStatus("ready", "คลิปพร้อมแล้ว", job.name, job.id);
    } else {
      setWorkStatus("failed", "เปิดคลิปไม่ได้ กรุณาเลือกวิดีโออีกครั้ง", job.name, job.id);
    }
  } else {
    const stage = job.stage === "reading_review" ? job.stage : job.status;
    setWorkStatus(stage, workingText, job.name, job.id);
    state.pollTimer = setTimeout(() => void poll(job.id), 1200);
  }
  refreshControls();
}

async function poll(id) {
  try {
    const receipt = await api("/api/jobs/" + encodeURIComponent(id));
    if (state.job?.id === id) track(receipt);
  } catch (error) {
    const job = state.job;
    if (job?.id !== id) return;
    if (error.status === 404 || error.status === 401) {
      state.job = null;
      setWorkStatus("failed", error.message, job.name, id);
      refreshControls();
    } else {
      setWorkStatus("reconnecting", workingText, job.name, id);
      state.pollTimer = setTimeout(() => void poll(id), 4000);
    }
  }
}

async function picked(file) {
  if (!file || state.busy || activeStatuses.has(state.job?.status)) return;
  state.busy = true;
  state.job = null;
  state.retryFile = null;
  clearResult();
  const pending = state.pendingUpload;
  if (pending?.name === file.name && pending.size === file.size && pending.modified === file.lastModified) {
    await recoverUpload(pending, "อัปโหลดไม่สำเร็จ กรุณาลองอีกครั้ง", file);
    return;
  }
  const selected = {id: crypto.randomUUID(), name: file.name, size: file.size, modified: file.lastModified};
  rememberUpload(selected);
  await sendUpload(file, selected);
}

function acceptUpload(receipt) {
  track(receipt);
  rememberUpload(null);
  state.retryFile = null;
}

function stopWaiting() {
  state.busy = false;
  refreshControls();
}

async function sendUpload(file, pending) {
  setWorkStatus("uploading", workingText, file.name);
  refreshControls();
  try {
    acceptUpload(await upload(file, pending.id));
  } catch (error) {
    if (!error.status || error.code === "UPLOAD_IN_PROGRESS" || error.status >= 500) {
      state.retryFile = file;
      await recoverUpload(pending, error.message);
      return;
    }
    if (error.status === 429) state.retryFile = file;
    else rememberUpload(null);
    setWorkStatus("failed", error.message, file.name);
  }
  stopWaiting();
}

async function recoverUpload(pending, fallback, replayFile = null) {
  setWorkStatus("upload_check", workingText, pending.name);
  refreshControls();
  try {
    acceptUpload(await api("/api/uploads/auto/" + encodeURIComponent(pending.id)));
  } catch (error) {
    if (error.code === "UPLOAD_IN_PROGRESS") {
      state.pollTimer = setTimeout(() => void recoverUpload(pending, fallback, replayFile), 1500);
      return;
    }
    if (error.status === 404 && replayFile) {
      await sendUpload(replayFile, pending);
      return;
    }
    if (replayFile) state.retryFile = replayFile;
    setWorkStatus("failed", fallback, pending.name);
  }
  stopWaiting();
}

async function retry() {
  if (state.busy) return;
  if (state.retryFile) {
    await picked(state.retryFile);
    return;
  }
  const job = state.job;
  if (job?.status !== "failed" || !job.retryable) return;
  state.busy = true;
  setWorkStatus("retrying", workingText, job.name, job.id);
  refreshControls();
  try {
    track(await api("/api/jobs/" + encodeURIComponent(job.id) + "/retry", "POST"));
  } catch (error) {
    setWorkStatus("failed", error.message, job.name, job.id);
  } finally {
    state.busy = false;
    refreshControls();
  }
}

async function restore() {
  if (state.pendingUpload) {
    await recoverUpload(state.pendingUpload, "อัปโหลดไม่สำเร็จ กรุณาเลือกวิดีโออีกครั้ง");
    return;
  }
  try {
    const {jobs} = await api("/api/jobs");
    const latest = jobs.find(job => job.settings?.auto_review === true && job.status !== "draft");
    if (latest) track(latest);
  } catch {
    setWorkStatus("failed", "โหลดสถานะคลิปครั้งก่อนไม่ได้");
  } finally {
    stopWaiting();
  }
}

get("choose-file").addEventListener("click", () => get("file").click());
get("file").addEventListener("change", event => {
  const file = event.target.files[0];
  event.target.value = "";
  void picked(file);
});
get("retry-work").addEventListener("click", () => void retry());
for (const eventName of ["dragover", "drop"]) document.addEventListener(eventName, event => {
  if (event.dataTransfer.types.includes("Files")) event.preventDefault();
});
const dropzone = get("dropzone");
for (const eventName of ["dragenter", "dragover"]) dropzone.addEventListener(eventName, event => {
  event.preventDefault();
  if (!state.busy) dropzone.classList.add("dragging");
});
dropzone.addEventListener("dragleave", event => {
  if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove("dragging");
});
dropzone.addEventListener("drop", event => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  void picked(event.dataTransfer.files[0]);
});
void restore();
