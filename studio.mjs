import {DraftStore,STORAGE_KEY,newId,makeGroup,makeSong,makeClip,validOptions,signature,isApproved,
  canApprove,currentExport,invalidate,mediaURL,fingerprint,api,upload,waitTask} from './studio-core.mjs';

const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const files=new Map(),busy=new Set(),previewMemory=new Map();
let store,queueRunning=false,stopRequested=false,queueMode=null,activeClipId=null,playerState=null,objectURL=null,progressPaint=0;
const labels={awaiting_file:'Chờ tệp',uploading:'Đang tải',analyze:'Đang căn nhịp',preview:'Tạo xem thử',
  source:'Tạo video gốc nhẹ',render:'Đang xuất',ready:'Chờ duyệt',approved:'Đã duyệt',done:'Đã xuất',error:'Cần thử tiếp',connection_lost:'Mất kết nối'};
function message(text,error=false){$('message').hidden=false;$('message').textContent=text;$('message').classList.toggle('error',error);}
function save(){try{store.save();}catch(e){message(e.message+' Hãy sao lưu nhóm trước khi đóng trang.',true);throw e;}}
function group(){return store.data.groups.find(g=>g.id===store.data.activeGroup)||store.data.groups.at(-1);}
function song(){return group()?.songs.find(s=>s.id===store.data.activeSong)||group()?.songs[0];}
function locate(id){for(const g of store.data.groups)for(const s of g.songs){const c=s.clips.find(c=>c.id===id);if(c)return {g,s,c};}return null;}
function editorClip(){return locate(activeClipId)?.c;}
function allClips(g=group()){return g?.songs.flatMap(s=>s.clips.filter(c=>!c.hidden).map(c=>({s,c})))||[];}
function expiry(ts){if(!ts)return 'Chưa tải';const hours=(ts*1000-Date.now())/36e5;return hours<=0?'Có thể đã hết hạn':hours<24?`Còn khoảng ${Math.ceil(hours)} giờ`: `Giữ tới ${new Date(ts*1000).toLocaleDateString('vi-VN')}`;}
function friendlyName(s,c){return `${s.title}_${c.ca}_${c.name.replace(/\.[^.]+$/,'')}.mp4`;}
function downloadLink(s,c){const out=currentExport(c);return out?mediaURL(out.downloadUrl)+'?download=1&name='+encodeURIComponent(friendlyName(s,c)):null;}
function size(bytes){return `${((bytes||0)/1024**2).toFixed(1)} MB`;}
function paint(){
  const g=group(),s=song(),items=allClips();
  $('groupSelect').innerHTML=store.data.groups.map(x=>`<option value="${esc(x.id)}" ${g?.id===x.id?'selected':''}>${esc(x.name)}</option>`).join('');
  $('groupSummary').textContent=g?`${g.songs.length} bài · ${items.length} video · ${items.filter(({c})=>isApproved(c)).length} đã duyệt`:'Tạo nhóm rồi thêm nhạc của tuần.';
  $('songCount').textContent=g?.songs.length||0;
  $('songList').innerHTML=(g?.songs||[]).map(x=>`<button class="song-item ${x.id===s?.id?'selected':''}" data-song="${esc(x.id)}"><strong>♫ ${esc(x.title)}</strong><small>${x.clips.filter(c=>!c.hidden).length} video · ${x.clips.filter(c=>!c.hidden&&isApproved(c)).length} đã duyệt</small></button>`).join('');
  $('songTitle').textContent=s?.title||'Chọn bài nhạc để bắt đầu';
  $('renameSong').hidden=!s;$('addClipsRow').hidden=!s;
  $('musicInfo').innerHTML=s?`<span>${s.musicReady?'✓ Nhạc đã tải':files.has(s.sid)?'Nhạc sẵn sàng trên thiết bị':'Cần chọn lại nhạc để tải tiếp'} · ${size(s.music?.size)} · ${esc(expiry(s.expiresAt))}</span><button class="quiet" data-music-reselect>Chọn lại đúng nhạc</button><button class="quiet" data-renew-song>Gia hạn tệp 8 ngày</button>`:'';
  $('clipList').innerHTML=(s?.clips||[]).filter(c=>!c.hidden||$('showHidden').checked).map(c=>{
    const out=currentExport(c),approved=isApproved(c),working=busy.has(c.id);
    return `<article class="clip-card ${approved?'approved':''}"><header><span class="ca-badge">${esc(c.ca)}</span><span class="state-badge">${c.hidden?'Đã bỏ khỏi xử lý':out?'Đã xuất bản hiện tại':approved?'Đã duyệt':esc(labels[c.status]||'Chờ xử lý')}</span></header><h3>${esc(c.name)}</h3><p class="muted">${size(c.descriptor?.size)} · ${esc(expiry(c.expiresAt))}</p>${c.analysis?`<p>${c.analysis.needsReview?'⚠ Cần nghe kiểm tra':'✓ Đã có điểm khớp'} · ${esc(c.options.offsetMs)} ms</p>`:''}${working?`<progress max="100" ${c.percent!=null?`value="${Number(c.percent)}"`:''}></progress><p class="muted">${esc(c.phase||'Đang xử lý')}</p>`:''}${c.error?`<p class="error">${esc(c.error)}</p>`:''}<div class="clip-buttons"><button data-edit="${c.id}">${c.uploaded?'Mở & duyệt':'Xem / chuẩn bị'}</button>${!c.uploaded&&!files.has(c.sid)?`<button data-reselect="${c.id}">Chọn lại video</button>`:''}${!working?`<button data-process="${c.id}">${c.analysis?'Căn lại':'Tải & căn'}</button>`:''}${!working?`<button data-hide="${c.id}" ${queueRunning?'disabled':''}>${c.hidden?'Khôi phục':'Bỏ clip'}</button>`:''}${out?`<a class="button" href="${esc(downloadLink(s,c))}" download>Tải MP4</a>`:''}</div></article>`;
  }).join('');
  $('emptyClips').hidden=Boolean(s?.clips.some(c=>!c.hidden));
  $('stopQueue').disabled=!queueRunning||stopRequested||queueMode==='archive';
  $('batchCount').textContent=`${items.length} video · ${items.filter(({c})=>currentExport(c)).length} bản xuất hiện tại`;
  $('processAll').disabled=queueRunning||!items.length;$('exportAll').disabled=queueRunning||!items.some(({c})=>isApproved(c)&&!currentExport(c));
  $('zipAll').disabled=queueRunning||!items.some(({c})=>currentExport(c));
  $('restore').disabled=queueRunning||busy.size>0;
  updateEditorStatus();
}
function updateEditorStatus(){
  const c=editorClip();if(!c)return;
  const working=busy.has(c.id);
  $('editorProgress').hidden=!working;
  if(c.percent==null)$('editorBar').removeAttribute('value');else $('editorBar').value=c.percent;
  $('editorPhase').textContent=c.phase||'Đang xử lý';
  $('approve').disabled=working||!canApprove(c);$('exportOne').disabled=working||!isApproved(c)||Boolean(currentExport(c));
  $('approve').textContent=isApproved(c)?'✓ Video này đã duyệt':'✓ Ổn — duyệt video này';
  $('reviewHint').textContent=isApproved(c)?'Đã duyệt đúng cấu hình hiện tại. Đổi thông số sẽ cần duyệt lại.':c.analysis?.needsReview&&(c.analysis.danceDuration||0)>=24?'Hãy phát bản ghép thật ở đủ Đầu / Giữa / Cuối trước khi duyệt.':'Hãy phát bản ghép thật ở Đầu bài trước khi duyệt. Các thông số thay đổi cần xem lại.';
  for(const b of document.querySelectorAll('[data-position]')){b.disabled=working||!c.uploaded;b.classList.toggle('reviewed',c.reviewed?.[b.dataset.position]===signature(c));}
  for(const id of ['offset','musicVol','roomVol','trimStart','trimEnd','resolution','zoom','zoomRange','autoOffset','applyAnchors'])$(id).disabled=working;
  for(const b of document.querySelectorAll('[data-nudge]'))b.disabled=working;
  const out=currentExport(c);$('downloadOne').hidden=!out;if(out)$('downloadOne').href=downloadLink(locate(c.id).s,c);
}
function populateEditor(){
  const loc=locate(activeClipId);if(!loc)return;
  const {s,c}=loc,o=validOptions(c.options),a=c.analysis;
  $('clipCa').value=c.ca;
  $('editorTitle').textContent=`${c.ca} · ${c.name}`;$('editorSong').textContent=s.title;
  for(const [id,key] of Object.entries({offset:'offsetMs',musicVol:'musicVol',roomVol:'roomVol',trimStart:'trimStart',trimEnd:'trimEnd',resolution:'resolutionMode',zoomRange:'zoomRange'}))$(id).value=o[key]??'';
  $('zoom').checked=Boolean(o.zoomEnabled);$('musicValue').textContent=o.musicVol+'%';$('roomValue').textContent=o.roomVol+'%';
  $('analysisInfo').textContent=a?`${a.needsReview?'Cần kiểm tra bằng mắt và tai.':'Đã tìm được điểm khớp âm thanh.'} Độ tin cậy: ${a.confidenceLevel==='high'?'cao':a.confidenceLevel==='medium'?'vừa':'thấp / thủ công'}. ${a.checkpoints?.length?`${a.checkpoints.length} đoạn đối chiếu; chênh mốc ${a.consistencyMs??'?'} ms.`:''} ${a.driftMs!=null?`Lệch đầu/cuối ước lượng ${a.driftMs} ms.`:''} Không tự thay đổi tốc độ nhạc.`:'Chưa phân tích. Tải và căn nhịp trước, hoặc đặt hai mốc Nhịp 1 thủ công sau khi tải đủ.';
  $('candidates').innerHTML=(a?.needsReview?a.candidates||[]:[]).map((x,i)=>`<button data-candidate="${i}">${i?'Thử phương án':'Điểm chính'} ${esc(Math.round(x.offsetMs))}ms</button>`).join('');
  $('musicPlayer').src=c.uploaded?`/api/preview_audio/${c.sid}`:'';
  updateEditorStatus();
}
function openEditor(id){
  if(activeClipId!==id){stopPlayers();playerState=null;$('player').removeAttribute('src');$('player').load();}
  activeClipId=id;populateEditor();
  if(!$('editor').open)$('editor').showModal();
  const c=editorClip(),raw=files.get(c.sid);
  if(!playerState&&raw){if(objectURL)URL.revokeObjectURL(objectURL);objectURL=URL.createObjectURL(raw);$('player').src=objectURL;playerState={kind:'raw',sourceStart:0};$('playerInfo').textContent='Video gốc trên thiết bị — chưa phải bản ghép nhạc.';}
  else if(!playerState)$('playerInfo').textContent='Bấm Đầu / Giữa / Cuối để tạo bản xem thử ghép thật.';
}
function stopPlayers(){$('player').pause();$('musicPlayer').pause();}
function readOptions(){return validOptions({offsetMs:$('offset').value,musicVol:$('musicVol').value,roomVol:$('roomVol').value,
  trimStart:$('trimStart').value,trimEnd:$('trimEnd').value,resolutionMode:$('resolution').value,zoomEnabled:$('zoom').checked?1:0,zoomRange:$('zoomRange').value});}
