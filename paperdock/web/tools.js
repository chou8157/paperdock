import {zip} from './archive.js';

const $ = id => document.getElementById(id);
const bytes = n => `${(n / 1000).toFixed(3).replace(/\.?0+$/, '')} KB（${n.toLocaleString('zh-CN')} 字节）`;
export const stem = name => name.replace(/\.(?:jpe?g|png|pdf|json|zip|webp|bmp|gif|tiff?|docx?|xlsx?|txt)$/i, '');
export function cleanStem(value, fallback, maxLength = 65) {
  const name = stem(value.trim()).replace(/[\\/:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g, '_')
    .replace(/^[. ]+/, '').slice(0, maxLength).replace(/[. \uD800-\uDBFF]+$/, '');
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name)) return ('_' + name).slice(0, maxLength);
  return name || fallback;
}
const extension = name => { const match = String(name).match(/\.[^.]+$/); return match ? match[0] : ''; };
const asFile = (blob, name) => new File([blob], name, {type:blob.type});
const el = (tag, content, cls) => {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (cls) node.className = cls;
  return node;
};
function button(label, fn, cls='link') {
  const b = el('button', label, cls);
  b.onclick = fn;
  return b;
}
function row(container, title, description) {
  const wrap = el('div', null, 'fileRow');
  const info = el('div', null, 'desc');
  const detail = el('small', description);
  const actions = el('div', null, 'actions');
  info.append(el('strong', title), detail);
  wrap.append(info, actions);
  container.append(wrap);
  return {wrap, info, detail, actions};
}

function editableTitle(info, item, suffix, rename) {
  const title = info.firstChild;
  const line = el('div', null, 'result-title');
  const edit = button('', () => rename({title:'重命名文件', value:item.outputName, suffix,
    onSave:value => { item.outputName = value; update(); }}), 'icon rename');
  edit.innerHTML = '<svg aria-hidden="true"><use href="#pencil"/></svg>';
  edit.title = '重命名';
  function update() {
    title.textContent = item.outputName + suffix;
    title.title = title.textContent === item.file.name ? item.file.name : `${title.textContent}（原文件：${item.file.name}）`;
    edit.setAttribute('aria-label', `重命名 ${title.textContent}`);
  }
  title.replaceWith(line);
  line.append(title, edit);
  update();
}

async function request(tool, files, options = {}) {
  const meta = new Blob([JSON.stringify({...options, files:files.map(({name,size})=>({name,size}))})]);
  const body = new Blob([meta, ...files], {type:'application/octet-stream'});
  if (body.size > 160*1024*1024 + meta.size) throw Error('本批超过 160 MiB，请分批处理。');
  const response = await fetch('/'+tool, {method:'POST', headers:{'X-Local-Scan':'1','X-Meta-Length':String(meta.size)}, body});
  if (!response.ok) throw Error(await response.text() || '处理失败，请重新打开本机工作台。');
  const data = await response.formData();
  return {report:JSON.parse(data.get('report')), data};
}

