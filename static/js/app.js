const screens = {
  upload:     document.getElementById('screen-upload'),
  processing: document.getElementById('screen-processing'),
  preview:    document.getElementById('screen-preview'),
  export:     document.getElementById('screen-export'),
};

function showScreen(name) {
  Object.values(screens).forEach(s => s.classList.remove('active'));
  screens[name].classList.add('active');
}

// PDF text and filenames are data: escape them before they go into innerHTML.
const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, c => HTML_ESCAPES[c]);
}

// ── Upload Screen ──────────────────────────────────────────────
const dropZone   = document.getElementById('drop-zone');
const fileInput  = document.getElementById('file-input');
const folderInput = document.getElementById('folder-input');
const fileList   = document.getElementById('file-list');
const btnProcess = document.getElementById('btn-process');

let selectedFiles = [];

function renderFileList() {
  fileList.innerHTML = '';
  selectedFiles.forEach(f => {
    const li = document.createElement('li');
    li.textContent = f.name;
    fileList.appendChild(li);
  });
  btnProcess.disabled = selectedFiles.length === 0;
}

function addFiles(files) {
  const pdfs = Array.from(files).filter(f => f.name.toLowerCase().endsWith('.pdf'));
  selectedFiles = [...selectedFiles, ...pdfs];
  renderFileList();
}

fileInput.addEventListener('change', e => addFiles(e.target.files));
folderInput.addEventListener('change', e => addFiles(e.target.files));

dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('drag-over');
  addFiles(e.dataTransfer.files);
});

// ── Processing Screen ──────────────────────────────────────────
const progressList = document.getElementById('progress-list');
const btnToPreview = document.getElementById('btn-to-preview');

let fileIdMap = {};  // file_id -> filename (used for the processing progress list)
let pollingInterval = null;

btnProcess.addEventListener('click', async () => {
  showScreen('processing');
  progressList.innerHTML = '';

  await fetch('/reset', { method: 'POST' });

  const formData = new FormData();
  selectedFiles.forEach(f => formData.append('files', f));

  const uploadResp = await fetch('/upload', { method: 'POST', body: formData });
  const { file_ids } = await uploadResp.json();

  selectedFiles.forEach((f, i) => {
    fileIdMap[file_ids[i]] = f.name;
    const li = document.createElement('li');
    li.id = `progress-${file_ids[i]}`;
    li.innerHTML = `<span>${escapeHtml(f.name)}</span><span class="status-badge status-pending" id="badge-${file_ids[i]}">Pending</span>`;
    progressList.appendChild(li);
  });

  await fetch('/extract', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ file_ids }),
  });

  pollingInterval = setInterval(async () => {
    const statusResp = await fetch('/status');
    const statuses = await statusResp.json();

    let allDone = true;
    for (const [fid, status] of Object.entries(statuses)) {
      const badge = document.getElementById(`badge-${fid}`);
      if (badge) {
        badge.textContent = status.charAt(0).toUpperCase() + status.slice(1);
        badge.className = `status-badge status-${status}`;
      }
      if (status === 'pending' || status === 'extracting') allDone = false;
    }

    if (allDone && Object.keys(statuses).length > 0) {
      clearInterval(pollingInterval);
      btnToPreview.disabled = false;
    }
  }, 1000);
});

btnToPreview.addEventListener('click', async () => {
  await renderPreview();
  showScreen('preview');
});

// ── Preview Screen ─────────────────────────────────────────────
const tableContainer = document.getElementById('table-container');
const btnToExport    = document.getElementById('btn-to-export');

let previewData = [];

// Shown for a blank value. It is only a placeholder and is never saved.
const BLANK = '—';

// Sourced from FIELD_MAP (server-rendered into window.FIELD_OPTIONS) so the
// preview table and the field-filter checkboxes never drift out of sync with
// what the extractor actually produces.
const DISPLAY_FIELDS = (window.FIELD_OPTIONS || []).map(f => ({ key: f.key, label: f.label }));

function getFieldValue(result, key) {
  if (['partner_name', 'partnership_name', 'tax_year'].includes(key)) {
    return { value: result[key] || '', confidence: 'high' };
  }
  const fv = result.fields[key];
  if (!fv) return { value: '—', confidence: 'not_found' };
  // A value corrected by hand is no longer flagged: no amber, no low label.
  if (!Array.isArray(fv) && fv.corrected) {
    return { value: fv.value || '—', confidence: 'corrected' };
  }
  if (Array.isArray(fv)) {
    const confidence = fv.length === 0 ? 'high'
      : fv.every(mc => mc.corrected) ? 'corrected'
      : fv.some(mc => mc.confidence === 'low') ? 'low'
      : fv.some(mc => mc.confidence === 'not_calibrated') ? 'not_calibrated' : 'high';
    return { value: fv.map(mc => `${mc.code}=${mc.value}`).join('; ') || '—', confidence };
  }
  return { value: fv.value || '—', confidence: fv.confidence };
}

// Without a calibration file nothing was position-checked: the server labels
// values "not_calibrated", and the banner says so in plain words.
const CONFIDENCE_TITLES = {
  not_calibrated: 'Not calibrated: no calibration file, value not position-checked',
  low: 'Low confidence: check against the PDF',
  not_found: 'Not found on the PDF',
  corrected: 'Corrected by hand',
};

