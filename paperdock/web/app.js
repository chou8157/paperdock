import {setup, stem, cleanStem} from './tools.js';
import {zip} from './archive.js';

const $ = id => document.getElementById(id);
const show = (id, visible) => { $(id).hidden = !visible; };
const text = (id, value) => { $(id).textContent = value; };
const pressed = (id, value) => $(id).setAttribute('aria-pressed', String(value));
const states = {running: '正在扫描', queued: '等待扫描', done: '扫描完成', error: '未能扫描'};
const dimensions = size => size ? size.join(' × ') + ' px' : '';
const percent = number => Math.round(number * 1000) / 10 + '%';
const enhancementNames = ['关闭增强', '轻度增强', '标准增强', '较强增强', '强力增强'];
const defaultEnhancementLevel = 2;
if (!navigator.platform.startsWith('Mac')) document.querySelector('kbd').textContent = 'Ctrl V';
const demo = {name: '结业证书.jpg', outputName: '结业证书-扫描', original: '/certificate.jpg', result: '/sample.jpg', jpg: '/sample.jpg', pdf: '/sample.pdf', state: 'done'};
let selected = demo;
let items = [];
let working = false, packing = false, compare = false;
let toastTimer;
function notify(message) {
  clearTimeout(toastTimer);
  text('toast', message);
  show('toast', true);
  toastTimer = setTimeout(() => show('toast', false), 4300);
}
function setImage(id, url) {
  const img = $(id);
  if (!url) img.removeAttribute('src');
  else if (img.getAttribute('src') !== url) img.src = url;
}
function changeView(slide) {
  compare = slide;
  $('stage').classList.toggle('compare', slide);
  show('wipe', slide);
  pressed('side', !slide);
  pressed('slider', slide);
  $('showScan').tabIndex = $('showOriginal').tabIndex = slide ? -1 : 0;
  $('range').value = 50;
  $('stage').style.setProperty('--position', '50%');
}
$('side').onclick = () => changeView(false);
$('slider').onclick = () => changeView(true);
$('range').oninput = () => $('stage').style.setProperty('--position', $('range').value + '%');

function previewMat(mat) {
  for (const button of $('mats').children) {
    button.setAttribute('aria-pressed', String(mat === button.dataset.mat));
  }
  for (const id of ['showScan','surface']) {
    if (mat) $(id).dataset.mat = mat;
    else delete $(id).dataset.mat;
  }
}
for (const button of $('mats').children) {
  button.onclick = () => { selected.mat = button.dataset.mat; previewMat(selected.mat); };
}

function render() {
  const {name, original, result, state, report, error} = selected;
  const currentLevel = selected.activeLevel ?? report?.enhancement_level ?? defaultEnhancementLevel;
  const done = state === 'done', ready = done && !!report;
  text('filename', selected.outputName);
  $('filename').title = `${selected.outputName}（原图：${name}）`;
  show('sampleTag', selected === demo);
  show('tryCard', selected === demo);
  show('scanSetting', selected !== demo);
  $('enhancementLevel').disabled = $('applyEnhancement').disabled = state === 'running';
  show('sendPack', selected !== demo && done);
  show('sendCompress', selected !== demo && done);
  $('sendPack').title = '将这份 PDF 加入打包清单';
  show('hint', selected === demo);
  text('inSize', dimensions(report?.source_size));
  text('outSize', dimensions(report?.output_size));
  setImage('original', original);
  setImage('result', result);
  const transparent = done && !!selected.png;
  show('mats', transparent);
  previewMat(transparent ? selected.mat || 'grid' : null);
  show('savePng', transparent);
  $('savePdf').classList.toggle('primary', !transparent);
  show('showScan', done);
  show('pending', !done);
  if (!done && compare) changeView(false);
  $('slider').disabled = !done;
  $('expandButton').disabled = !done;
  text('pendingTitle', states[state]);
  text('reason', error || (state === 'running' ? '正在本机识别纸张并增强画面…' : '前面的照片完成后将自动开始'));
  $('pending').querySelector('i').hidden = state === 'error';
  show('retry', state === 'error');
  const fallback = ready && report.checks.safe_fallback;
  text('stateText', fallback ? '未确认外缘，已保留全图' : transparent ? `已处理 ${report.geometry.rounded_corners_cleaned} 个圆角` : states[state]);
  $('status').dataset.state = fallback ? 'warning' : state;
  $('status').querySelector('use').setAttribute('href', fallback ? '#warn' : done ? '#check' : error ? '#warn' : '#scan');
  show('scoreLine', ready);
  show('reportButton', ready);
  text('score', ready ? percent(report.confidence) : '');
  $('enhancementLevel').value = currentLevel;
  $('enhancementValue').textContent = report?.enhancement_name || enhancementNames[currentLevel];
  if (selected !== demo) {
    const cached = selected.variants.has(currentLevel);
    $('applyEnhancement').textContent = cached ? '重新生成当前档位' : '生成当前档位';
    $('applyEnhancement').title = cached ? '忽略当前缓存，重新处理这张图片' : '生成当前图片的当前增强档位';
  }
  show('warning', !!report?.warnings.length);
  text('warningText', report?.warnings[0] || '');
  $('saveImage').disabled = $('savePdf').disabled = !done;
  $('renameScan').disabled = !done;
  renderQueue();
}