export function setup({notify, download, rename, archiveName, scanFiles, selection, scans}) {
  let current = 'scan';
  const tabs = [...document.querySelectorAll('[data-tool]')];
  const panels = [...document.querySelectorAll('[data-panel]')];
  function navigate() {
    const tab = tabs.find(t=>t.dataset.tool===location.hash.slice(1)) || tabs[0];
    current = tab.dataset.tool;
    tabs.forEach(t=>t.removeAttribute('aria-current'));
    tab.setAttribute('aria-current', 'page');
    panels.forEach(p=>{p.hidden = p.dataset.panel !== current;});
    $('pageTitle').textContent = tab.childNodes[1].textContent;
    document.title = $('pageTitle').textContent + ' · PaperDock';
    window.scrollTo(0,0);
    tab.scrollIntoView({block:'nearest', inline:'nearest'});
  }
  tabs.forEach(t=>t.onclick = () => { location.hash = t.dataset.tool; });
  window.addEventListener('hashchange', navigate);
  navigate();
  $('askReset').onclick = () => $('resetDialog').showModal();
  $('resetAll').onclick = () => location.reload();
  const packaged = [];
  const files = [];
  const extracted = [];
  const card = [null,null];
  const byType = {
    scan:/\.(jpe?g|png)$/i, merge:/\.(jpe?g|png)$/i, compress:/\.(jpe?g|png|bmp|webp)$/i,
    extract:/\.(zip|docx|pdf)$/i, pack:/\.(pdf|docx?|xlsx?|txt|jpe?g|png|webp|bmp|gif|tiff?)$/i,
  };
  function ingest(incoming, target, tool=current) {
    const valid = incoming.filter(f=>f.size && byType[tool].test(f.name) && !/^([.]|~\$)/.test(f.name) && !/(?:^|\/)\.[^/]+\//.test(f.webkitRelativePath));
    if (!valid.length) return notify('没有找到该工具支持的有效文件。');
    if (valid.length < incoming.length) notify(`跳过 ${incoming.length-valid.length} 个不支持或为空的文件。`);
    if (tool === 'scan') scanFiles(valid);
    if (tool === 'compress') addImages(valid);
    if (tool === 'merge') {
      const slot = target?.closest('.slot');
      const index = slot ? Number(slot.id === 'backSlot') : Number(card[0] && !card[1] ? 1 : 0);
      if (valid.length > 2) return notify('一次只能拼一组正反面，请添加一张或两张照片。');
      if (valid.length === 2) card.splice(0,2,...valid);
      else card[index] = valid[0];
      updateCards();
    }
    if (tool === 'pack') addPack(valid);
    if (tool === 'extract') addDocs(valid);
  }
  document.querySelectorAll('[data-select]').forEach(box=>{
    box.addEventListener('click', event=>{
      if (event.target.tagName === 'INPUT' || event.target.closest('[data-select]') !== box) return;
      $(box.dataset.select).click();
    });
    const input = $(box.dataset.select);
    input.onchange = () => {
      if (input.files.length) ingest([...input.files], box, box.closest('[data-panel]').dataset.panel);
      input.value = '';
    };
  });
  const compressZip = archiveName('compressZip', '图片压缩');
  const extractZip = archiveName('extractZip', '提取素材');
  async function batchDownload(list, filename) {
    try {
      const items = list.map(({file, name}, i) => ({
        name:`${String(i+1).padStart(2,'0')}-${name}`, content:file,
      }));
      download(await zip(items), filename);
    } catch (error) { notify(error.message); }
  }

  // 名称与文件内容分开。重复添加同一份结果只记一次，换档或重新生成的结果独立保存。
  function packEntry(raw) {
    const {file, name = file.name, preview} = raw instanceof Blob ? {file:raw} : raw;
    const image = /\.(jpe?g|png|webp|bmp|gif|tiff?)$/i.test(name);
    return {file, name, preview:preview || (image ? file : null)};
  }
  function previewPack(item) {
    if (!item.preview) return;
    $('packPreviewImage').src = item.previewUrl;
    $('packPreviewTitle').textContent = item.label + extension(item.name);
    $('packViewer').showModal();
  }
  function releasePack(item) {
    if (item.previewUrl) {
      URL.revokeObjectURL(item.previewUrl);
      delete item.previewUrl;
    }
  }
  function addPack(list) {
    const before = packaged.length;
    for (const raw of list) {
      const entry = packEntry(raw);
      if (!entry.file || packaged.some(p=>p.file === entry.file)) continue;
      entry.label = cleanStem(entry.name, '文件');
      entry.previewUrl = entry.preview ? URL.createObjectURL(entry.preview) : null;
      packaged.push(entry);
    }
    renderPack();
    const count = packaged.length - before;
    notify(count ? `已加入 ${count} 个文件，可在「ZIP 打包」中查看` : '这些文件已在打包清单中。');
  }
  function renderPack() {
    $('packed').replaceChildren();
    $('packNote').textContent = '压缩包与内部文件夹同名。自动整理文件名中的日期和微信图片编号。点击缩略图可查看大图。';
    $('badge').hidden = $('makeZip').disabled = $('emptyPack').disabled = !packaged.length;
    $('packEmpty').hidden = !!packaged.length;
    $('badge').textContent = packaged.length;
    $('packCount').textContent = packaged.length ? `${packaged.length} 个文件` : '';
    for (const item of packaged) {
      const {file, name} = item;
      const {info,actions,wrap} = row($('packed'), '', bytes(file.size));
      if (item.preview) {
        const thumb = el('img');
        thumb.src = item.previewUrl;
        thumb.alt = `预览 ${name}`;
        thumb.title = '点击查看大图';
        thumb.tabIndex = 0;
        thumb.onclick = () => previewPack(item);
        thumb.onkeydown = event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); previewPack(item); } };
        wrap.prepend(thumb);
      } else {
        const type = el('div', (name.split('.').pop() || '文件').toUpperCase(), 'fileType');
        type.title = '该文件暂不支持图片预览';
        wrap.prepend(type);
      }
      const input = el('input');
      input.value = item.label;
      input.maxLength = 65;
      input.setAttribute('aria-label', `重命名 ${name}`);
      input.oninput = () => {item.label = input.value;};
      const editor = el('label', null, 'number');
      editor.append(input, extension(name));
      info.firstChild.replaceWith(editor);
      if (item.preview) actions.append(button('预览', ()=>previewPack(item)));
      actions.append(button('移除', ()=>{releasePack(item);packaged.splice(packaged.indexOf(item),1);renderPack();},'quiet'));
    }
  }
  $('emptyPack').onclick = () => {packaged.splice(0).forEach(releasePack);renderPack();};
  $('makeZip').onclick = async () => {
    if (packaged.some(p=>!p.label.trim())) return notify('文件名不能为空。');
    const list = packaged.map(({file, name, label}) => {
      const ext = extension(name), value = label.trim();
      return asFile(file, (value.toLowerCase().endsWith(ext.toLowerCase()) ? value.slice(0,-ext.length) : value) + ext);
    });
    $('makeZip').disabled = true;
    try {
      const {report,data} = await request('pack', list, {name:$('pkgName').value});
      download(data.get('zip'), report.package+'.zip');
      $('packNote').textContent = `已校验 ${report.files.length} 个文件 · ${bytes(report.output_bytes)} · ${report.files.map(f=>f.name).join('、')}`;
    } catch(error){ notify(error.message); }
    finally { $('makeZip').disabled = !packaged.length; }
  };
  renderPack();
  const scanEntry = item => ({file:item.pdf, name:item.outputName+'.pdf', preview:item.jpg});
  $('sendPack').onclick = () => addPack([scanEntry(selection())]);
  $('sendBatch').onclick = () => addPack(scans().filter(i=>i.state==='done').map(scanEntry));
  $('sendCompress').onclick = () => {
    const item = selection();
    addImages([asFile(item.jpg, item.outputName+'.jpg')]);
    location.hash = 'compress';
  };

  const imageEntry = item => ({file:item.out, name:item.outputName+'.jpg'});
  function refreshImages() {
    const count = files.filter(f=>f.out).length;
    const busy = files.some(f=>f.pending);
    $('compressEmpty').hidden = !!files.length;
    $('emptyImages').parentElement.hidden = !files.length;
    $('recompress').disabled = busy || !files.length;
    $('renameCompressZip').disabled = $('compressZip').disabled = $('packImages').disabled = busy || !count;
    $('emptyImages').disabled = !files.length;
    $('compressCount').textContent = files.length ? `已完成 ${count} / ${files.length}` : '';
  }
  function addImages(list) {
    if (!$('limit').reportValidity()) return;
    for (const file of list) {
      const {detail,actions,wrap,info} = row($('compressed'), file.name, '等待压缩');
      const item = {file, detail, actions, limit:Number($('limit').value), outputName:cleanStem(file.name,'图片'), pending:true};
      editableTitle(info, item, '.jpg', rename);
      const img = el('img');
      img.src = URL.createObjectURL(file);
      img.alt = '';
      wrap.prepend(img);
      item.img = img;
      files.push(item);
    }
    refreshImages();
    runImages();
  }
  let compressing = false;
  async function runImages() {
    if (compressing) return;
    compressing = true;
    try {
      while (true) {
        const item = files.find(i => i.pending);
        if (!item) break;
        const {file, limit, detail, actions} = item;
        detail.textContent = '正在压缩…';
        actions.replaceChildren();
        try {
          const {report:r, data} = await request('compress',[file], {limit});
          item.out = data.get('jpg');
          detail.textContent = `${bytes(file.size)} → ${bytes(item.out.size)}`;
          actions.append(el('small', r.passthrough ? '原样保留' : r.output_size.join(' × ')+' px'),
            button('下载 JPG', () => download(item.out, imageEntry(item).name)),
            button('加入打包', () => addPack([imageEntry(item)])));
        } catch(error) {detail.textContent=error.message;}
        item.pending = false;
        refreshImages();
      }
    } finally {compressing = false;}
  }
  $('limit').oninput = () => {
    $('limitBytes').textContent = $('limit').checkValidity() ? `≤ ${(Number($('limit').value)*1000).toLocaleString('zh-CN')} 字节` : '请输入 1–50000 的整数';
  };
  $('recompress').onclick = () => {
    if (!$('limit').reportValidity()) return;
    files.forEach(item=>{item.pending=true;item.limit=Number($('limit').value);delete item.out;item.actions.replaceChildren();item.detail.textContent='等待压缩';});
    refreshImages();runImages();
  };
  $('emptyImages').onclick = () => {
    files.splice(0).forEach(item=>URL.revokeObjectURL(item.img.src));
    compressZip.reset();
    $('compressed').replaceChildren();refreshImages();
  };
  $('tryCompress').onclick = async () => {
    try {const r=await fetch('/certificate.jpg');if(!r.ok) throw Error();addImages([asFile(await r.blob(),'结业证书样张.jpg')]);}
    catch {notify('样张加载失败，请重新打开本机工作台。');}
  };
  const outputs = () => files.filter(f=>f.out).map(imageEntry);
  $('compressZip').onclick = () => batchDownload(outputs(), compressZip.filename);
  $('packImages').onclick = ()=> addPack(outputs());
  refreshImages();

  let mergeJob, merged, cardEnhancementLevel = 2;
  function clearMerged() {
    if ($('merged').src) URL.revokeObjectURL($('merged').src);
    $('merged').removeAttribute('src');
    $('merged').hidden = true;
    merged = null;
    $('cardJpg').disabled = $('cardPdf').disabled = $('cardZip').disabled = true;
  }
  function updateCards(message) {
    mergeJob = {};
    $('cardEnhancementLevel').disabled = !$('doScan').checked;
    clearMerged();
    $('mergeNotes').hidden = true;
    for (const [index,img] of [...document.querySelectorAll('.slot img')].entries()) {
      if (img.src) URL.revokeObjectURL(img.src);
      img.removeAttribute('src');
      img.hidden = true;
      if (card[index]) {img.src = URL.createObjectURL(card[index]); img.hidden = false;}
    }
    $('swap').disabled = $('resetCard').disabled = !card.some(Boolean);
    $('generateCard').disabled = !card.every(Boolean);
    if (message) {
      $('mergeStatus').textContent = message;
    } else if (!card.some(Boolean)) {
      $('mergeStatus').textContent = '可一次拖入两张照片，第一张放在上方。';
    } else if (!card.every(Boolean)) {
      $('mergeStatus').textContent = '已添加一面，请添加另一面。';
    } else {
      $('mergeStatus').textContent = '两面已就绪，请点击「开始生成拼版」。';
    }
  }
  async function generateCards() {
    if (!card.every(Boolean)) return;
    const job = mergeJob = {};
    clearMerged();
    const scan = $('doScan').checked;
    $('generateCard').disabled = true;
    $('mergeStatus').textContent = scan ? '正在扫描正反面并生成 PDF…' : '正在生成 PDF…';
    $('mergeNotes').hidden = true;
    try {
      const {report:r,data} = await request('merge', card, {scan, enhancement_level:cardEnhancementLevel});
      if (job !== mergeJob) return;
      merged = {pdf:data.get('pdf'), jpg:data.get('jpg')};
      $('merged').src = URL.createObjectURL(merged.jpg);
      $('merged').hidden = false;
      const retained = r.full_frame_sides.map(side=>side === 'front' ? '正面' : '反面').join('、');
      const result = retained ? `已拼版，${retained}未确认外缘，保留全图` : scan ? '已扫描两面并拼版' : '已拼版，未扫描';
      $('mergeStatus').textContent = `${result} · ${bytes(merged.pdf.size)}`;
      $('mergeNotes').textContent = r.warnings.join('\n');
      $('mergeNotes').hidden = !r.warnings.length;
      $('cardJpg').disabled = $('cardPdf').disabled = $('cardZip').disabled = false;
    } catch(error) {
      if (job === mergeJob) $('mergeStatus').textContent = error.message;
    } finally {
      if (job === mergeJob) $('generateCard').disabled = false;
    }
  }
  $('swap').onclick = () => {card.reverse(); updateCards('正反面已交换，请重新生成拼版。');};
  $('resetCard').onclick = () => {card.fill(null); setCardName('身份证拼版'); updateCards();};
  $('doScan').onchange = () => updateCards('处理模式已改变，请重新生成拼版。');
  $('cardEnhancementLevel').oninput = () => {
    cardEnhancementLevel = Number($('cardEnhancementLevel').value);
    $('cardEnhancementValue').textContent = ['关闭增强','轻度增强','标准增强','较强增强','强力增强'][cardEnhancementLevel];
  };
  $('cardEnhancementLevel').onchange = () => updateCards('身份证增强档位已改变，请重新生成拼版。');
  $('generateCard').onclick = generateCards;
  function setCardName(name) {
    $('cardName').title = $('cardName').textContent = name;
  }
  $('renameCard').onclick = () => rename({title:'重命名身份证拼版', value:$('cardName').textContent,
    hint:'JPG 和 PDF 共用此名称，原图不变。', onSave:setCardName});
  $('cardJpg').onclick = () => download(merged.jpg, $('cardName').textContent+'.jpg');
  $('cardPdf').onclick = () => download(merged.pdf, $('cardName').textContent+'.pdf');
  $('cardZip').onclick = () => addPack([{file:merged.pdf, name:$('cardName').textContent+'.pdf', preview:merged.jpg}]);
  updateCards();

  let extracting = 0;
  function refreshDocs() {
    $('extractEmpty').hidden = !!$('extracted').children.length;
    $('extractCount').textContent = extracted.length ? `${extracted.length} 个文件` : '';
    $('emptyDocs').parentElement.hidden = !$('extracted').children.length;
    $('renameExtractZip').disabled = $('extractZip').disabled = extracting>0 || !extracted.length;
    $('emptyDocs').disabled = extracting>0 || !$('extracted').children.length;
  }
  const extractedEntry = item => ({file:item.file, name:item.outputName+extension(item.file.name)});
  function extractedFile(item) {
    const {file, name} = extractedEntry(item);
    return name === file.name ? file : asFile(file, name);
  }
  async function addDocs(list) {
    extracting++;
    const status = el('p','正在提取…','footnote');
    $('extracted').append(status);
    refreshDocs();
    try {
      const {report,data} = await request('extract',list);
      status.textContent = report.warnings.join(' ');
      if (!report.warnings.length) status.remove();
      for (const item of report.files) {
        const file = asFile(data.get(item.key),item.name);
        const result = {file, outputName:cleanStem(item.name,'文件')};
        extracted.push(result);
        const {actions,wrap,info} = row($('extracted'),item.name,`${item.kind} · ${bytes(file.size)}`);
        editableTitle(info, result, extension(file.name), rename);
        if (byType.compress.test(file.name)) {
          const img = el('img');img.alt='';img.src=URL.createObjectURL(file);wrap.prepend(img);
          actions.append(button('压缩',()=>{addImages([extractedFile(result)]);location.hash='compress';}));
        }
        if (byType.scan.test(file.name)) {
          actions.append(button('扫描',()=>{scanFiles([extractedFile(result)]);location.hash='scan';}));
          for (const [i,label] of ['设为正面','设为反面'].entries()) {
            actions.append(button(label,()=>{card[i]=extractedFile(result);updateCards();if(card.every(Boolean)) location.hash='merge';else notify(`已${label}，请添加另一面`);}));
          }
        }
        actions.append(button('下载', () => download(file, extractedEntry(result).name)),
          button('加入打包', () => addPack([extractedEntry(result)])));
      }
    } catch(error) {status.textContent=error.message;}
    finally {extracting--;refreshDocs();}
  }
  $('emptyDocs').onclick = ()=>{
    $('extracted').querySelectorAll('img').forEach(i=>URL.revokeObjectURL(i.src));
    extractZip.reset();
    $('extracted').replaceChildren();extracted.length=0;refreshDocs();
  };
  $('extractZip').onclick = () => batchDownload(extracted.map(extractedEntry), extractZip.filename);
  refreshDocs();
  return ingest;
}
