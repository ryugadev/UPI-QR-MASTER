/* UPI-CDK batch tab — one single-use CDK paired with one session JSON. */
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const state = {
    jobs: new Map(),
    order: [],
    importedSessions: [],
    activeJobId: null,
  };
  const configKeys = {
    jobTimeout: 'cdk.job_timeout',
  };
  let logRequestVersion = 0;

  const dom = {
    codeInput: $('cdk-code-input'),
    fileInput: $('cdk-file-input'),
    jsonInput: $('cdk-json-input'),
    jobTimeout: $('cdk-job-timeout'),
    importCount: $('cdk-import-count'),
    sessionCount: $('cdk-session-count'),
    btnRun: $('cdk-btn-run'),
    btnStopAll: $('cdk-btn-stop-all'),
    btnClearInput: $('cdk-btn-clear-input'),
    btnClearDone: $('cdk-btn-clear-done'),
    btnClearAll: $('cdk-btn-clear-all'),
    btnCopySuccess: $('cdk-btn-copy-success'),
    btnCopyError: $('cdk-btn-copy-error'),
    jobList: $('cdk-job-list'),
    jobSummary: $('cdk-job-summary'),
    logPane: $('cdk-log-pane'),
    logTarget: $('cdk-log-target'),
    successPane: $('cdk-success-pane'),
    errorPane: $('cdk-error-pane'),
  };

  if (!dom.btnRun) return;

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[char]));
  }

  function authToken() {
    return window.GptUi && window.GptUi.getAuthToken
      ? window.GptUi.getAuthToken()
      : '';
  }

  function api(path, options = {}) {
    const token = authToken();
    const headers = {
      'Content-Type': 'application/json',
      ...(token ? { 'X-API-Token': token } : {}),
      ...(options.headers || {}),
    };
    return fetch(path, { ...options, headers }).then(async (response) => {
      if (!response.ok) {
        const text = await response.text();
        throw new Error(`HTTP ${response.status}: ${text}`);
      }
      return response.json();
    });
  }

  function applyConfig(config) {
    if (typeof config?.job_timeout === 'number') {
      dom.jobTimeout.value = config.job_timeout;
    }
  }

  function hydrateConfigFromSettings() {
    if (!window.Settings) return;
    const jobTimeout = Number(Settings.get(configKeys.jobTimeout));
    if (Number.isFinite(jobTimeout) && jobTimeout >= 60 && jobTimeout <= 600) {
      dom.jobTimeout.value = jobTimeout;
    }
  }

  async function saveConfig(payload, key, value) {
    const config = await api('/api/cdk/config', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    applyConfig(config);
    await Settings.save(key, value, authToken());
  }

  function normalizePayload(value) {
    if (Array.isArray(value)) return value;
    if (value && typeof value === 'object' && Array.isArray(value.sessions)) {
      return value.sessions;
    }
    return [value];
  }

  function parseTextarea({ silent = false } = {}) {
    const raw = dom.jsonInput.value.trim();
    if (!raw) return [];
    try {
      return normalizePayload(JSON.parse(raw));
    } catch (error) {
      if (!silent) throw new Error(`JSON paste không hợp lệ: ${error.message}`);
      return [];
    }
  }

  function collectSessions() {
    return [...state.importedSessions, ...parseTextarea()];
  }

  function collectCdks() {
    return dom.codeInput.value
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => line && !line.startsWith('#'));
  }

  function updateInputCount() {
    const pasted = parseTextarea({ silent: true });
    const sessions = state.importedSessions.length + pasted.length;
    const cdks = collectCdks().length;
    const pairs = Math.min(cdks, sessions);
    dom.importCount.textContent = `${state.importedSessions.length} imported`;
    const extra = cdks === sessions ? '' : ` · dư ${Math.abs(cdks - sessions)} ${cdks > sessions ? 'CDK' : 'session'}`;
    dom.sessionCount.textContent = `${pairs} pair${pairs === 1 ? '' : 's'} ready · ${cdks} CDK / ${sessions} session${extra}`;
  }

  async function importFiles(files) {
    const imported = [];
    const errors = [];
    for (const file of files) {
      try {
        const value = JSON.parse(await file.text());
        imported.push(...normalizePayload(value));
      } catch (error) {
        errors.push(`${file.name}: ${error.message}`);
      }
    }
    state.importedSessions = imported;
    updateInputCount();
    if (errors.length) {
      await Dialog.alert({ message: `Một số file JSON lỗi:\n${errors.join('\n')}` });
    }
  }

  function fmtDuration(seconds) {
    if (seconds == null) return '';
    if (seconds < 60) return `${seconds.toFixed(1)}s`;
    return `${Math.floor(seconds / 60)}m${Math.floor(seconds % 60)}s`;
  }

  function icon(name) {
    return window.GptUi && window.GptUi.icon ? window.GptUi.icon(name) : name;
  }

  function renderJobs() {
    if (!state.order.length) {
      dom.jobList.innerHTML = '<div class="empty">Paste CDKs + session JSON, then click Extract QR + Link.</div>';
      dom.jobSummary.textContent = '0 total';
      renderOutputs();
      return;
    }

    const stats = { queued: 0, running: 0, success: 0, error: 0, cancelled: 0 };
    dom.jobList.innerHTML = state.order.map((id, index) => {
      const job = state.jobs.get(id);
      if (!job) return '';
      stats[job.status] = (stats[job.status] || 0) + 1;
      const actions = [];
      if (job.has_qr) {
        actions.push(`<button class="icon-btn icon-accent" data-action="qr" data-id="${esc(id)}" title="Xem QR">${icon('qr')}</button>`);
      }
      if (job.can_retry) {
        actions.push(`<button class="icon-btn" data-action="retry" data-id="${esc(id)}" title="Retry">${icon('retry')}</button>`);
      }
      actions.push(`<button class="icon-btn icon-danger" data-action="remove" data-id="${esc(id)}" title="Remove">${icon('remove')}</button>`);
      return `
        <div class="job ${state.activeJobId === id ? 'is-active' : ''}" data-id="${esc(id)}">
          <div class="job-index">${index + 1}</div>
          <div class="job-status status-${esc(job.status)}">${esc(job.status)}</div>
          <div class="job-main">
            <div class="job-email" title="${esc(job.email)}">${esc(job.email)}</div>
            <div class="job-meta">${job.has_qr ? '<span class="badge badge-success">QR + LINK</span>' : esc(job.error || '')}</div>
          </div>
          <div class="job-duration">${esc(fmtDuration(job.duration))}</div>
          <div class="job-actions">${actions.join('')}</div>
        </div>`;
    }).join('');

    dom.jobSummary.textContent = [
      `${state.order.length} total`,
      stats.running ? `${stats.running} running` : '',
      stats.queued ? `${stats.queued} queued` : '',
      stats.success ? `${stats.success} done` : '',
      stats.error ? `${stats.error} failed` : '',
    ].filter(Boolean).join(' · ');
    renderOutputs();
  }

  function renderOutputs() {
    const success = [];
    const errors = [];
    for (const id of state.order) {
      const job = state.jobs.get(id);
      if (!job) continue;
      if (job.status === 'success' && job.has_qr) success.push(`${job.email}|${job.payment_link || 'link_missing'}`);
      if (job.status === 'error') errors.push(`${job.email}  →  ${job.error || 'unknown'}`);
    }
    dom.successPane.textContent = success.length ? success.join('\n') : 'Format: email|payment_link';
    dom.errorPane.textContent = errors.length ? errors.join('\n') : 'No errors yet.';
  }

  function applySnapshot(jobs) {
    state.jobs.clear();
    state.order = [];
    for (const job of jobs || []) {
      state.jobs.set(job.id, job);
      state.order.push(job.id);
    }
    if (state.activeJobId && !state.jobs.has(state.activeJobId)) {
      state.activeJobId = null;
      renderLog(null);
    }
    renderJobs();
  }

  function applyJob(job) {
    const previous = state.jobs.get(job.id);
    if (!previous) state.order.push(job.id);
    state.jobs.set(job.id, job);
    renderJobs();
    if (state.activeJobId === job.id) renderLog(job.id);
    if (job.status === 'error' && (!previous || previous.status !== 'error')) {
      window.GptUi?.playErrorAlert?.();
    }
    if (job.status === 'success' && (!previous || previous.status !== 'success')) {
      window.GptUi?.playSuccessAlert?.();
    }
  }

  function removeJobFromState(jobId) {
    state.jobs.delete(jobId);
    state.order = state.order.filter((id) => id !== jobId);
    if (state.activeJobId === jobId) {
      state.activeJobId = null;
      renderLog(null);
      const modal = $('cdk-qr-modal');
      if (modal) modal.style.display = 'none';
    }
    renderJobs();
  }

  function renderLog(jobId) {
    const requestVersion = ++logRequestVersion;
    if (!jobId) {
      dom.logTarget.textContent = '-';
      dom.logPane.textContent = '';
      return;
    }
    const job = state.jobs.get(jobId);
    if (!job) return;
    dom.logTarget.textContent = job.email;
    api(`/api/cdk/jobs/${encodeURIComponent(jobId)}/log`).then((data) => {
      if (requestVersion !== logRequestVersion || state.activeJobId !== jobId) return;
      dom.logPane.textContent = (data.log || []).join('\n');
      dom.logPane.scrollTop = dom.logPane.scrollHeight;
    }).catch((error) => {
      if (requestVersion === logRequestVersion && state.activeJobId === jobId) {
        dom.logPane.textContent = `[error] ${error.message}`;
      }
    });
  }

  function qrUrl(jobId) {
    const token = authToken();
    return `/api/cdk/jobs/${encodeURIComponent(jobId)}/qr${token ? `?token=${encodeURIComponent(token)}` : ''}`;
  }

  function ensureQrModal() {
    let modal = $('cdk-qr-modal');
    if (modal) return modal;
    modal = document.createElement('div');
    modal.id = 'cdk-qr-modal';
    modal.className = 'modal cdk-qr-modal';
    modal.style.display = 'none';
    modal.innerHTML = `
      <div class="modal-content modal-content-md cdk-qr-modal-content">
        <header class="modal-head"><h3>UPI-CDK · QR + Payment Link</h3><button class="btn-icon" data-cdk-close>×</button></header>
        <div class="modal-body cdk-qr-modal-body">
          <img id="cdk-qr-modal-img" alt="CDK UPI QR" />
          <div class="cdk-qr-modal-meta">
            <div><span class="muted">Email:</span> <code id="cdk-qr-modal-email">-</code></div>
            <div><span class="muted">Payment link:</span> <a id="cdk-qr-modal-link" target="_blank" rel="noopener">-</a></div>
          </div>
        </div>
        <footer class="modal-foot">
          <button class="btn btn-ghost" data-cdk-copy>Copy QR</button>
          <button class="btn btn-primary" data-cdk-copy-link>Copy Link</button>
          <button class="btn btn-ghost" data-cdk-open>Open QR</button>
          <button class="btn btn-ghost" data-cdk-open-link>Open Link</button>
          <button class="btn btn-primary" data-cdk-close>Close</button>
        </footer>
      </div>`;
    document.body.appendChild(modal);
    modal.querySelectorAll('[data-cdk-close]').forEach((button) => button.addEventListener('click', () => {
      modal.style.display = 'none';
    }));
    modal.addEventListener('click', (event) => {
      if (event.target === modal) modal.style.display = 'none';
    });
    modal.querySelector('[data-cdk-open]').addEventListener('click', () => {
      if (state.activeJobId) window.open(qrUrl(state.activeJobId), '_blank', 'noopener');
    });
    modal.querySelector('[data-cdk-copy-link]').addEventListener('click', async () => {
      const job = state.jobs.get(state.activeJobId);
      if (!job?.payment_link) return;
      await window.GptUi.copyText(job.payment_link);
      window.GptUi?.toast?.('Đã copy payment link', { type: 'success' });
    });
    modal.querySelector('[data-cdk-open-link]').addEventListener('click', () => {
      const job = state.jobs.get(state.activeJobId);
      if (job?.payment_link) window.open(job.payment_link, '_blank', 'noopener');
    });
    modal.querySelector('[data-cdk-copy]').addEventListener('click', async () => {
      if (!state.activeJobId || !navigator.clipboard || !window.ClipboardItem) return;
      try {
        const token = authToken();
        const response = await fetch(`/api/cdk/jobs/${encodeURIComponent(state.activeJobId)}/qr`, {
          headers: token ? { 'X-API-Token': token } : {},
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        await navigator.clipboard.write([new ClipboardItem({ [blob.type || 'image/png']: blob })]);
        window.GptUi?.toast?.('Đã copy QR CDK', { type: 'success' });
      } catch (error) {
        await Dialog.alert({ message: `Copy QR lỗi: ${error.message}` });
      }
    });
    return modal;
  }

  function openQr(jobId) {
    const job = state.jobs.get(jobId);
    if (!job || !job.has_qr) return;
    state.activeJobId = jobId;
    const modal = ensureQrModal();
    modal.querySelector('#cdk-qr-modal-img').src = qrUrl(jobId);
    modal.querySelector('#cdk-qr-modal-email').textContent = job.email;
    const link = modal.querySelector('#cdk-qr-modal-link');
    link.textContent = job.payment_link || '-';
    link.href = job.payment_link || '#';
    modal.style.display = 'flex';
    renderJobs();
    renderLog(jobId);
  }

  dom.fileInput.addEventListener('change', () => importFiles(Array.from(dom.fileInput.files || [])));
  dom.jsonInput.addEventListener('input', updateInputCount);
  dom.codeInput.addEventListener('input', updateInputCount);
  dom.jobTimeout.addEventListener('change', async () => {
    const value = Number(dom.jobTimeout.value);
    if (!Number.isInteger(value) || value < 60 || value > 600) {
      await Dialog.alert({ message: 'Timeout phải trong khoảng 60–600 giây.' });
      hydrateConfigFromSettings();
      return;
    }
    try {
      await saveConfig({ job_timeout: value }, configKeys.jobTimeout, value);
    } catch (error) {
      await Dialog.alert({ message: `Lưu timeout lỗi: ${error.message}` });
    }
  });

  dom.btnRun.addEventListener('click', async () => {
    const cdks = collectCdks();
    if (!cdks.length) { await Dialog.alert({ message: 'Paste ít nhất một CDK.' }); return; }
    if (new Set(cdks.map((value) => value.toLowerCase())).size !== cdks.length) {
      await Dialog.alert({ message: 'CDK bị trùng. Mỗi CDK chỉ có một lượt sử dụng.' }); return;
    }
    let sessions;
    try { sessions = collectSessions(); } catch (error) {
      await Dialog.alert({ message: error.message }); return;
    }
    if (!sessions.length) { await Dialog.alert({ message: 'Import hoặc paste session JSON trước.' }); return; }
    const pairCount = Math.min(cdks.length, sessions.length);
    if (pairCount > 50) { await Dialog.alert({ message: 'Tối đa 50 cặp CDK/session mỗi batch.' }); return; }
    dom.btnRun.disabled = true;
    try {
      const result = await api('/api/cdk/jobs', {
        method: 'POST',
        body: JSON.stringify({
          cdks,
          sessions,
        }),
      });
      for (const job of result.jobs || []) applyJob(job);
      const extra = Math.abs(cdks.length - sessions.length);
      window.GptUi?.toast?.(
        `Đã chạy ${pairCount} cặp song song${extra ? ` · bỏ ${extra} đầu vào dư` : ''}`,
        { type: extra ? 'warn' : 'success' },
      );
    } catch (error) {
      await Dialog.alert({ message: `Start CDK lỗi: ${error.message}` });
    } finally {
      dom.btnRun.disabled = false;
    }
  });

  dom.btnStopAll.addEventListener('click', async () => {
    if (!(await Dialog.confirm({ message: 'Stop toàn bộ CDK jobs?' }))) return;
    api('/api/cdk/jobs/stop-all', { method: 'POST' }).catch((error) => Dialog.alert({ message: error.message }));
  });
  dom.btnClearDone.addEventListener('click', () => api('/api/cdk/jobs/clear-finished', { method: 'POST' })
    .catch((error) => Dialog.alert({ message: error.message })));
  dom.btnClearAll.addEventListener('click', async () => {
    if (!(await Dialog.confirm({ message: 'Xoá toàn bộ CDK jobs?', danger: true }))) return;
    api('/api/cdk/jobs/clear-all', { method: 'POST' }).catch((error) => Dialog.alert({ message: error.message }));
  });
  dom.btnClearInput.addEventListener('click', () => {
    dom.codeInput.value = '';
    dom.jsonInput.value = '';
    dom.fileInput.value = '';
    state.importedSessions = [];
    updateInputCount();
  });
  dom.btnCopySuccess.addEventListener('click', () => window.GptUi.copyText(dom.successPane.textContent));
  dom.btnCopyError.addEventListener('click', () => window.GptUi.copyText(dom.errorPane.textContent));

  dom.jobList.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-action]');
    if (button) {
      const id = button.dataset.id;
      if (button.dataset.action === 'qr') openQr(id);
      if (button.dataset.action === 'retry') api(`/api/cdk/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' })
        .catch((error) => Dialog.alert({ message: error.message }));
      if (button.dataset.action === 'remove') {
        try {
          await api(`/api/cdk/jobs/${encodeURIComponent(id)}`, { method: 'DELETE' });
          removeJobFromState(id);
        } catch (error) {
          await Dialog.alert({ message: error.message });
        }
      }
      return;
    }
    const row = event.target.closest('.job[data-id]');
    if (row) {
      state.activeJobId = row.dataset.id;
      renderJobs();
      renderLog(state.activeJobId);
    }
  });

  window.SseBus.on('cdk', (data) => {
    if (data.type === 'snapshot') {
      applyConfig(data);
      applySnapshot(data.jobs || []);
    } else if (data.type === 'job') {
      applyJob(data.job);
    } else if (data.type === 'remove') {
      removeJobFromState(data.job_id);
    } else if (data.type === 'clear_finished' || data.type === 'clear_all') {
      api('/api/cdk/jobs').then((result) => applySnapshot(result.jobs || [])).catch(() => {});
    } else if (data.type === 'log' && state.activeJobId === data.job_id) {
      dom.logPane.textContent += `${dom.logPane.textContent ? '\n' : ''}${data.line}`;
      dom.logPane.scrollTop = dom.logPane.scrollHeight;
    }
  });

  hydrateConfigFromSettings();
  document.addEventListener('gpt:tab', hydrateConfigFromSettings);
  updateInputCount();
  api('/api/cdk/jobs').then((result) => applySnapshot(result.jobs || [])).catch(() => {});
  api('/api/cdk/config').then(applyConfig).catch(() => {});
})();
