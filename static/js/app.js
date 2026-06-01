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
  const pdfs = Array.from(files).filter(f => f.name.endsWith('.pdf'));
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

let fileIdMap = {};  // file_id -> filename
let fileIds = [];    // ordered array of file_ids from /upload response
let pollingInterval = null;

btnProcess.addEventListener('click', async () => {
  showScreen('processing');
  progressList.innerHTML = '';

  await fetch('/reset', { method: 'POST' });

  const formData = new FormData();
  selectedFiles.forEach(f => formData.append('files', f));

  const uploadResp = await fetch('/upload', { method: 'POST', body: formData });
  const { file_ids } = await uploadResp.json();

  fileIds = file_ids;  // store ordered array

  selectedFiles.forEach((f, i) => {
    fileIdMap[file_ids[i]] = f.name;
    const li = document.createElement('li');
    li.id = `progress-${file_ids[i]}`;
    li.innerHTML = `<span>${f.name}</span><span class="status-badge status-pending" id="badge-${file_ids[i]}">Pending</span>`;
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

const DISPLAY_FIELDS = [
  { key: 'partner_name',   label: 'Partner Name' },
  { key: 'partnership_name', label: 'Partnership' },
  { key: 'tax_year',       label: 'Year' },
  { key: 'box_1',          label: 'Box 1' },
  { key: 'box_5',          label: 'Box 5' },
  { key: 'box_9a',         label: 'Box 9a' },
  { key: 'box_12',         label: 'Box 12' },
  { key: 'box_20',         label: 'Box 20' },
  { key: 'capital_ending', label: 'Capital End' },
];

function getFieldValue(result, key) {
  if (['partner_name', 'partnership_name', 'tax_year'].includes(key)) {
    return { value: result[key] || '', confidence: 'high' };
  }
  const fv = result.fields[key];
  if (!fv) return { value: '—', confidence: 'not_found' };
  if (Array.isArray(fv)) {
    return { value: fv.map(mc => `${mc.code}=${mc.value}`).join('; ') || '—', confidence: 'high' };
  }
  return { value: fv.value || '—', confidence: fv.confidence };
}

async function renderPreview() {
  const resp = await fetch('/preview');
  previewData = await resp.json();

  const visibleFields = DISPLAY_FIELDS.filter(f => {
    const cb = document.querySelector(`.col-toggle[data-col="${f.key}"]`);
    return !cb || cb.checked;
  });

  let html = '<table><thead><tr>';
  visibleFields.forEach(f => { html += `<th>${f.label}</th>`; });
  html += '</tr></thead><tbody>';

  previewData.forEach((result, rIdx) => {
    html += '<tr>';
    visibleFields.forEach(f => {
      const { value, confidence } = getFieldValue(result, f.key);
      const cls = confidence === 'not_found' ? 'not-found' : confidence === 'low' ? 'amber' : '';
      const editable = !['partner_name','partnership_name','tax_year'].includes(f.key)
        ? 'contenteditable="true"' : '';
      html += `<td class="${cls}" ${editable} data-rid="${rIdx}" data-key="${f.key}">${value}</td>`;
    });
    html += '</tr>';
  });

  html += '</tbody></table>';
  tableContainer.innerHTML = html;

  // Inline edit handler
  tableContainer.querySelectorAll('td[contenteditable="true"]').forEach(cell => {
    cell.addEventListener('blur', async () => {
      const rIdx = parseInt(cell.dataset.rid);
      const key = cell.dataset.key;
      const value = cell.textContent.trim();
      const result = previewData[rIdx];
      const fileId = Object.keys(fileIdMap).find(id => fileIdMap[id] === result.source_file)
        || fileIds[rIdx];

      await fetch('/edit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_id: fileId, field_key: key, value }),
      });

      // Update in-memory state so re-renders reflect the edit
      if (previewData[rIdx] && previewData[rIdx].fields[key]) {
        const fv = previewData[rIdx].fields[key];
        if (typeof fv === 'object' && !Array.isArray(fv)) {
          fv.value = value;
          fv.corrected = true;
        }
      }

      cell.classList.remove('amber', 'not-found');
      cell.style.background = '#d1fae5';
    });
  });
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