function renderQueue() {
  show('queue', items.length > 0);
  show('list', items.length > 1);
  $('zipAll').parentElement.hidden = items.length < 2;
  const completed = items.filter(item => item.state === 'done').length;
  const failed = items.filter(item => item.state === 'error').length;
  const pending = items.length - completed - failed;
  text('count', `共 ${items.length} 张`);
  text('progress', `完成 ${completed} 张${failed ? `，失败 ${failed} 张` : ''}${pending ? `，剩余 ${pending} 张` : ''}`);
  $('renameScanZip').disabled = $('zipAll').disabled = packing || !completed || pending > 0;
  show('sendBatch', items.length > 1);
  $('sendBatch').disabled = !completed || pending > 0;
  $('clear').disabled = packing;
  for (const item of items) {
    item.tab.setAttribute('aria-pressed', String(selected === item));
    item.tab.dataset.state = item.state;
    item.tab.querySelector('span').textContent = item.outputName;
    item.tab.title = `${item.outputName}（原图：${item.name}） · ${states[item.state]}`;
  }
}
function choose(item) {
  selected = item;
  render();
  item.tab?.scrollIntoView({block: 'nearest', inline: 'nearest'});
}
function makeItem(file) {
  const original = URL.createObjectURL(file);
  const tab = document.createElement('button');
  const outputName = cleanStem(file.name, '扫描件', 62).replace(/-扫描$/, '') + '-扫描';
  const item = {file, name: file.name, outputName, original, activeLevel: defaultEnhancementLevel, variants: new Map(), state: 'queued', tab};
  const img = new Image();
  img.alt = '';
  img.loading = 'lazy';
  img.src = original;
  tab.append(img, document.createElement('span'), document.createElement('i'));
  tab.onclick = () => choose(item);
  $('list').append(tab);
  return item;
}

