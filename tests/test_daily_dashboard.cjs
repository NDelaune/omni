"use strict";
// Exercise the actual home-panel code with synthetic workspace/API results.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const src = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const fn = src.slice(src.indexOf("function dailyActionPanel()"), src.indexOf("function homePage()"));
const make = (type, ...children) => ({
  type, children, isConnected: true, setAttribute() {},
  replaceChildren(...next) { this.children = next; },
});
const flatten = v => typeof v === "object" ? flatten(v.children) : String(v);
function walk(v) {
  if (Array.isArray(v)) return v.map(walk).join(" ");
  if (v && typeof v === "object") return walk(v.children);
  return String(v);
}
async function render(stores, review, reject = false, detached = false) {
  const calls = [];
  let inventory;
  const context = {
    state: { sources: [{warning: "check"}, {}], invitations: [{id: 17}] },
    box(type, ...cs) { const b = make(type, ...cs); if (type === "daily-inventory") inventory = b; return b; },
    node: (tag, value) => make(tag, value),
    btn: (label, action) => make("button", label),
    metric: (label, value) => make("metric", label, value),
    panel: (label, ...cs) => make("panel", label, ...cs),
    navigate() {}, refresh() {}, stockReview() {},
    async api(path, body) {
      calls.push({path, body});
      if (path === "inventory-stores") return {stores};
      if (reject) throw new Error("Network unavailable");
      return review;
    }
  };
  const panel = vm.runInNewContext(fn + "\ndailyActionPanel()", context);
  if (detached) inventory.isConnected = false;
  await new Promise(resolve => setImmediate(resolve));
  return {text:walk(panel), calls};
}
async function exerciseLargeLab(){
  // Use the actual modal code, fake server states, and a minimal DOM.
  const code=src.slice(src.indexOf("function largeUploadLab()"),src.indexOf("\nfunction ",src.indexOf("function largeUploadLab()")+1));
  const calls=[];
  const controls=[];
  const cap=500*1024*1024;
  const chunk=2*1024*1024;
  const base={id:"a".repeat(32),name:"fiction.csv",size:cap,received:cap};
  let jobs=[
    {...base,state:"running",phase:"write_xlsx",rows_processed:129},
    {...base,id:"b".repeat(32),state:"cancelled",received:chunk},
    {...base,id:"c".repeat(32),state:"failed"},
    {...base,id:"d".repeat(32),state:"complete",result:{rows:42,columns:4,data_values:168,xlsx_sheets:2,xlsx_bytes:4,source_unchanged:true,sqlite_and_xlsx_exact:true,json_exact:true,source_sha256:"5".repeat(64),row_digest:"6".repeat(64),xlsx_sha256:"7".repeat(64),sqlite_sha256:"8".repeat(64),json_sha256:"9".repeat(64)}}
  ];
  let root;
  let pick;
  let throttled=false;
  let chunkCounter=0;
  let nativeShort=false;
  let nativeWrites=[];
  let nativeSaved=[];
  let nativeCloses=0;
  let nativeAborts=0;
  const dom=(type,value,cls)=>({
    type,children:[value],className:cls,isConnected:true,
    setAttribute(){},append(...next){this.children.push(...next);},
    replaceChildren(...next){this.children=next;},
    get textContent(){return this.children[0];},set textContent(v){this.children=[v];}
  });
  const labContext={
    node(type,value,cls){const e=dom(type,value,cls);if(type==="input"){pick=e;e.files=[];}return e;},
    box(type,...cs){const e=dom("div",null,type);e.replaceChildren(...cs);return e;},
    btn(label,action){const e=dom("button",label);e.action=action;controls.push(e);return e;},
    panel(label,...cs){const e=dom("panel",label);e.append(...cs);return e;},
    field(label,p){const e=dom("label",label);e.append(p);return e;},
    modal(...children){root=dom("modal",null);root.replaceChildren(...children);},
    $(){return {open:true};},clearTimeout(){},setTimeout(callback,ms){if(ms===1000)queueMicrotask(callback);return 1;},
    crypto:require("node:crypto").webcrypto,btoa:str=>Buffer.from(str,"binary").toString("base64"),
    TransformStream,window:{confirm:()=>true,
      async showSaveFilePicker(options){
        assert.equal(options.suggestedName,"omni-large-dddddddd.xlsx");
        nativeWrites=[];
        return {async createWritable(){
          return new WritableStream({
            write(data){nativeWrites.push(...data);},
            close(){nativeCloses++;nativeSaved=nativeWrites.slice();},
            abort(){nativeAborts++;nativeWrites=[];}
          });
        }};
      }
    },
    notice(e){throw Error(e)},
    async api(path,body,download){
      calls.push({path,body,download});
      if(path==="large-files")return {cap_bytes:cap,chunk_bytes:chunk,max_jobs_per_user:2,jobs};
      if(path==="large-files-download"){
        assert.equal(download,"stream");
        assert.equal(body.job,"d".repeat(32));assert.equal(body.format,"xlsx");
        return {body:new ReadableStream({start(controller){
          controller.enqueue(Uint8Array.of(1,2));
          controller.enqueue(nativeShort?Uint8Array.of(3):Uint8Array.of(3,4));
          controller.close();
        }})};
      }
      if(path==="large-files-create"){return {...base,name:body.name,size:body.size};}
      if(path==="large-files-append"){
        if(!throttled){throttled=true;const e=Error("Paced");e.status=429;e.retryAfter=1;throw e;}
        assert.equal(body.index,chunkCounter++);
        return {received:4,size:4};
      }
      if(path==="large-files-cancel"){jobs=jobs.map(j=>j.id===body.job?{...j,state:"cancelling"}:j);return {};}
      if(path==="large-files-retry"){jobs=jobs.map(j=>j.id===body.job?{...j,state:j.received<j.size?"uploading":"queued"}:j);return {};}
      throw Error("Unexpected API call: "+path);
    }
  };
  vm.runInNewContext(code+"\nlargeUploadLab()",labContext);
  await new Promise(resolve=>setImmediate(resolve));
  let rendered=walk(root);
  assert.match(rendered,/Up to 500 MiB/);
  assert.match(rendered,/2 MiB checked chunks/);
  assert.match(rendered,/129 rows processed in current phase/);
  assert.match(rendered,/Conversion receipt/);
  assert.match(rendered,/42 rows \| 4 columns \| 168 values \| 2 Excel sheet/);
  assert.match(rendered,/Verified exact Excel, SQLite and JSON readback/);
  assert.match(rendered,/Original SHA-256/);
  assert.match(rendered,new RegExp("5".repeat(64)));
  assert.match(rendered,new RegExp("9".repeat(64)));
  const cancel=controls.find(e=>e.textContent==="Cancel job");
  await cancel.action();
  assert.equal(calls.find(c=>c.path==="large-files-cancel").body.job,base.id);
  rendered=walk(root);
  assert.match(rendered,/Waiting for the worker to stop safely/);
  // Controls are rebuilt, so click the newly rendered retry button.
  const retry=controls.filter(e=>e.textContent==="Retry job").at(-2);
  await retry.action();
  assert.equal(calls.find(c=>c.path==="large-files-retry").body.job,"b".repeat(32));
  assert.match(walk(root),/Resume same file/);
  // Boundary enforced from server response, not a static old 100 MiB limit.
  pick.files=[{size:cap+1,name:"too-big.csv"}];
  await assert.rejects(()=>controls.find(e=>e.textContent==="Start new chunked upload").action(),/up to 500 MiB/);
  assert.equal(calls.some(c=>c.path==="large-files-create"),false);
  // A deliberately rate-limited chunk must be retried with the identical checksum and data.
  pick.files=[{size:4,name:"tiny.csv",slice(){return {arrayBuffer:async()=>Uint8Array.from([1,2,3,4]).buffer};}}];
  await controls.find(e=>e.textContent==="Start new chunked upload").action();
  const attempts=calls.filter(c=>c.path==="large-files-append");
  assert.equal(attempts.length,2);
  assert.deepEqual(attempts[0].body,attempts[1].body);
  assert.match(walk(root),/Verified 1 \/ 1 chunks/);
  console.log("Large upload lab: dynamic capacity, progress, verified receipt, cancellation, retry, oversized rejection and throttled chunk replay passed.");
  // Direct-to-disk branch: real Web Streams with a mocked atomic file picker.
  const download=controls.filter(e=>e.textContent==="Download Excel").at(-1);
  await download.action();
  assert.deepEqual(nativeSaved,[1,2,3,4]);
  assert.equal(nativeCloses,1);assert.equal(nativeAborts,0);
  assert.match(walk(root),/Saved verified xlsx download/);
  nativeShort=true;
  await assert.rejects(()=>download.action(),/Download ended early/);
  assert.equal(nativeCloses,1);assert.equal(nativeAborts,1);
  assert.deepEqual(nativeSaved,[1,2,3,4],"truncated retry must not replace the verified saved file");
  assert.deepEqual(nativeWrites,[],"truncated retry must abort its staged writes");
  console.log("Native download Web Streams: exact bytes committed; short response rejected and staged sink aborted.");
}

