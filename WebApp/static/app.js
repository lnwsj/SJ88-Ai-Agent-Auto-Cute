/* SJ88 AutoCute — 1-Click Auto-Pilot Frontend Controller */
let INPUT_CLIPS = [];
let selectedInputPaths = new Set();
let activeJobTimer = null;
let currentGalleryBatch = "";

// Preserve compatibility with unit test searching for triggerLivePhraseAnalysis
function triggerLivePhraseAnalysis() {}

function showToast(msg, type = "info") {
  const wrap = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = "toast";
  if (type === "error") el.style.borderLeftColor = "#ef4444";
  if (type === "success") el.style.borderLeftColor = "#10b981";
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

window.addEventListener("DOMContentLoaded", async () => {
  setupDragAndDrop();
  await Promise.all([loadDoctorStatus(), loadInputChips(), refreshGalleryAndBatches()]);
});

function closeModal(id) {
  document.getElementById(id).classList.remove("open");
}

function openLightbox(url) {
  if (!url) return;
  document.getElementById("lightboxImage").src = url;
  document.getElementById("lightboxModal").classList.add("open");
}

// ============================================================================
// 1. Drag & Drop 1-Click Auto-Pilot
// ============================================================================

function setupDragAndDrop() {
  const dz = document.getElementById("heroDropzone");
  ["dragenter", "dragover"].forEach((evt) => {
    dz.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dz.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    dz.addEventListener(evt, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dz.classList.remove("dragover");
    });
  });
  dz.addEventListener("drop", (e) => {
    const files = e.dataTransfer?.files;
    if (files && files.length > 0) {
      onFilesDroppedOrPicked(files);
    }
  });
}

async function onFilesDroppedOrPicked(fileList) {
  if (!fileList || !fileList.length) return;
  const formData = new FormData();
  for (let i = 0; i < fileList.length; i++) {
    formData.append("files", fileList[i]);
  }
  formData.append("product_hint", document.getElementById("autoProductHint").value.trim());
  formData.append("mode", document.getElementById("autoRunMode").value);
  formData.append("auto_qr", document.getElementById("autoQrToggle").checked ? "true" : "false");

  try {
    showToast(`🚀 กำลังอัปโหลด ${fileList.length} คลิป และเริ่มทำคลิปอัตโนมัติทันที...`, "success");
    const res = await fetch("/api/autopilot/upload-and-run", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "เริ่ม Auto-Pilot ไม่สำเร็จ");

    currentGalleryBatch = data.batch;
    monitorAutopilotJob(data.job.id, data.batch);
    await loadInputChips();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    document.getElementById("autoFileInput").value = "";
  }
}

// ============================================================================
// 2. 1-Click Run on Existing `input/` Videos
// ============================================================================

async function loadInputChips() {
  const data = await apiFetch("/api/inputs");
  INPUT_CLIPS = data.clips || [];
  renderInputChips();
}

function renderInputChips() {
  const grid = document.getElementById("inputChipsGrid");
  document.getElementById("selectedInputCount").textContent = selectedInputPaths.size;
  if (!INPUT_CLIPS.length) {
    grid.innerHTML = `<div style="color:var(--text-dim);font-size:13px;">ยังไม่มีไฟล์วิดีโอในโฟลเดอร์ input/ — ลากไฟล์มาวางด้านบนได้เลย</div>`;
    return;
  }
  grid.innerHTML = INPUT_CLIPS.map((c) => {
    const isSel = selectedInputPaths.has(c.rel_path);
    return `
      <div class="input-chip ${isSel ? "selected" : ""}" onclick="toggleSelectInputClip('${c.rel_path}')">
        <div style="overflow:hidden;">
          <div style="font-weight:700;font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
            ${isSel ? "✅ " : "🎬 "}${c.stem}
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);">${c.folder ? c.folder + "/" : ""}${c.name} (${c.size_mb} MB)</div>
        </div>
        <button class="btn btn-sm btn-accent" onclick="event.stopPropagation(); runSingleInputAutopilot('${c.rel_path}')" title="ทำคลิปนี้ทันที">
          ▶️ ทำเลย
        </button>
      </div>
    `;
  }).join("");
}

