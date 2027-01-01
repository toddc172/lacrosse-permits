const MAX = 8 * 1024 * 1024;
const COOKIE = "inspections_session";
const MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const encoder = new TextEncoder();
const hex = bytes => [...new Uint8Array(bytes)].map(v => v.toString(16).padStart(2, '0')).join('');
const digest = async bytes => hex(await crypto.subtle.digest('SHA-256', bytes));
async function signature(text, secret) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret), {name:'HMAC',hash:'SHA-256'}, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, encoder.encode(text)));
}
function equal(a,b) { if (a.length !== b.length) return false; let x=0; for(let i=0;i<a.length;i++)x|=a.charCodeAt(i)^b.charCodeAt(i);return x===0; }
async function limited(request, max) {
  if (!request.body) return new Uint8Array();
  const reader=request.body.getReader();let length=0;const chunks=[];
  while(true){const {done,value}=await reader.read();if(done)break;length+=value.length;if(length>max){await reader.cancel();throw new Error('size');}chunks.push(value);}
  const bytes=new Uint8Array(length);let offset=0;for(const c of chunks){bytes.set(c,offset);offset+=c.length;}return bytes;
}
export default {async fetch(request,env) {
  const headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
    'Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"};
  const send=(value,status=200,extra={})=>new Response(JSON.stringify(value),{status,headers:{...headers,'Content-Type':'application/json',...extra}});
  if(!env.FILES || !env.UPLOAD_PASSWORD || env.UPLOAD_PASSWORD.length<16 || !env.SESSION_SECRET || env.SESSION_SECRET.length<32)return send({error:'Setup is incomplete.'},503);
  const url=new URL(request.url);
  if(url.protocol!=='https:' && url.hostname!=='localhost')return send({error:'HTTPS required.'},400);
  if(request.method!=='GET' && request.headers.get('Origin')!==url.origin)return send({error:'Request origin rejected.'},403);
  try {
    if(url.pathname==='/' && request.method==='GET')return new Response(PAGE,{headers:{...headers,'Content-Type':'text/html; charset=utf-8'}});
    if(url.pathname==='/login' && request.method==='POST'){
      const body=JSON.parse(new TextDecoder().decode(await limited(request,2048)));
      if(typeof body.password!=='string' || !equal(await digest(encoder.encode(body.password)),await digest(encoder.encode(env.UPLOAD_PASSWORD))))return send({error:'Sign-in failed.'},401);
      const expires=String(Math.floor(Date.now()/1000)+8*3600);const token=expires+'.'+await signature("restaurant-inspections:"+expires,env.SESSION_SECRET);
      return send({ok:true},200,{'Set-Cookie':`${COOKIE}=${token}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=28800`});
    }
    const token=(request.headers.get('Cookie')||'').split(';').map(s=>s.trim()).find(s=>s.startsWith(COOKIE+'='))?.slice(COOKIE.length+1)||'';
    const match=/^(\d+)\.([a-f0-9]{64})$/.exec(token);const now=Math.floor(Date.now()/1000);
    if(!match || Number(match[1])<=now || Number(match[1])>now+28800 || !equal(match[2],await signature("restaurant-inspections:"+match[1],env.SESSION_SECRET)))return send({error:'Sign in to continue.'},401);
    if(url.pathname==='/logout' && request.method==='POST')return send({ok:true},200,{'Set-Cookie':`${COOKIE}=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0`});
    if(url.pathname==='/files' && request.method==='GET'){
      const status=await env.FILES.get('control:status','json')||{};let cursor;const files=[];let pages=0;
      do{if(++pages>100)return send({error:'Upload history capacity reached. Ask the editor to review.'},503);const page=await env.FILES.list({prefix:'uploads/',cursor});for(const key of page.keys){const m=key.metadata;if(m)files.push({...(status.files?.[m.id]||{state:'stored',message:'Queued for the next publishing run.'}),id:m.id,name:m.name,uploaded_at:m.uploaded_at});}cursor=page.list_complete?undefined:page.cursor;}while(cursor);
      return send({files:files.sort((a,b)=>b.uploaded_at.localeCompare(a.uploaded_at)),last_run:status.last_run||null});
    }
    if(url.pathname==='/upload' && request.method==='POST'){
      let name;
      try{name=decodeURIComponent(request.headers.get('X-Filename')||'');}catch{return send({error:'Invalid filename.'},400);}
      if(!/\.xlsx$/i.test(name)||encoder.encode(name).length>220||name!==name.normalize('NFC')||/[/\\\x00-\x1f\x7f]/.test(name)||name.trim()!==name||name.startsWith('.'))return send({error:'Use the original .xlsx filename.'},400);
      if(request.headers.get('Content-Type')!==MEDIA)return send({error:'Select the original .xlsx file using this upload page.'},400);
      const raw=await limited(request,MAX);
      if(raw.length<22 || raw[0]!==80 || raw[1]!==75 || raw[2]!==3 || raw[3]!==4)return send({error:'An original .xlsx workbook is required.'},400);
      const sha256=await digest(raw);const id=await digest(encoder.encode(name+'\n'+sha256));
      const key='uploads/'+id;
      if(await env.FILES.get('removed/'+id))return send({error:'This rejected upload was removed. Ask the editor to review it.'},409);
      const exists=await env.FILES.get(key,'arrayBuffer');if(exists)return send({ok:true,duplicate:true,id});
      const metadata={schema_version:1,id,name,bytes:raw.length,sha256,uploaded_at:new Date().toISOString(),media_type:MEDIA};
      await env.FILES.put(key,raw,{metadata});return send({ok:true,id});
    }
    // Retain originals; publishing and uploader status are separate.
    // Old browser tabs may still show a removal button; block the request here.
    if(url.pathname==='/delete' && request.method==='POST'){
      return send({error:'File removal is disabled. Uploaded source files are retained; ask the editor to review rejected files.'},403);
    }
    return send({error:'Not found.'},404);
  }catch(e){if(e.message==='size')return send({error:'File exceeds the supported size.'},413);return send({error:'The request could not be completed. Check the file and retry.'},400);}
}};