function releaseVariant(variant) {
  if (variant?.result) URL.revokeObjectURL(variant.result);
}
function activateVariant(item, level) {
  const variant = item.variants.get(level);
  if (!variant) return false;
  item.activeLevel = level;
  item.report = variant.report;
  item.jpg = variant.jpg;
  item.pdf = variant.pdf;
  item.png = variant.png;
  item.result = variant.result;
  item.error = '';
  item.state = 'done';
  return true;
}
function clearActiveVariant(item) {
  delete item.report;
  delete item.jpg;
  delete item.pdf;
  delete item.png;
  delete item.result;
}
async function generateVariant(item, level = item.activeLevel ?? defaultEnhancementLevel, force = false) {
  if (item === demo) return;
  item.activeLevel = level;
  const cached = item.variants.get(level);
  if (cached && !force) {
    activateVariant(item, level);
    if (selected === item) render(); else renderQueue();
    return;
  }
  item.controller?.abort();
  item.state = 'running';
  item.error = '';
  item.controller = new AbortController();
  if (selected === item) render(); else renderQueue();
  const controller = item.controller;
  try {
    const response = await fetch('/scan', {
      method: 'POST', headers: {'X-Local-Scan': '1', 'Content-Type': 'application/octet-stream', 'X-Enhancement-Level': String(level)},
      body: item.file, signal: controller.signal,
    });
    if (!response.ok) throw new Error((await response.text()) || '本机扫描服务没有响应，请重新打开扫描预览。');
    const data = await response.formData();
    if (controller.signal.aborted) return;
    const report = JSON.parse(data.get('report'));
    if (report.engine !== 'portable') throw new Error('引擎不匹配，请重新运行PaperDock 启动器。');
    const jpg = data.get('jpg'), pdf = data.get('pdf'), png = data.get('png');
    if (!jpg || !pdf || Boolean(png) !== Boolean(report.checks.transparent_corners)) {
      throw new Error('扫描结果传输不完整，请重新扫描。');
    }
    const variant = {report, jpg, pdf, png, result:URL.createObjectURL(png || jpg)};
    releaseVariant(item.variants.get(level));
    item.variants.set(level, variant);
    if (item.activeLevel === level) activateVariant(item, level);
    else if (!activateVariant(item, item.activeLevel)) {
      item.state = 'queued';
      clearActiveVariant(item);
    }
  } catch (err) {
    if (controller.signal.aborted) return;
    item.state = 'error';
    item.error = err instanceof TypeError ? '无法连接本机服务，请重新打开PaperDock 启动器。' : err.message;
  } finally {
    if (item.controller === controller) delete item.controller;
  }
  if (selected === item) render(); else renderQueue();
}
async function runQueue() {
  if (working) return;
  working = true;
  try {
    let next;
    while ((next = items.find(item => item.state === 'queued'))) await generateVariant(next);
  } finally {
    working = false;
    renderQueue();
  }
}
function addFiles(files) {
  const valid = files.filter(file => /\.(jpe?g|png)$/i.test(file.name) && !file.name.startsWith('._') && file.size && file.size <= 50*1024*1024);
  if (!valid.length) return notify('请选择有效的 JPG 或 PNG 照片，单张不超过 50 MB。');
  if (valid.length !== files.length) notify(`已跳过 ${files.length - valid.length} 个不支持或过大的文件。`);
  const added = valid.map(makeItem);
  items = items.concat(added);
  choose(added[0]);
  runQueue();
}
function selectEnhancement(level) {
  if (selected === demo) return;
  selected.activeLevel = level;
  selected.error = '';
  if (selected.variants.has(level)) {
    selected.controller?.abort();
    activateVariant(selected, level);
    render();
    return;
  }
  clearActiveVariant(selected);
  selected.state = 'queued';
  render();
  generateVariant(selected, level);
}
$('enhancementLevel').oninput = () => {
  const level = Number($('enhancementLevel').value);
  $('enhancementValue').textContent = enhancementNames[level];
};
$('enhancementLevel').onchange = () => selectEnhancement(Number($('enhancementLevel').value));
$('applyEnhancement').onclick = () => {
  if (selected !== demo) generateVariant(selected, selected.activeLevel, true);
};
$('retry').onclick = () => {
  if (selected !== demo) generateVariant(selected, selected.activeLevel, true);
};
$('pick').onclick = () => $('files').click();
$('tryCard').onclick = async () => {
  $('tryCard').disabled = true;
  try {
    const response = await fetch('/card.jpg');
    if (!response.ok) throw new Error();
    const blob = await response.blob();
    if (selected === demo) addFiles([new File([blob], '圆角卡片样张.jpg', {type:'image/jpeg'})]);
  } catch { notify('无法加载卡片样张，请重新打开本机页面。'); }
  finally { $('tryCard').disabled = false; }
};
$('pickFolder').onclick = () => $('folderFiles').click();
$('drop').onclick = event => { if (!event.target.closest('button,input')) $('files').click(); };
for (const id of ['files','folderFiles']) {
  $(id).onchange = event => {
    addFiles(Array.from(event.target.files));
    event.target.value = '';
  };
}
window.addEventListener('paste', event => {
  if (event.clipboardData.files.length && !document.querySelector('dialog[open]')) {
    event.preventDefault();
    ingest(Array.from(event.clipboardData.files));
  }
});
// 文件夹可能分多批返回，持续读取直到空批次。
async function collect(entry, out) {
  if (entry.isFile) {
    out.push(await new Promise((resolve, reject) => entry.file(resolve, reject)));
  } else if (entry.isDirectory) {
    const reader = entry.createReader();
    while (true) {
      const children = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!children.length) break;
      for (const child of children) await collect(child, out);
    }
  }
}
window.addEventListener('dragover', event => {
  event.preventDefault();
  if (event.dataTransfer.types.includes('Files') && !document.querySelector('dialog[open]')) show('dragLayer', true);
});
window.addEventListener('dragleave', event => { if (!event.relatedTarget) show('dragLayer', false); });
window.addEventListener('drop', async event => {
  event.preventDefault();
  show('dragLayer', false);
  if (document.querySelector('dialog[open]')) return;
  const files = Array.from(event.dataTransfer.files);
  const entries = Array.from(event.dataTransfer.items, item => item.webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.some(entry => entry.isDirectory)) return ingest(files, event.target);
  try {
    const found = [];
    for (const entry of entries) await collect(entry, found);
    ingest(found, event.target);
  } catch { notify('无法读取拖入的文件夹，请使用「选择文件夹」。'); }
});
$('clear').onclick = () => $('confirm').showModal();
$('clearYes').onclick = () => {
  $('confirm').close();
  for (const item of items) {
    item.controller?.abort();
    URL.revokeObjectURL(item.original);
    for (const variant of item.variants?.values() || []) releaseVariant(variant);
  }
  items = [];
  scanZip.reset();
  $('list').replaceChildren();
  $('detail').removeAttribute('src');
  choose(demo);
};