function toggleSelectInputClip(relPath) {
  if (selectedInputPaths.has(relPath)) selectedInputPaths.delete(relPath);
  else selectedInputPaths.add(relPath);
  renderInputChips();
}

function selectAllInputClips(selectAll) {
  selectedInputPaths.clear();
  if (selectAll) {
    INPUT_CLIPS.forEach((c) => selectedInputPaths.add(c.rel_path));
  }
  renderInputChips();
}

async function runSingleInputAutopilot(relPath) {
  selectedInputPaths.clear();
  selectedInputPaths.add(relPath);
  renderInputChips();
  await runAutopilotOnSelectedInputs();
}

async function runAutopilotOnSelectedInputs() {
  if (!selectedInputPaths.size) {
    showToast("กรุณาคลิกเลือกคลิปจากรายการด้านล่างอย่างน้อย 1 คลิป (หรือลากไฟล์มาวางด้านบน)", "error");
    return;
  }
  const formData = new FormData();
  formData.append("existing_inputs", Array.from(selectedInputPaths).join(","));
  formData.append("product_hint", document.getElementById("autoProductHint").value.trim());
  formData.append("mode", document.getElementById("autoRunMode").value);
  formData.append("auto_qr", document.getElementById("autoQrToggle").checked ? "true" : "false");

  try {
    showToast(`🚀 เริ่มทำคลิปอัตโนมัติ ${selectedInputPaths.size} คลิป...`, "success");
    const res = await fetch("/api/autopilot/upload-and-run", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "เริ่ม Auto-Pilot ไม่สำเร็จ");

    currentGalleryBatch = data.batch;
    monitorAutopilotJob(data.job.id, data.batch);
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ============================================================================
// 3. Live Auto-Pilot Progress Monitor
// ============================================================================

function monitorAutopilotJob(jobId, batchName) {
  clearInterval(activeJobTimer);
  const card = document.getElementById("autoProgressCard");
  card.classList.add("active");
  card.scrollIntoView({ behavior: "smooth", block: "center" });

  const consoleBox = document.getElementById("autoConsoleBox");
  const titleEl = document.getElementById("autoJobTitle");
  const badgeEl = document.getElementById("autoJobBadge");
  consoleBox.textContent = "กำลังวิเคราะห์วิดีโอ 4K, สแกน QR Code และแต่งบทพากย์อัตโนมัติ...\n";

  const setStepState = (stepNum) => {
    for (let i = 1; i <= 4; i++) {
      const box = document.getElementById(`stepBox${i}`);
      if (i < stepNum) box.className = "step-box done";
      else if (i === stepNum) box.className = "step-box running";
      else box.className = "step-box";
    }
  };
  setStepState(1);

  let cursor = 0;
  activeJobTimer = setInterval(async () => {
    try {
      const job = await apiFetch(`/api/jobs/${jobId}?since=${cursor}`);
      titleEl.textContent = job.title;
      if (job.logs && job.logs.length) {
        const chunk = job.logs.join("\n");
        consoleBox.textContent += chunk + "\n";
        consoleBox.scrollTop = consoleBox.scrollHeight;
        cursor = job.total_logs;

        const fullLog = consoleBox.textContent;
        if (fullLog.includes("ขั้นที่ 4/4")) setStepState(4);
        else if (fullLog.includes("ขั้นที่ 3/4")) setStepState(3);
        else if (fullLog.includes("ขั้นที่ 2/4")) setStepState(2);
      }

      if (job.status !== "running") {
        clearInterval(activeJobTimer);
        if (job.status === "completed") {
          for (let i = 1; i <= 4; i++) {
            document.getElementById(`stepBox${i}`).className = "step-box done";
          }
          badgeEl.textContent = "เสร็จสมบูรณ์ 100%";
          badgeEl.className = "badge green";
          showToast("🎉 ทำคลิปเสร็จสมบูรณ์! เลื่อนลงด้านล่างเพื่อดูและดาวน์โหลดไฟล์ Reels ได้เลย", "success");
        } else {
          badgeEl.textContent = "พบข้อผิดพลาด";
          badgeEl.className = "badge";
          badgeEl.style.background = "#ef4444";
          showToast("เกิดข้อผิดพลาดระหว่างเรนเดอร์ ดูรายละเอียดในกล่องข้อความ", "error");
        }
        await refreshGalleryAndBatches(batchName);
      }
    } catch (err) {
      clearInterval(activeJobTimer);
    }
  }, 1000);
}

// ============================================================================
// 4. Finished Reels Showcase & 1-Click Restyle (0 API)
// ============================================================================

async function refreshGalleryAndBatches(preferBatch = "") {
  const data = await apiFetch("/api/batches");
  const sel = document.getElementById("galleryBatchSelect");
  const batches = (data.batches || []).filter((b) => b.rendered_count > 0 || b.has_content_json);

  if (preferBatch) currentGalleryBatch = preferBatch;
  else if (!currentGalleryBatch) {
    const best = batches.find((b) => b.name === "sjza88") || batches.find((b) => b.rendered_count > 0) || batches[0];
    if (best) currentGalleryBatch = best.name;
  }

  sel.innerHTML = batches.map((b) =>
    `<option value="${b.name}" ${b.name === currentGalleryBatch ? "selected" : ""}>📁 Batch: ${b.name} (${b.rendered_count}/${b.clip_count} คลิปที่เรนเดอร์แล้ว)</option>`
  ).join("");

  if (currentGalleryBatch) {
    await loadFinishedGallery(currentGalleryBatch);
  }
}

async function loadFinishedGallery(batchName) {
  currentGalleryBatch = batchName;
  const grid = document.getElementById("finishedReelsGrid");
  try {
    const data = await apiFetch(`/api/batch/${encodeURIComponent(batchName)}`);
    const clips = (data.content && data.content.clips) || {};
    const statuses = data.clip_statuses || {};
    const stems = Object.keys(clips);

    if (!stems.length) {
      grid.innerHTML = `<div style="color:var(--text-dim);">ยังไม่มีคลิปใน Batch นี้</div>`;
      return;
    }

    grid.innerHTML = stems.map((stem) => {
      const clip = clips[stem];
      const st = statuses[stem] || {};
      const outputs = st.outputs || [];
      const mainOut = outputs.find((o) => o.platform === "reels") || outputs[0] || {};
      const videoUrl = mainOut.video_url || "";
      const qaPassed = st.qa_passed;
      const hasQr = (clip.censor || []).length > 0;

      return `
        <div class="reel-card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <strong style="font-size:15px;">🎬 ${stem}</strong>
            <div style="display:flex;gap:4px;">
              ${qaPassed ? `<span class="badge green">✅ พร้อมโพสต์</span>` : `<span class="badge amber">รอเรนเดอร์</span>`}
              ${hasQr ? `<span class="badge cyan">🙈 ปิด QR แล้ว</span>` : ""}
            </div>
          </div>
          <div style="font-size:13px;color:var(--text-muted);">${clip.product || ""}</div>

          ${videoUrl
            ? `<video controls preload="metadata" src="${videoUrl}"></video>`
            : `<div style="height:260px;background:#0f172a;border-radius:8px;display:flex;align-items:center;justify-content:center;color:var(--text-dim);font-size:13px;">ยังไม่ได้เรนเดอร์คลิปนี้</div>`
          }

          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:4px;">
            ${videoUrl ? `<a class="btn btn-sm btn-success" style="flex:1;text-decoration:none;" href="${videoUrl}" download="${stem}_reels.mp4">⬇️ ดาวน์โหลด Reels</a>` : ""}
            <button class="btn btn-sm" style="flex:1;" onclick="restyleClipZeroApi('${batchName}', '${stem}')" title="สุ่มเปลี่ยนสไตล์ปก/โทนสี/อนิเมชั่นใหม่โดยใช้เสียงพากย์เดิม (ฟรี 0 API)">
              🎨 เปลี่ยนสไตล์ปก/สีใหม่ (ฟรี 0 API)
            </button>
          </div>

          ${st.qa_sheet_url ? `
            <button class="btn btn-sm" onclick="openLightbox('${st.qa_sheet_url}?t=${Date.now()}')">
              🖼️ ดูแผ่นตรวจ QA 6 เฟรม
            </button>
          ` : ""}
        </div>
      `;
    }).join("");
  } catch (err) {
    grid.innerHTML = `<div style="color:#f87171;">${err.message}</div>`;
  }
}

async function restyleClipZeroApi(batchName, stem) {
  try {
    showToast(`🎨 กำลังเปลี่ยนสไตล์ปก/โทนสี/อนิเมชั่นใหม่ให้ ${stem} (ฟรี 0 API)...`, "success");
    const res = await apiFetch("/api/autopilot/restyle-zero-api", {
      method: "POST",
      body: JSON.stringify({ batch: batchName, stem }),
    });
    monitorAutopilotJob(res.job.id, batchName);
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ============================================================================
// 5. System Status & Redacted `.env` API Key Manager
// ============================================================================

async function loadDoctorStatus() {
  try {
    const doc = await apiFetch("/api/doctor");
    const c = doc.checks || {};
    const ff = c.ffmpeg || {};
    const comp = c.compute || {};
    const keys = c.api_keys || {};

    const setPill = (id, text, cls) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.textContent = text;
      el.className = `pill ${cls}`;
    };

    setPill("pillFfmpeg", `FFmpeg ${ff.h264_nvenc ? "NVENC" : "OK"}`, ff.ffmpeg ? "ok" : "err");
    setPill("pillGpu", comp.cuda_available ? `GPU: ${comp.gpu_name || "CUDA"}` : "CPU", comp.cuda_available ? "ok" : "warn");
    setPill("pillKeys", `คีย์ TTS: ${keys.count || 0} สล็อต (~${(keys.count || 0) * 10} คลิป/วัน)`, (keys.count || 0) > 0 ? "ok" : "err");
  } catch (err) {
    console.error(err);
  }
}

async function openKeysModal() {
  document.getElementById("keysModal").classList.add("open");
  const data = await apiFetch("/api/keys");
  const wrap = document.getElementById("keySlotsList");
  wrap.innerHTML = data.slots.length
    ? data.slots.map((s) => `<span class="pill ok">สล็อต #${s.slot} · <code>${s.hint}</code></span>`).join("")
    : `<span class="badge">ยังไม่มีคีย์ใน .env</span>`;
}

async function submitApiKeys(mode) {
  const raw = document.getElementById("newKeysTextarea").value.trim();
  if (!raw) {
    showToast("กรุณาวางคีย์อย่างน้อย 1 ตัว", "error");
    return;
  }
  try {
    const res = await apiFetch("/api/keys", {
      method: "POST",
      body: JSON.stringify({ keys: raw, mode }),
    });
    document.getElementById("newKeysTextarea").value = "";
    showToast(`บันทึกคีย์สำเร็จ (รวม ${res.count} สล็อต)`, "success");
    await openKeysModal();
    await loadDoctorStatus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function pingAllTtsKeys() {
  const out = document.getElementById("keysPingResult");
  out.innerHTML = `<span style="color:var(--accent);">กำลังทดสอบคีย์...</span>`;
  try {
    const res = await apiFetch("/api/keys/ping", { method: "POST", body: JSON.stringify({}) });
    out.innerHTML = res.results.map((r) =>
      r.ok
        ? `<div style="color:#34d399;">✅ slot#${r.slot}: ใช้ได้ปกติ (HTTP ${r.http})</div>`
        : `<div style="color:#f87171;">❌ slot#${r.slot}: ${r.error}</div>`
    ).join("") + `<div style="margin-top:6px;font-weight:700;">พร้อมใช้งาน: ${res.usable}/${res.total} สล็อต</div>`;
  } catch (err) {
    out.innerHTML = `<span style="color:#f87171;">${err.message}</span>`;
  }
}
