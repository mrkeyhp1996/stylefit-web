/* Pure workflow helpers shared by the browser and dependency-free regression tests. */
export const STORAGE_KEY = 'stylefit.weekly-studio.v1';
export const sidOK = x => typeof x === 'string' && /^[a-zA-Z0-9]{12,80}$/.test(x);
export const newId = () => crypto.randomUUID().replaceAll('-', '');
export const newSession = () => 'st' + newId();
export const defaults = () => ({offsetMs:0, musicVol:100, roomVol:0, trimStart:0, trimEnd:null,
  resolutionMode:'original', zoomEnabled:0, zoomSpeed:20, zoomRange:20});
export function validOptions(input={}) {
  const out=defaults();
  for (const key of Object.keys(out)) {
    if (key==='resolutionMode') out[key]=input[key]==='tiktok_1080p'?'tiktok_1080p':'original';
    else if (key==='trimEnd' && (input[key]===null || input[key]===undefined || input[key]==='')) out[key]=null;
    else if (Number.isFinite(Number(input[key])) && input[key]!==undefined) out[key]=Number(input[key]);
  }
  out.offsetMs=Math.round(Math.max(-86400000,Math.min(86400000,out.offsetMs)));
  out.musicVol=Math.max(0,Math.min(100,out.musicVol)); out.roomVol=Math.max(0,Math.min(100,out.roomVol));
  out.trimStart=Math.max(0,out.trimStart);out.zoomEnabled=out.zoomEnabled?1:0;
  return out;
}
export const signature = clip => JSON.stringify({sid:clip.sid,options:validOptions(clip.options)});
export const isApproved = clip => clip.approved===signature(clip);
export const currentExport = clip => clip.output?.signature===signature(clip) && (!clip.output.expiresAt || clip.output.expiresAt*1000>Date.now()) ? clip.output : null;
export function invalidate(clip) {clip.approved=null;clip.reviewed={};clip.preview=null;}
export function makeGroup(name) {
  return {id:newId(),name:String(name).trim().slice(0,100)||'Buổi tập mới',createdAt:Date.now(),songs:[]};
}
export function makeSong(title) {
  return {id:newId(),title:String(title).slice(0,160),sid:newSession(),music:null,musicReady:false,expiresAt:0,clips:[]};
}
export function makeClip(file,ca) {
  return {id:newId(),sid:newSession(),name:file.name,ca,descriptor:null,uploaded:false,expiresAt:0,
    status:'awaiting_file',options:defaults(),analysis:null,approved:null,reviewed:{},preview:null,output:null,task:null};
}
export function canApprove(clip) {
  if (!clip.uploaded) return false;
  const sig=signature(clip);
  const positions=clip.analysis?.needsReview && (clip.analysis?.danceDuration||0)>=24 ? ['start','middle','end'] : ['start'];
  return positions.every(pos=>clip.reviewed?.[pos]===sig);
}
export function mediaURL(url) {
  return typeof url==='string' && /^\/exports\/StyleFit_(Synced|BuoiTap)_[a-zA-Z0-9_]+\.(mp4|zip)(\?download=1)?$/.test(url) ? url : null;
}
export function normalizeStore(raw) {
  if (!raw || raw.schema!==1 || !Array.isArray(raw.groups) || raw.groups.length>32) throw Error('Bản nháp không đúng định dạng hoặc quá 32 nhóm.');
  const data=JSON.parse(JSON.stringify(raw));
  data.revision=Number.isInteger(data.revision)?data.revision:0;
  for (const g of data.groups) {
    if (typeof g.id!=='string'||!Array.isArray(g.songs)||g.songs.length>20) throw Error('Nhóm bài không hợp lệ.');
    g.name=String(g.name||'Buổi tập').slice(0,100);
    for (const s of g.songs) {
      if (!sidOK(s.sid)||!Array.isArray(s.clips)||s.clips.length>60) throw Error('Bài nhạc không hợp lệ.');
      s.title=String(s.title||'Bài nhạc').slice(0,160);
      for (const c of s.clips) {
        if (!sidOK(c.sid)) throw Error('Phiên video không hợp lệ.');
        c.name=String(c.name||'Video').slice(0,200);c.options=validOptions(c.options);
        c.ca=String(c.ca||'Ca 1').slice(0,40);c.hidden=Boolean(c.hidden);
        const review=c.reviewed;
        c.reviewed={};
        for(const position of ['start','middle','end']){
          if(typeof review?.[position]==='string' && review[position].length<4096)c.reviewed[position]=review[position];
        }
        if(c.analysis){
          if(typeof c.analysis!=='object'||!Number.isFinite(c.analysis.offsetMs)||!Number.isFinite(c.analysis.danceDuration))throw Error('Kết quả phân tích trong bản sao không hợp lệ.');
          if(!Array.isArray(c.analysis.candidates))c.analysis.candidates=[];
          c.analysis.candidates=c.analysis.candidates.filter(x=>Number.isFinite(x?.offsetMs)).slice(0,3);
          if(!Array.isArray(c.analysis.checkpoints))c.analysis.checkpoints=[];
          c.analysis.checkpoints=c.analysis.checkpoints.slice(0,3);
        }
        for (const key of ['preview','output']) {
          if (c[key] && !mediaURL(c[key].downloadUrl)) c[key]=null;
        }
        if(c.task && (!/^[a-f0-9]{32}$/.test(c.task.requestId)||!['analyze','preview','render','source'].includes(c.task.action))) c.task=null;
      }
    }
  }
  return data;
}
export class DraftStore {
  constructor(storage) {
    this.storage=storage;
    const saved=storage.getItem(STORAGE_KEY);
    this.data=saved?normalizeStore(JSON.parse(saved)):{schema:1,revision:0,groups:[],activeGroup:null,activeSong:null};
    this.revision=this.data.revision;
  }
  save() {
    const current=this.storage.getItem(STORAGE_KEY);
    if(current && JSON.parse(current).revision!==this.revision) throw Error('Một tab khác vừa sửa nhóm bài. Tải lại trang để tránh ghi đè.');
    const next={...this.data,revision:this.revision+1};
    this.storage.setItem(STORAGE_KEY,JSON.stringify(next));
    this.data.revision=next.revision;this.revision=next.revision;
  }
  import(data) {
    const checked=normalizeStore(data);
    checked.revision=this.revision;this.data=checked;this.save();
  }
}
export async function fingerprint(file) {
  const n=128*1024;
  const offsets=[0,Math.max(0,Math.floor(file.size/2)-n/2),Math.max(0,file.size-n)];
  const parts=await Promise.all(offsets.map(x=>file.slice(x,x+n).arrayBuffer()));
  const info=new TextEncoder().encode(`${file.size}`);
  const merged=new Uint8Array(parts.reduce((n,b)=>n+b.byteLength,info.byteLength));
  merged.set(info);let pos=info.byteLength;
  for(const b of parts){merged.set(new Uint8Array(b),pos);pos+=b.byteLength;}
  const sum=await crypto.subtle.digest('SHA-256',merged);
  return {name:file.name,size:file.size,lastModified:file.lastModified,hash:Array.from(new Uint8Array(sum),x=>x.toString(16).padStart(2,'0')).join('')};
}
export async function api(path,body,method=body?'POST':'GET') {
  let response;
  try {response=await fetch(path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(30000)});}
  catch {throw Error('Mất kết nối. Dữ liệu đã tải vẫn được giữ; hãy thử tiếp khi có mạng.');}
  let data;try{data=await response.json();}catch{throw Error(`Máy chủ chưa trả lời được (HTTP ${response.status}).`);}
  if(!response.ok) throw Object.assign(Error(typeof data.detail==='string'?data.detail:`Không xử lý được yêu cầu (HTTP ${response.status}).`),{status:response.status});
  return data;
}
export async function upload(file,type,sid,onProgress=()=>{}) {
  if(!file || !file.size) throw Error('Chọn tệp không rỗng trước khi tải.');
  const size=3*1024**2,total=Math.ceil(file.size/size);
  if(total>1024) throw Error('Tệp vượt quá 3 GiB. Hãy cắt ngắn trước khi tải.');
  await api('/api/studio/lease',{sessionId:sid});
  const status=await api(`/api/upload_status?sessionId=${sid}&fileType=${type}`);
  if(status.completed){onProgress(100);return;}
  const done=new Set(status.uploadedChunks),queue=Array.from({length:total},(_,i)=>i).filter(i=>!done.has(i));
  let failure;
  async function worker(){
    while(queue.length && !failure){
      const i=queue.shift();let success=false;
      for(let attempt=0;attempt<5&&!success;attempt++){
        try {
          const fd=new FormData();
          for(const [k,v] of Object.entries({sessionId:sid,fileType:type,fileName:file.name,chunkIndex:i,totalChunks:total}))fd.append(k,String(v));
          fd.append('chunk',file.slice(i*size,Math.min(file.size,(i+1)*size)),file.name);
          const res=await fetch('/api/upload_chunk',{method:'POST',body:fd,signal:AbortSignal.timeout(120000)});
          if(!res.ok){let d;try{d=await res.json();}catch{};throw Error(typeof d?.detail==='string'?d.detail:`Tải lỗi HTTP ${res.status}`);}
          const d=await res.json();if(!d.ok)throw Error('Máy chủ chưa lưu được lát cắt.');success=true;
        }catch(e){if(attempt===4){failure=e;break;}await new Promise(r=>setTimeout(r,Math.min(5000,1000*2**attempt)));}
      }
      if(success){done.add(i);onProgress(Math.round(done.size/total*100));}
    }
  }
  await Promise.allSettled(Array.from({length:Math.min(3,queue.length)},worker));
  if(failure)throw failure;
  const complete=await api(`/api/upload_status?sessionId=${sid}&fileType=${type}`);
  if(!complete.completed)throw Error('Chưa ghép đủ lát cắt. Hãy thử tiếp, không cần tải lại toàn bộ.');
  onProgress(100);
}
export async function waitTask(sid,rid,onUpdate=()=>{}) {
  let failures=0;
  const deadline=Date.now()+40*60*1000;
  while(Date.now()<deadline){
    let data;
    try{data=await api(`/api/studio/tasks/${sid}/${rid}`);failures=0;}
    catch(error){if(error.status===404 || ++failures>=8)throw error;await new Promise(r=>setTimeout(r,1500));continue;}
    onUpdate(data);
    if(data.status==='done')return data.result;
    if(data.status!=='running')throw Error(data.detail||data.phase||'Tác vụ bị gián đoạn. Hãy thử tiếp.');
    await new Promise(r=>setTimeout(r,1000));
  }
  throw Error('Xử lý quá lâu. Có thể mở lại nhóm và thử tiếp, dữ liệu đã tải không bị mất.');
}