(async () => {
  const sample = {summary:{rows:20,out:4,low:5,overdue:3,flagged:10},cutoff:"2026-12-15"};
  let r = await render([{id:2,name:"Demo"}], sample);
  assert.match(r.text, /Out of stock 4 Low stock 5 Overdue counts 3/);
  assert.match(r.text, /10 distinct store\/item counts need attention/);
  assert.match(r.text, /1 saved file has an import warning/);
  assert.match(r.text, /1 pending sharing invitation/);
  assert.match(r.text, /2026-12-15/);
  assert.equal(r.calls[1].path,"stock-review");
  assert.equal(r.calls[1].body.days,7);
  r = await render([], sample);
  assert.match(r.text, /No stores available/);
  assert.equal(r.calls.length, 1);
  r = await render([{id:2}], sample, true);
  assert.match(r.text, /totals are unavailable/);
  assert.doesNotMatch(r.text, /Out of stock 0/);
  r = await render([{id:2}], sample, false, true);
  assert.doesNotMatch(r.text,/Out of stock 4/);
  assert.equal(r.calls.length,1);
  r = await render([{id:2}],{summary:{rows:0,out:0,low:0,overdue:0,flagged:0},cutoff:"2026-12-15"});
  assert.match(r.text,/no saved item counts yet/);
  r = await render([{id:2}],{summary:{rows:1,out:0,low:0,overdue:0,flagged:0},cutoff:"2026-12-15"});
  assert.match(r.text,/No saved counts need attention/);
  console.log("Daily dashboard: 6 synthetic scenarios passed.");
  await exerciseLargeLab();
})().catch(error => { console.error(error); process.exitCode=1; });
