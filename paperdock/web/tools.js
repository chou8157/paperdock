import {zip} from './archive.js';

const $ = id => document.getElementById(id);
const bytes = n => `${(n / 1000).toFixed(3).replace(/\.?0+$/, '')} KB（${n.toLocaleString('zh-CN')} 字节）`;
const stem = name => name.replace(/\.[^.]+$/, '');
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
async function request(tool, files, options = {}) {
  const meta = new Blob([JSON.stringify({...options, files:files.map(({name,size})=>({name,size}))})]);
  const body = new Blob([meta, ...files], {type:'application/octet-stream'});
  if (body.size > 160*1024*1024 + meta.size) throw Error('本批超过 160 MiB，请分批处理。');
  const response = await fetch('/'+tool, {method:'POST', headers:{'X-Local-Scan':'1','X-Meta-Length':String(meta.size)}, body});
  if (!response.ok) throw Error(await response.text() || '处理失败，请重新打开本机工作台。');
  const data = await response.formData();
  return {report:JSON.parse(data.get('report')), data};
}

export function setup({notify, download, scanFiles, selection, scans}) {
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
      if (input.files.length) ingest([...input.files], box);
      input.value = '';
    };
  });
  const batchDownload = async (list, name) => {
    try {
      const items = list.map((file,i)=>({name:`${String(i+1).padStart(2,'0')}-${file.name}`,content:file}));
      download(await zip(items), name+'.zip');
    } catch (error) { notify(error.message); }
  };

  // A package is a snapshot of explicitly selected outputs, independent of each tool's queue.
  function packEntry(entry) {
    if (entry instanceof Blob) {
      return {file:entry, preview:/^image\/(jpeg|png|webp|bmp|gif|tiff)$/i.test(entry.type) ? entry : null};
    }
    return {file:entry.file, preview:entry.preview || (entry.file && /^image\/(jpeg|png|webp|bmp|gif|tiff)$/i.test(entry.file.type) ? entry.file : null)};
  }
  function previewPack(item) {
    if (!item.preview) return;
    $('packPreviewImage').src = item.previewUrl;
    $('packPreviewTitle').textContent = item.file.name;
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
      entry.label = stem(entry.file.name);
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
      const {file} = item;
      const {info,actions,wrap} = row($('packed'), '', bytes(file.size));
      if (item.preview) {
        const thumb = el('img');
        thumb.src = item.previewUrl;
        thumb.alt = `预览 ${file.name}`;
        thumb.title = '点击查看大图';
        thumb.tabIndex = 0;
        thumb.onclick = () => previewPack(item);
        thumb.onkeydown = event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); previewPack(item); } };
        wrap.prepend(thumb);
      } else {
        const type = el('div', (file.name.split('.').pop() || '文件').toUpperCase(), 'fileType');
        type.title = '该文件暂不支持图片预览';
        wrap.prepend(type);
      }
      const input = el('input');
      input.value = item.label;
      input.maxLength = 65;
      input.setAttribute('aria-label', `重命名 ${file.name}`);
      input.oninput = () => {item.label = input.value;};
      const editor = el('label', null, 'number');
      editor.append(input, file.name.slice(stem(file.name).length));
      info.firstChild.replaceWith(editor);
      if (item.preview) actions.append(button('预览', ()=>previewPack(item)));
      actions.append(button('移除', ()=>{releasePack(item);packaged.splice(packaged.indexOf(item),1);renderPack();},'quiet'));
    }
  }
  $('emptyPack').onclick = () => {packaged.splice(0).forEach(releasePack);renderPack();};
  $('makeZip').onclick = async () => {
    if (packaged.some(p=>!p.label.trim())) return notify('文件名不能为空。');
    const list = packaged.map(({file,label})=>asFile(file,label.trim()+file.name.slice(stem(file.name).length)));
    $('makeZip').disabled = true;
    try {
      const {report,data} = await request('pack', list, {name:$('pkgName').value});
      download(data.get('zip'), report.package+'.zip');
      $('packNote').textContent = `已校验 ${report.files.length} 个文件 · ${bytes(report.output_bytes)} · ${report.files.map(f=>f.name).join('、')}`;
    } catch(error){ notify(error.message); }
    finally { $('makeZip').disabled = !packaged.length; }
  };
  renderPack();
  function scanned(item, ext) {
    if (!item[ext+'File']) item[ext+'File'] = asFile(item[ext], stem(item.name)+'.'+ext);
    return item[ext+'File'];
  }
  $('sendPack').onclick = () => { const item = selection(); addPack([{file:scanned(item,'pdf'), preview:item.jpg}]); };
  $('sendBatch').onclick = () => addPack(scans().filter(i=>i.state==='done').map(item=>({file:scanned(item,'pdf'), preview:item.jpg})));
  $('sendCompress').onclick = () => {addImages([scanned(selection(),'jpg')]);location.hash='compress';};

  function refreshImages() {
    const count = files.filter(f=>f.out).length;
    const busy = files.some(f=>f.pending);
    $('compressEmpty').hidden = !!files.length;
    $('recompress').disabled = busy || !files.length;
    $('compressZip').disabled = $('packImages').disabled = busy || !count;
    $('emptyImages').disabled = !files.length;
    $('compressCount').textContent = files.length ? `已完成 ${count} / ${files.length}` : '';
  }
  function addImages(list) {
    if (!$('limit').reportValidity()) return;
    for (const file of list) {
      const {detail,actions,wrap,info} = row($('compressed'), file.name, '等待压缩');
      const img = el('img');
      img.src = URL.createObjectURL(file);
      img.alt = '';
      wrap.prepend(img);
      files.push({file, img, info, detail, actions, limit:Number($('limit').value), pending:true});
    }
    refreshImages();
    runImages();
  }
  let compressing = false;
  async function runImages() {
    if (compressing) return;
    compressing = true;
    try {
      let item;
      while ((item=files.find(i=>i.pending))) {
        const {file, limit, detail, actions} = item;
        detail.textContent = '正在压缩…';
        actions.replaceChildren();
        try {
          const {report:r, data} = await request('compress',[file], {limit});
          const out = asFile(data.get('jpg'),stem(file.name)+'.jpg');
          item.out = out;
          detail.textContent = `${bytes(file.size)} → ${bytes(out.size)}`;
          actions.append(el('small', r.passthrough ? '原样保留' : r.output_size.join(' × ')+' px'),
            button('下载 JPG', ()=>download(out,out.name)),button('加入打包',()=>addPack([out])));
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
    $('compressed').replaceChildren();refreshImages();
  };
  $('tryCompress').onclick = async () => {
    try {const r=await fetch('/certificate.jpg');if(!r.ok) throw Error();addImages([asFile(await r.blob(),'结业证书样张.jpg')]);}
    catch {notify('样张加载失败，请重新打开本机工作台。');}
  };
  const outputs = () => files.map(f=>f.out).filter(Boolean);
  $('compressZip').onclick = ()=> batchDownload(outputs(), '图片压缩');
  $('packImages').onclick = ()=> addPack(outputs());
  refreshImages();

  let mergeJob, merged;
  async function updateCards() {
    const job = mergeJob = {};
    merged = null;
    $('mergeNotes').hidden = true;
    for (const [index,img] of [...document.querySelectorAll('.slot img, #merged')].entries()) {
      if (img.src) URL.revokeObjectURL(img.src);
      img.removeAttribute('src');img.hidden=true;
      if (card[index]) {img.src=URL.createObjectURL(card[index]);img.hidden=false;}
    }
    $('cardJpg').disabled = $('cardPdf').disabled = $('cardZip').disabled = true;
    $('swap').disabled = $('resetCard').disabled = !card.some(Boolean);
    if (!card.every(Boolean)) {
      $('mergeStatus').textContent = card.some(Boolean) ? '请添加另一面，随后自动拼版。' : '可一次拖入两张照片，第一张放在上方。';
      return;
    }
    const scan = $('doScan').checked;
    $('mergeStatus').textContent = scan ? '正在扫描正反面并生成 PDF…' : '正在生成 PDF…';
    try {
      const {report:r,data} = await request('merge',card,{scan});
      if (job!==mergeJob) return;
      merged = {pdf:asFile(data.get('pdf'),'身份证.pdf'), jpg:asFile(data.get('jpg'),'身份证.jpg')};
      $('merged').src=URL.createObjectURL(merged.jpg);
      $('merged').hidden=false;
      const retained = r.full_frame_sides.map(side=>side === 'front' ? '正面' : '反面').join('、');
      const result = retained ? `已拼版，${retained}未确认外缘，保留全图` : scan ? '已扫描两面并拼版' : '已拼版，未扫描';
      $('mergeStatus').textContent = `${result} · ${bytes(merged.pdf.size)}`;
      $('mergeNotes').textContent = r.warnings.join('\n');
      $('mergeNotes').hidden = !r.warnings.length;
      $('cardJpg').disabled = $('cardPdf').disabled = $('cardZip').disabled = false;
    } catch(error){if(job===mergeJob) $('mergeStatus').textContent=error.message;}
  }
  $('swap').onclick = () => {card.reverse();updateCards();};
  $('resetCard').onclick = () => {card.fill(null);updateCards();};
  $('doScan').onchange = updateCards;
  $('cardJpg').onclick = () => download(merged.jpg,merged.jpg.name);
  $('cardPdf').onclick = () => download(merged.pdf,merged.pdf.name);
  $('cardZip').onclick = () => addPack([{file:merged.pdf, preview:merged.jpg}]);
  updateCards();

  let extracting = 0;
  function refreshDocs() {
    $('extractEmpty').hidden = !!$('extracted').children.length;
    $('extractCount').textContent = extracted.length ? `${extracted.length} 个文件` : '';
    $('extractZip').disabled = extracting>0 || !extracted.length;
    $('emptyDocs').disabled = extracting>0 || !$('extracted').children.length;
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
        extracted.push(file);
        const {actions,wrap} = row($('extracted'),item.name,`${item.kind} · ${bytes(file.size)}`);
        if (byType.compress.test(file.name)) {
          const img = el('img');img.alt='';img.src=URL.createObjectURL(file);wrap.prepend(img);
          actions.append(button('压缩',()=>{addImages([file]);location.hash='compress';}));
        }
        if (byType.scan.test(file.name)) {
          actions.append(button('扫描',()=>{scanFiles([file]);location.hash='scan';}));
          for (const [i,label] of ['设为正面','设为反面'].entries()) {
            actions.append(button(label,()=>{card[i]=file;updateCards();if(card.every(Boolean)) location.hash='merge';else notify(`已${label}，请添加另一面`);}));
          }
        }
        actions.append(button('下载',()=>download(file,file.name)),button('加入打包',()=>addPack([file])));
      }
    } catch(error) {status.textContent=error.message;}
    finally {extracting--;refreshDocs();}
  }
  $('emptyDocs').onclick = ()=>{
    $('extracted').querySelectorAll('img').forEach(i=>URL.revokeObjectURL(i.src));
    $('extracted').replaceChildren();extracted.length=0;refreshDocs();
  };
  $('extractZip').onclick = ()=>batchDownload(extracted,'提取素材');
  refreshDocs();
  return ingest;
}