function download(source, name) {
  const link = document.createElement('a');
  link.href = source instanceof Blob ? URL.createObjectURL(source) : source;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  if (source instanceof Blob) setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

const renameDialog = $('renameDialog'), renameInput = $('renameInput');
function openRename({title, value, suffix = '', hint, onSave}) {
  text('renameTitle', title);
  text('renameLabel', suffix === '.zip' ? '压缩包名称' : '文件名');
  text('renameSuffix', suffix);
  text('renameHint', hint || '扩展名自动保留，原文件不受影响。');
  renameInput.value = value;
  function error(message) {
    text('renameError', message);
    show('renameError', !!message);
    renameInput.setAttribute('aria-invalid', String(!!message));
  }
  error('');
  renameInput.oninput = () => error('');
  $('renameYes').onclick = () => {
    const raw = renameInput.value.trim();
    const name = cleanStem(raw, '');
    if (!name) return error('请填写文件名。');
    if (name !== stem(raw).trim()) return error('请勿使用路径、特殊字符或首尾的点。');
    onSave(name);
    renameDialog.close();
  };
  renameDialog.showModal();
  renameInput.select();
}
renameDialog.onclose = () => { if (!renameDialog.open) $('renameYes').onclick = null; };
$('renameNo').onclick = () => renameDialog.close();
renameInput.onkeydown = event => {
  if (event.key === 'Enter' && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    $('renameYes').click();
  }
};

// ZIP 的名称独立于单件。下载始终一步完成，编辑入口与下载按钮同组。
function archiveName(id, initial) {
  const button = $(id), edit = button.nextElementSibling;
  let name;
  function set(value) {
    name = value;
    button.title = `下载 ${name}.zip`;
    edit.title = `重命名 ${name}.zip`;
  }
  set(initial);
  edit.onclick = () => openRename({title:'重命名压缩包', value:name, suffix:'.zip',
    hint:'只修改 ZIP 名称，包内文件名不变。', onSave:value => {
      set(value);
      notify(`将下载为 ${name}.zip`);
    }});
  return {get filename() { return name + '.zip'; }, reset:() => set(initial)};
}
const scanZip = archiveName('zipAll', '复印件扫描');
function reportFile(item, stem) {
  const data = {...item.report, input:item.name, output:stem+'.jpg', png:item.png ? stem+'.png' : null, pdf:stem+'.pdf', report:stem+'.json'};
  return new Blob([JSON.stringify(data,null,2)], {type:'application/json'});
}
$('renameScan').onclick = () => {
  const item = selected;
  const formats = item.png ? 'JPG、PDF、PNG 和 JSON' : 'JPG、PDF 和 JSON';
  openRename({title:'重命名扫描件', value:item.outputName, hint:`${formats} 共用此名称，原图不变。`,
    onSave:value => { item.outputName = value; render(); }});
};
$('savePng').onclick = () => download(selected.png, selected.outputName+'.png');
$('saveImage').onclick = () => download(selected.jpg, selected.outputName+'.jpg');
$('savePdf').onclick = () => download(selected.pdf, selected.outputName+'.pdf');
$('saveReport').onclick = () => download(reportFile(selected, selected.outputName), selected.outputName+'.json');
$('zipAll').onclick = async () => {
  packing = true;
  renderQueue();
  const button = $('zipAll');
  const label = button.lastChild;
  label.textContent = '正在打包…';
  try {
    const files = [];
    items.forEach((item, index) => {
      if (item.state !== 'done') return;
      const stem = String(index+1).padStart(2,'0') + '-' + item.outputName;
      files.push({name:stem+'.jpg',content:item.jpg}, {name:stem+'.pdf',content:item.pdf},
                 {name:stem+'.json',content:reportFile(item,stem)});
      if (item.png) files.push({name:stem+'.png',content:item.png});
    });
    download(await zip(files), scanZip.filename);
  } catch (error) { notify(error.message); }
  finally { packing = false; label.textContent = '下载全部格式'; renderQueue(); }
};

$('helpButton').onclick = () => $('help').showModal();
for (const button of document.querySelectorAll('.close')) button.onclick = () => button.closest('dialog').close();
for (const dialog of document.querySelectorAll('dialog:not(#viewer)')) {
  dialog.onclick = event => {
    const bounds = dialog.getBoundingClientRect();
    if (event.target === dialog && (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom)) dialog.close();
  };
}
$('warningInfo').onclick = $('reportButton').onclick = () => {
  const r = selected.report;
  const metrics = {
    '扫描引擎': `通用离线版 ${r.version.replace('portable-', '')} · OpenCV`,
    '方向识别': r.orientation_method === 'pp_lcnet_doc_ori' ? 'PP-LCNet' : '未确定',
    '人像保护': r.face_regions == null ? '通用色彩保护' : (r.face_regions ? `YuNet · ${r.face_regions} 处` : '未检测到人脸'),
    '置信度': percent(r.confidence), '原始尺寸': dimensions(r.source_size), '输出尺寸':dimensions(r.output_size),
    '文档边缘': r.checks.safe_fallback ? '已保留全图' : '已校正透视',
    '透明轮廓': r.checks.transparent_corners ? `${r.geometry.rounded_corners_cleaned} 个圆角 · PNG / PDF` : '未确认圆角，保留矩形',
    '文字方向': !r.checks.orientation_supported ? '证据有限' : (r.orientation_deg ? `顺时针旋转 ${r.orientation_deg}°` : '正向'),
    '剩余倾角估计': r.geometry.residual_deg == null ? '无法判断' : `${r.geometry.residual_deg}°`,
    'PDF 排版': '单页 A4 · ' + (r.output_size[0] > r.output_size[1] ? '横版' : '竖版'),
    '增强强度': r.enhancement_level == null ? '预置样张' : `${r.enhancement_level} · ${r.enhancement_name || enhancementNames[r.enhancement_level]}`,
  };
  if (r.geometry.aspect_method === 'arc_consensus') metrics['比例校正'] = '已用四角弧线校准';
  $('metrics').replaceChildren();
  for (const [label, value] of Object.entries(metrics)) {
    const dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = label; dd.textContent = value; $('metrics').append(dt,dd);
  }
  $('warnings').replaceChildren(...r.warnings.map(warning => {
    const li = document.createElement('li'); li.textContent = warning; return li;
  }));
  $('report').showModal();
};

// 大图查看器。缩放中心随鼠标移动，平移范围限制在照片边缘内。
const surface = $('surface'), detail = $('detail');
let factor = 1, dx = 0, dy = 0, drag = null;
function clamp(value, extent) { return Math.max(-extent, Math.min(value, extent)); }
function transform() {
  const w = surface.clientWidth, h = surface.clientHeight;
  const fit = Math.min(w / detail.naturalWidth, h / detail.naturalHeight);
  if (Number.isFinite(fit)) {
    dx = clamp(dx, Math.max(0,(detail.naturalWidth * fit * factor - w)/2));
    dy = clamp(dy, Math.max(0,(detail.naturalHeight * fit * factor - h)/2));
  }
  detail.style.transform = `translate(${dx}px,${dy}px) scale(${factor})`;
  surface.style.cursor = factor === 1 ? 'zoom-in' : 'grab';
  text('zoom', Math.round(factor*100) + '%');
  $('minusZoom').disabled = factor <= 1;
  $('plusZoom').disabled = factor >= 8;
}
function zoom(value, event) {
  const newFactor = Math.max(1, Math.min(8, value));
  const box = surface.getBoundingClientRect();
  const x = event ? event.clientX - box.left - box.width/2 : 0;
  const y = event ? event.clientY - box.top - box.height/2 : 0;
  dx = x - (x-dx)*newFactor/factor;
  dy = y - (y-dy)*newFactor/factor;
  factor = newFactor;
  transform();
}
function view(output) {
  if (!$('viewer').open) $('viewer').showModal();
  pressed('viewIn', !output);
  pressed('viewOut', output);
  $('viewOut').disabled = !selected.result;
  if (output && selected.png) surface.dataset.mat = selected.mat || 'grid';
  else delete surface.dataset.mat;
  detail.src = output ? selected.result : selected.original;
  factor = 1; dx = dy = 0; transform();
}
$('viewer').onclose = () => { drag = null; detail.removeAttribute('src'); };
$('showOriginal').onclick = $('viewIn').onclick = () => view(false);
$('showScan').onclick = $('expandButton').onclick = $('viewOut').onclick = () => view(true);
$('plusZoom').onclick = () => zoom(factor * 1.5);
$('minusZoom').onclick = () => zoom(factor / 1.5);
$('zoom').onclick = () => zoom(1);
surface.addEventListener('wheel', event => {
  event.preventDefault(); zoom(factor * Math.exp(-event.deltaY * .003),event);
}, {passive:false});
surface.onpointerdown = event => {
  surface.setPointerCapture(event.pointerId);
  drag = {x:event.clientX, y:event.clientY, dx, dy};
};
surface.onpointermove = event => {
  if (!drag) return;
  dx = drag.dx + event.clientX - drag.x;
  dy = drag.dy + event.clientY - drag.y;
  transform();
};
surface.onpointerup = event => {
  if (drag && Math.hypot(event.clientX-drag.x, event.clientY-drag.y) < 4) zoom(factor === 1 ? 2 : 1, event);
  drag = null;
};
surface.onpointercancel = () => { drag = null; };
window.onresize = () => { if ($('viewer').open) transform(); };

const ingest = setup({notify, download, rename:openRename, archiveName, scanFiles:addFiles, selection:()=>selected, scans:()=>items});
render();
fetch('/sample.json').then(response => response.json()).then(report => {
  demo.report = report;
  if (selected === demo) render();
}).catch(() => notify('演示报告加载失败，请重新打开本机页面。'));
setInterval(() => fetch('/alive').catch(() => {}), 60000);