function renderCalibrationBanner() {
  const banner = document.getElementById('calibration-banner');
  if (banner) banner.hidden = !previewData.some(r => r.calibrated === false);
}

async function renderPreview() {
  const resp = await fetch('/preview');
  previewData = await resp.json();
  renderCalibrationBanner();

  const visibleFields = DISPLAY_FIELDS.filter(f => {
    const cb = document.querySelector(`.col-toggle[data-col="${f.key}"]`);
    return !cb || cb.checked;
  });

  let html = '<table><thead><tr>';
  visibleFields.forEach(f => { html += `<th>${escapeHtml(f.label)}</th>`; });
  html += '</tr></thead><tbody>';

  previewData.forEach((result, rIdx) => {
    html += '<tr>';
    visibleFields.forEach(f => {
      const { value, confidence } = getFieldValue(result, f.key);
      const cls = confidence === 'not_found' ? 'not-found' : confidence === 'low' ? 'amber' : '';
      const editable = !['partner_name','partnership_name','tax_year'].includes(f.key)
        ? 'contenteditable="true"' : '';
      const title = CONFIDENCE_TITLES[confidence] ? `title="${CONFIDENCE_TITLES[confidence]}"` : '';
      html += `<td class="${cls}" ${editable} ${title} data-rid="${rIdx}" data-key="${f.key}">${escapeHtml(value)}</td>`;
    });
    html += '</tr>';
  });

  html += '</tbody></table>';
  tableContainer.innerHTML = html;
  renderWarnings();

  // Inline edit handler
  tableContainer.querySelectorAll('td[contenteditable="true"]').forEach(cell => {
    const shown = cell.textContent.trim();
    cell.addEventListener('blur', async () => {
      const rIdx = parseInt(cell.dataset.rid);
      const key = cell.dataset.key;
      const text = cell.textContent.trim();
      const result = previewData[rIdx];
      const fileId = result.file_id;

      // Clicking away without a change is not a correction: saving it would
      // clear the field's warning although nobody checked the value.
      if (text === shown || text === BLANK || (text === '' && shown === BLANK)) {
        cell.textContent = shown;
        return;
      }

      let accepted = true;
      if (Array.isArray(result.fields[key])) {
        // Multi-code cell: text must be "CODE=value; CODE=value; …" — one /edit per code.
        const pairs = text ? text.split(';').map(s => s.trim()).filter(Boolean) : [];
        const edits = [];
        for (const pair of pairs) {
          const eq = pair.indexOf('=');
          if (eq <= 0) { accepted = false; break; }  // unparseable — reject, don't guess
          edits.push({ code: pair.slice(0, eq).trim().toUpperCase(), value: pair.slice(eq + 1).trim() });
        }
        if (edits.some(e => e.value === BLANK)) {
          cell.textContent = shown;
          return;
        }
        if (accepted) {
          // Send only the codes that changed, so the others are not marked as checked.
          const changed = edits.filter(e =>
            !result.fields[key].some(mc => mc.code === e.code && mc.value === e.value));
          for (const { code, value } of changed) {
            const resp = await fetch('/edit', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ file_id: fileId, field_key: key, code, value }),
            });
            if (!resp.ok) { accepted = false; break; }
          }
        }
      } else {
        const resp = await fetch('/edit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ file_id: fileId, field_key: key, value: text }),
        });
        accepted = resp.ok;
      }

      // Re-render from the server so the table shows exactly what /preview holds —
      // a rejected edit visibly reverts instead of turning green.
      await renderPreview();
      const freshCell = tableContainer.querySelector(`td[data-rid="${rIdx}"][data-key="${key}"]`);
      if (freshCell) freshCell.style.background = accepted ? '#d1fae5' : '#fecaca';
    });
  });
}

// Extraction warnings (for example an unreadable Item G checkbox) are listed
// under the table so a reviewer sees them before exporting. textContent keeps
// PDF-derived text from being interpreted as HTML.
function renderWarnings() {
  const panel = document.getElementById('warnings-panel');
  const list = document.getElementById('warnings-list');
  if (!panel || !list) return;
  list.innerHTML = '';
  previewData.forEach(result => {
    const who = result.partner_name
      || (result.source_file || '').split(/[\\/]/).pop()
      || 'Unknown file';
    (result.warnings || []).forEach(w => {
      const li = document.createElement('li');
      li.textContent = `${who}: ${w}`;
      list.appendChild(li);
    });
  });
  panel.hidden = list.children.length === 0;
}

document.querySelectorAll('.col-toggle').forEach(cb => {
  cb.addEventListener('change', () => renderPreview());
});

btnToExport.addEventListener('click', () => showScreen('export'));

// ── Export Screen ──────────────────────────────────────────────
document.getElementById('btn-start-over').addEventListener('click', async () => {
  await fetch('/reset', { method: 'POST' });
  selectedFiles = [];
  fileIdMap = {};
  previewData = [];
  progressList.innerHTML = '';
  fileList.innerHTML = '';
  btnProcess.disabled = true;
  btnToPreview.disabled = true;
  showScreen('upload');
});