function changeOptions(){const c=editorClip();if(!c||busy.has(c.id))return;const before=signature(c);c.options=readOptions();if(signature(c)!==before){invalidate(c);stopPlayers();$('playerInfo').textContent='Thông số đã thay đổi. Tạo lại bản ghép thật để kiểm tra.';}save();$('musicValue').textContent=c.options.musicVol+'%';$('roomValue').textContent=c.options.roomVol+'%';paint();}
function setOffset(offset){const c=editorClip();if(!c||busy.has(c.id))return;$('offset').value=Math.round(offset);changeOptions();}
async function ensureMusic(s){
  if(s.musicReady){try{const info=await api(`/api/studio/session/${s.sid}`);if(info.musicReady)return;}catch(e){if(e.status!==404)throw e;}s.musicReady=false;save();}
  const file=files.get(s.sid);if(!file)throw Error(`Chọn lại đúng nhạc “${s.title}” để tải tiếp. Không cần tải lại các phần đã có.`);
  $('queueStatus').textContent=`Đang tải nhạc ${s.title}`;
  await upload(file,'goc',s.sid,p=>{$('queueStatus').textContent=`Nhạc ${s.title}: ${p}%`;});
  const info=await api('/api/studio/lease',{sessionId:s.sid});s.expiresAt=info.expiresAt;s.musicReady=true;save();paint();
}
async function ensureClip(s,c){
  if(c.uploaded){try{const info=await api(`/api/studio/session/${c.sid}`);if(info.videoReady&&info.musicReady)return;}catch(e){if(e.status!==404)throw e;}c.uploaded=false;save();}
  await ensureMusic(s);
  const file=files.get(c.sid);if(!file)throw Error(`Chọn lại đúng video “${c.name}” để tải tiếp.`);
  await api('/api/studio/lease',{sessionId:c.sid});
  await api('/api/studio/link-music',{sessionId:c.sid,songSessionId:s.sid});
  c.status='uploading';c.phase='Đang tải video';c.percent=0;save();paint();
  await upload(file,'nhay',c.sid,p=>{c.percent=p;c.phase=`Đang tải video ${p}%`;if(Date.now()-progressPaint>250){progressPaint=Date.now();paint();}});
  const info=await api('/api/studio/lease',{sessionId:c.sid});c.expiresAt=info.expiresAt;c.uploaded=true;c.status='ready';save();paint();
}
function applyTaskResult(c,task,result){
  const same=task.signature===signature(c);
  if(task.action==='analyze'){
    c.analysis=result;
    if(same){c.options.offsetMs=Math.round(result.offsetMs);invalidate(c);}
    c.status='ready';
  }else if(task.action==='render'&&same){c.output={...result,signature:task.signature};c.status='done';}
  else if(task.action==='preview'&&same)c.preview={...result,signature:task.signature,position:task.position};
  c.expiresAt=result.expiresAt||c.expiresAt;c.task=null;c.error=null;c.percent=null;
  if(task.action!=='analyze'&&task.action!=='render')c.status=isApproved(c)?'approved':'ready';
  save();paint();if(c.id===activeClipId)populateEditor();
}
async function follow(c,task){
  const result=await waitTask(c.sid,task.requestId,data=>{c.phase=data.phase;c.percent=data.percent;paint();});
  applyTaskResult(c,task,result);return result;
}
async function execute(s,c,action,position='start'){
  if(busy.has(c.id))throw Error('Video này đang xử lý. Hãy chờ hoàn tất.');
  busy.add(c.id);c.error=null;paint();
  try{
    if(c.task){
      const pending=c.task;
      let info;try{info=await api(`/api/studio/tasks/${c.sid}/${pending.requestId}`);}catch(e){if(e.status!==404)throw e;}
      if(info?.status==='running'||info?.status==='done'){
        const matches=pending.action===action&&pending.position===position&&pending.signature===signature(c);
        const result=await follow(c,pending);
        if(matches)return result;
      }else{c.task=null;save();}
    }
    await ensureClip(s,c);
    const task={requestId:newId(),action,position,signature:signature(c)};
    c.task=task;c.status=action;c.phase='Đang gửi yêu cầu';c.percent=null;save();paint();
    const submitted=await api('/api/studio/tasks',{sessionId:c.sid,requestId:task.requestId,action,position,options:validOptions(c.options)});
    if(submitted.status==='done'){applyTaskResult(c,task,submitted.result);return submitted.result;}
    return await follow(c,task);
  }catch(e){c.error=e.message;c.status='error';save();paint();throw e;}
  finally{busy.delete(c.id);paint();}
}
async function processClip(s,c){try{await execute(s,c,'analyze');}catch(e){message(`${c.name}: ${e.message}`,true);}}
async function preview(position,source=false){
  const loc=locate(activeClipId);if(!loc)return;stopPlayers();
  const {s,c}=loc,expected=signature(c);
  try{
    const cacheKey=c.id+'|'+expected+'|'+position+'|'+source;
    let result=previewMemory.get(cacheKey);
    if(!result || result.expiresAt*1000<Date.now()){result=await execute(s,c,source?'source':'preview',position);previewMemory.set(cacheKey,result);}
    if(c.id!==activeClipId||expected!==signature(c))return;
    const url=mediaURL(result.downloadUrl);if(!url)throw Error('Đường dẫn xem thử không hợp lệ.');
    $('player').loop=$('loopPreview').checked&&!source;
    $('player').src=url;playerState={kind:source?'source':'preview',clipId:c.id,signature:expected,position,sourceStart:result.sourceStart};
    $('playerInfo').textContent=source?`Video gốc nhẹ từ giây ${result.sourceStart.toFixed(2)}. Chưa tính là duyệt nhạc.`:`Bản ghép thật · ${position==='start'?'đầu':position==='middle'?'giữa':'cuối'} bài · từ giây ${result.sourceStart.toFixed(2)}. Bấm phát để kiểm tra.`;
    try{await $('player').play();}catch{} // Autoplay may be blocked; native play remains available.
  }catch(e){message(e.message,true);$('playerInfo').textContent=e.message;}
}
async function exportClip(s,c){if(!isApproved(c))throw Error('Cần duyệt đúng thông số hiện tại trước khi xuất.');return execute(s,c,'render');}
async function runQueue(mode){
  if(queueRunning)return;
  const list=allClips().filter(({c})=>!busy.has(c.id)&&(mode==='analyze'?(!c.analysis||c.error||!c.uploaded):(isApproved(c)&&!currentExport(c))));
  if(!list.length){message(mode==='analyze'?'Các clip đã có kết quả. Bấm Căn lại trên clip nếu muốn phân tích lại.':'Chưa có clip đã duyệt cần xuất.');return;}
  queueRunning=true;queueMode=mode;stopRequested=false;paint();let errors=0,finished=0;
  try{
    for(let i=0;i<list.length;i++){
      if(stopRequested)break;
      const {s,c}=list[i];$('queueStatus').textContent=`${mode==='analyze'?'Tải & căn':'Xuất'} ${i+1}/${list.length}: ${c.name}`;
      try{if(mode==='analyze')await execute(s,c,'analyze');else await exportClip(s,c);}catch(e){errors++;message(`${c.name}: ${e.message} Các clip còn lại vẫn được xử lý.`,true);}
      finished++;
    }
    $('queueStatus').textContent=`${stopRequested?'Đã dừng hàng đợi. ':''}Hoàn tất ${finished-errors}/${list.length} clip.${errors?` ${errors} clip cần thử tiếp.`:''}`;
  }finally{queueRunning=false;queueMode=null;paint();}
}
async function chooseFile(accept){
  return new Promise(resolve=>{const input=$('reselect');input.accept=accept;input.value='';input.onchange=()=>resolve(input.files[0]||null);input.oncancel=()=>resolve(null);input.click();});
}
async function reselectMusic(s){
  const file=await chooseFile('audio/*,video/*');if(!file)return;
  const desc=await fingerprint(file);
  if(s.music&&s.music.hash!==desc.hash)throw Error('Đây không phải đúng tệp nhạc ban đầu. Thêm bài mới nếu là remix/tệp khác để không ghép nhầm.');
  files.set(s.sid,file);s.music=desc;save();paint();message('Đã chọn đúng nhạc. Bấm tải & căn để tiếp tục.');
}
async function reselectClip(c){
  const file=await chooseFile('video/*');if(!file)return;
  const desc=await fingerprint(file);
  if(c.descriptor&&c.descriptor.hash!==desc.hash)throw Error('Tệp này khác video ban đầu. Hãy thêm thành clip mới.');
  files.set(c.sid,file);c.descriptor=desc;save();paint();message('Đã chọn đúng video. Phần tải còn thiếu sẽ được tiếp tục.');
}
function safe(handler){return async event=>{try{await handler(event);}catch(e){message(e.message,true);}};}
async function recover(){
  for(const {c} of allClipsAcrossGroups()){
    if(!c.task){if(!c.uploaded&&c.status==='uploading'){c.status='awaiting_file';c.error='Đã mở lại trang. Chọn lại đúng video để tải tiếp phần còn thiếu.';save();paint();}continue;}
    busy.add(c.id);paint();
    follow(c,c.task).catch(e=>{c.error=e.message;c.status='error';try{save();}catch{}}).finally(()=>{busy.delete(c.id);paint();});
  }
}
function allClipsAcrossGroups(){return store.data.groups.flatMap(g=>allClips(g));}
function downloadDraft(){
  const blob=new Blob([JSON.stringify(store.data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),link=document.createElement('a');
  link.href=url;link.download=`StyleFit_Nhom_${new Date().toISOString().slice(0,10)}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
  message('Bản sao chứa mã truy cập tệp đang giữ trên máy chủ. Giữ riêng tư; đây không phải bản sao của video gốc.');
}

try{
  store=new DraftStore(localStorage);
}catch(e){
  message('Không đọc được bản nháp. Dữ liệu cũ không bị ghi đè. Hãy sao lưu dữ liệu trình duyệt hoặc mở trình duyệt khác. '+e.message,true);
  for(const button of document.querySelectorAll('button,input,select'))button.disabled=true;
  throw e;
}
if(!store.data.groups.length){const g=makeGroup('Tuần '+new Date().toLocaleDateString('vi-VN'));store.data.groups.push(g);store.data.activeGroup=g.id;save();}
$('newGroup').onclick=safe(async()=>{if(store.data.groups.length>=32)throw Error('Đã có 32 nhóm. Sao lưu trước khi tạo thêm.');const name=prompt('Tên nhóm tuần / buổi tập:', 'Tuần '+new Date().toLocaleDateString('vi-VN'));if(name===null)return;const g=makeGroup(name);store.data.groups.push(g);store.data.activeGroup=g.id;store.data.activeSong=null;save();paint();});
$('groupSelect').onchange=()=>{store.data.activeGroup=$('groupSelect').value;store.data.activeSong=null;save();paint();};
$('songList').onclick=e=>{const b=e.target.closest('[data-song]');if(!b)return;store.data.activeSong=b.dataset.song;save();paint();};
$('addSong').onchange=safe(async e=>{
  const g=group();for(const file of Array.from(e.target.files)){
    if(g.songs.length>=20)throw Error('Một nhóm tối đa 20 bài. Hãy tạo nhóm mới.');
    if(!file.size)continue;const s=makeSong(file.name.replace(/\.[^.]+$/,''));s.music=await fingerprint(file);files.set(s.sid,file);g.songs.push(s);store.data.activeSong=s.id;save();
  }e.target.value='';paint();
});
$('renameSong').onclick=()=>{const s=song();if(!s)return;const title=prompt('Tên bài nhạc:',s.title);if(title!==null){s.title=title.trim().slice(0,160)||s.title;save();paint();}};
$('addClips').onchange=safe(async e=>{const s=song(),ca=$('caSelect').value;if(!s)return;for(const file of Array.from(e.target.files)){if(s.clips.length>=60)throw Error('Mỗi bài tối đa 60 clip. Tạo nhóm mới khi cần.');if(!file.size)continue;const desc=await fingerprint(file);if(s.clips.some(c=>c.descriptor?.hash===desc.hash)){message(`Đã có ${file.name} trong bài này; không thêm trùng.`);continue;}const c=makeClip(file,ca);c.descriptor=desc;files.set(c.sid,file);s.clips.push(c);save();}e.target.value='';paint();});
$('musicInfo').onclick=safe(async e=>{const s=song();if(!s)return;if(e.target.closest('[data-music-reselect]'))await reselectMusic(s);if(e.target.closest('[data-renew-song]')){if(!s.musicReady)throw Error('Tải nhạc trước khi gia hạn.');s.expiresAt=(await api('/api/studio/lease',{sessionId:s.sid})).expiresAt;for(const c of s.clips){if(c.uploaded)c.expiresAt=(await api('/api/studio/lease',{sessionId:c.sid})).expiresAt;}save();paint();message('Đã gia hạn tệp nguồn thêm 8 ngày. Bản xuất cũ giữ hạn riêng hiển thị trong phần tải.');}});
$('clipList').onclick=safe(async e=>{const hide=e.target.closest('[data-hide]');if(hide){const {c}=locate(hide.dataset.hide);if(busy.has(c.id)||queueRunning)return;c.hidden=!c.hidden;save();paint();message(c.hidden?'Đã bỏ clip khỏi xử lý, không xóa tệp. Bật Hiện clip đã bỏ để khôi phục.':'Đã khôi phục clip.');return;}let b=e.target.closest('[data-edit]');if(b){openEditor(b.dataset.edit);return;}b=e.target.closest('[data-reselect]');if(b){await reselectClip(locate(b.dataset.reselect).c);return;}b=e.target.closest('[data-process]');if(b){const {s,c}=locate(b.dataset.process);await processClip(s,c);}});
$('stopQueue').onclick=()=>{stopRequested=true;paint();$('queueStatus').textContent='Sẽ dừng sau khi clip hiện tại hoàn tất. Không mất dữ liệu đã xử lý.';};
$('showHidden').onchange=paint;
$('clipCa').onchange=()=>{const c=editorClip();if(c){c.ca=$('clipCa').value;save();paint();populateEditor();}};
$('processAll').onclick=safe(()=>runQueue('analyze'));$('exportAll').onclick=safe(()=>runQueue('render'));
$('closeEditor').onclick=()=>{$('editor').close();stopPlayers();};$('editor').addEventListener('close',stopPlayers);
for(const b of document.querySelectorAll('[data-position]'))b.onclick=()=>preview(b.dataset.position);
$('sourcePreview').onclick=()=>preview('start',true);
for(const b of document.querySelectorAll('[data-nudge]'))b.onclick=()=>setOffset((editorClip()?.options.offsetMs||0)+Number(b.dataset.nudge));
for(const id of ['offset','musicVol','roomVol','trimStart','trimEnd','resolution','zoom','zoomRange'])$(id).addEventListener('input',changeOptions);
$('autoOffset').onclick=()=>setOffset(editorClip()?.analysis?.offsetMs||0);
$('candidates').onclick=e=>{const b=e.target.closest('[data-candidate]');if(b)setOffset(editorClip().analysis.candidates[Number(b.dataset.candidate)].offsetMs);};
$('player').addEventListener('play',()=>{$('musicPlayer').pause();});
$('player').addEventListener('timeupdate',()=>{
  const c=editorClip(),p=playerState,video=$('player');
  if(c&&p?.kind==='preview'&&p.clipId===c.id&&p.signature===signature(c)&&
      !video.paused&&video.currentTime>=Math.min(2,(video.duration||8)/2)&&c.reviewed?.[p.position]!==p.signature){
    c.reviewed||={};c.reviewed[p.position]=p.signature;save();paint();
  }
});
$('player').addEventListener('error',()=>{$('playerInfo').textContent='Trình duyệt chưa phát được tệp này. Khi tải đủ, bấm “Xem video gốc nhẹ” hoặc tạo bản ghép thật.';});
$('musicPlayer').addEventListener('play',()=>$('player').pause());
$('loopPreview').onchange=()=>{$('player').loop=$('loopPreview').checked&&playerState?.kind==='preview';};
$('markVideo').onclick=()=>{$('videoAnchor').value=((playerState?.sourceStart||0)+$('player').currentTime).toFixed(3);};
$('markMusic').onclick=()=>{$('musicAnchor').value=$('musicPlayer').currentTime.toFixed(3);};
$('applyAnchors').onclick=()=>setOffset((Number($('videoAnchor').value)-Number($('musicAnchor').value))*1000);
$('approve').onclick=()=>{const c=editorClip();if(!c||!canApprove(c))return;c.approved=signature(c);c.status='approved';save();paint();message('Đã duyệt. Có thể xuất riêng hoặc xuất toàn bộ clip đã duyệt.');};
$('exportOne').onclick=safe(async()=>{const {s,c}=locate(activeClipId);await exportClip(s,c);message('Xuất xong. Bấm Tải bản xuất hiện tại để lưu về máy.');});
$('zipAll').onclick=safe(async()=>{
  const items=allClips().filter(({c})=>currentExport(c));if(!items.length)return;
  queueRunning=true;queueMode='archive';paint();const sid=items[0].c.sid,requestId=newId();
  try{await api('/api/studio/archive',{sessionId:sid,requestId,files:items.map(({c})=>currentExport(c).filename),names:Object.fromEntries(items.map(({s,c})=>[currentExport(c).filename,friendlyName(s,c)]))});
    const result=await waitTask(sid,requestId,data=>{$('queueStatus').textContent=`${data.phase}${data.percent!=null?' · '+Math.round(data.percent)+'%':''}`;});
    const url=mediaURL(result.downloadUrl);if(!url)throw Error('Đường dẫn ZIP không hợp lệ.');
    const a=document.createElement('a');a.className='button';a.href=url;a.download=result.filename;a.textContent=`↓ Tải ZIP (${size(result.fileSize)})`;message('Đã đóng gói. Bấm nút dưới để tải, không nạp toàn bộ ZIP vào RAM.');$('message').append(document.createElement('br'),a);$('queueStatus').textContent='Đã đóng gói ZIP.';
  }finally{queueRunning=false;queueMode=null;paint();}
});
$('backup').onclick=downloadDraft;
$('restore').onchange=safe(async e=>{const file=e.target.files[0];if(!file)return;if(file.size>5*1024**2)throw Error('Bản nháp quá lớn (tối đa 5 MB).');const imported=JSON.parse(await file.text());if(!confirm('Mở bản sao sẽ thay danh sách nhóm trên thiết bị này. Đã sao lưu danh sách hiện tại chưa?'))return;store.import(imported);files.clear();paint();recover();message('Đã mở bản sao. Tệp còn hạn trên máy chủ sẽ dùng tiếp; tệp thiếu cần chọn lại.');});
$('storageHelp').onclick=()=>message('Bản nháp chỉ ở trình duyệt này, không tự đồng bộ thiết bị. Đừng xóa dữ liệu trang web; dùng Sao lưu nhóm để giữ cấu hình và mã phiên. Khi tải chưa xong mà đóng tab, cần chọn lại đúng file; các lát cắt đã tải vẫn được giữ. Tệp máy chủ tự hết hạn sau 8 ngày; hãy tải video thành phẩm về máy.');
window.addEventListener('storage',e=>{if(e.key===STORAGE_KEY)message('Một tab khác vừa cập nhật nhóm bài. Tải lại trang trước khi chỉnh để tránh ghi đè.',true);});
window.addEventListener('beforeunload',e=>{if(queueRunning||busy.size){e.preventDefault();e.returnValue='';}});
for(const label of document.querySelectorAll('label.button')){label.tabIndex=0;label.setAttribute('role','button');label.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();label.querySelector('input').click();}});}
paint();recover();
