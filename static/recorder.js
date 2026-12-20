/* 家訪錄音（瀏覽器 MediaRecorder API）
   流程：勾選同意 → 開始／暫停／結束 → 預聽 → 用 fetch 上傳（帶 CSRF 標頭）。
   注意：瀏覽器只在 https 或 localhost 允許使用麥克風；用 DevTunnel 連線時是 https，可以錄音。 */
(() => {
  const $ = (id) => document.getElementById(id);
  const form = $("rec-form");
  if (!form) return;

  const btnStart = $("btn-start"), btnPause = $("btn-pause"), btnStop = $("btn-stop"), btnUpload = $("btn-upload");
  const hint = $("rec-hint"), timeEl = $("rec-time"), preview = $("preview"), msg = $("upload-msg");
  const canvas = $("level"), ctx2d = canvas.getContext("2d");

  let recorder = null, chunks = [], blob = null, stream = null, audioCtx = null, analyser = null;
  let elapsed = 0, timer = null, rafId = null;

  // 錄音預設關閉：案主、家屬都勾同意，也寫了誰同意，錄音區才打開
  const parties = [...form.querySelectorAll("[data-party]")];
  const consentOk = () => $("informed").checked && parties.every((p) => p.checked) && $("consent_by").value.trim() !== "";
  const recArea = $("rec-area");
  const supported = !!(navigator.mediaDevices && window.MediaRecorder);

  function refresh() {
    const recording = recorder && recorder.state !== "inactive";
    btnStart.disabled = !consentOk() || recording || !supported;
    btnUpload.disabled = !consentOk() || !blob || recording;
    if (!supported) hint.textContent = "這個瀏覽器不能錄音（或不是 https 連線），請用下方的「上傳錄音檔」。";
    else if (!consentOk() && !recording) hint.textContent = "案主與家屬都同意、勾選上面三項後，才能開始錄音。";
    else if (!recording && !blob) hint.textContent = "可以開始錄音了。案家要求停止時請立即結束。";
    if (recArea) {
      const off = !consentOk() && !recording;
      recArea.classList.toggle("rec-off", off);
      recArea.setAttribute("aria-disabled", off ? "true" : "false");
    }
  }
  ["informed", "consent_by"].forEach((id) => $(id).addEventListener("input", refresh));
  [$("informed"), ...parties].forEach((el) => el.addEventListener("change", refresh));

  const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

  // 音量條：讓關訪員看得到麥克風有收到聲音
  function drawLevel() {
    const data = new Uint8Array(analyser.frequencyBinCount);
    analyser.getByteFrequencyData(data);
    ctx2d.clearRect(0, 0, canvas.width, canvas.height);
    const bars = 40, w = canvas.width / bars;
    ctx2d.fillStyle = recorder && recorder.state === "paused" ? "#d4d2cd" : "#1a1a19";
    for (let i = 0; i < bars; i++) {
      const v = data[Math.floor((i / bars) * data.length * 0.6)] / 255;
      const h = Math.max(3, v * canvas.height);
      ctx2d.fillRect(i * w + 2, (canvas.height - h) / 2, w - 4, h);
    }
    rafId = requestAnimationFrame(drawLevel);
  }

  function pickType() {
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
    return types.find((t) => MediaRecorder.isTypeSupported(t)) || "";
  }

  btnStart.addEventListener("click", async () => {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      hint.textContent = "沒有取得麥克風權限。請在瀏覽器網址列允許使用麥克風，或改用上傳錄音檔。";
      return;
    }
    const type = pickType();
    recorder = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 32000 } : undefined);
    chunks = []; blob = null; elapsed = 0;
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = () => {
      blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      preview.src = URL.createObjectURL(blob);
      preview.classList.remove("is-hidden");
      stream.getTracks().forEach((t) => t.stop());
      cancelAnimationFrame(rafId);
      if (audioCtx) audioCtx.close();
      hint.textContent = `錄好了，共 ${fmt(elapsed)}。可以先聽一下，再按「上傳錄音」。`;
      refresh();
    };
    recorder.start(1000); // 每秒切一段，錄到一半瀏覽器當掉也不會全部遺失
    audioCtx = new AudioContext();
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 256;
    audioCtx.createMediaStreamSource(stream).connect(analyser);
    drawLevel();
    timer = setInterval(() => { if (recorder.state === "recording") timeEl.textContent = fmt(++elapsed); }, 1000);
    document.getElementById("recorder").classList.add("is-recording");
    btnPause.disabled = false; btnStop.disabled = false;
    hint.textContent = "錄音中。案家要求停止時，請立刻按「結束」。";
    refresh();
  });

  btnPause.addEventListener("click", () => {
    if (recorder.state === "recording") { recorder.pause(); btnPause.textContent = "繼續"; hint.textContent = "已暫停。"; }
    else { recorder.resume(); btnPause.textContent = "暫停"; hint.textContent = "錄音中。"; }
    document.getElementById("recorder").classList.toggle("is-recording", recorder.state === "recording");
  });

  btnStop.addEventListener("click", () => {
    clearInterval(timer);
    recorder.stop();
    document.getElementById("recorder").classList.remove("is-recording");
    btnPause.disabled = true; btnStop.disabled = true; btnPause.textContent = "暫停";
  });

  // 備援：上傳手機錄音 App 錄好的檔案
  $("file-input").addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (!f) return;
    blob = f; elapsed = 0;
    preview.src = URL.createObjectURL(f);
    preview.classList.remove("is-hidden");
    preview.onloadedmetadata = () => { if (isFinite(preview.duration)) elapsed = Math.round(preview.duration); };
    hint.textContent = `已選擇 ${f.name}。`;
    refresh();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!blob || !consentOk()) return;
    const data = new FormData(form);
    const ext = (blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm");
    data.append("audio", blob, blob.name || `visit.${ext}`);
    data.append("duration", String(elapsed));
    btnUpload.disabled = true; btnUpload.textContent = "上傳中";
    msg.textContent = "";
    try {
      const res = await fetch(form.dataset.upload, { method: "POST", body: data, headers: { "X-CSRFToken": csrfToken() } });
      const out = await res.json().catch(() => ({}));
      if (!res.ok || !out.ok) throw new Error(out.error || "上傳沒有成功");
      location.href = out.url;
    } catch (err) {
      msg.textContent = err.message + "。錄音還在這個頁面，可以再按一次上傳。";
      btnUpload.textContent = "上傳錄音";
      refresh();
    }
  });

  // 錄到一半要離開頁面時提醒
  window.addEventListener("beforeunload", (e) => {
    if ((recorder && recorder.state !== "inactive") || (blob && btnUpload.textContent !== "上傳中")) e.preventDefault();
  });

  refresh();
})();
