"use strict";
const $ = (selector) => document.querySelector(selector);
const node = (tag, content, cls) => {
  const el = document.createElement(tag);
  if (content != null) el.textContent = content;
  if (cls) el.className = cls;
  return el;
};
const box = (cls, ...items) => {
  const e = node("div", null, cls);
  e.append(...items);
  return e;
};
const btn = (label, action, cls = "") => {
  const el = node("button", label, cls);
  el.onclick = async () => {
    el.disabled = true;
    try {
      await action();
    } catch (e) {
      notice(e.message);
    } finally {
      el.disabled = false;
    }
  };
  return el;
};
const field = (label, control) => {
  const e = node("label", label);
  e.append(control);
  return e;
};
const input = (value = "", type = "text") => {
  const e = node("input");
  e.type = type;
  e.value = value;
  return e;
};
const select = (options, value) => {
  const e = node("select");
  for (const [v, label] of options) {
    const o = node("option", label);
    o.value = v;
    e.add(o);
  }
  e.value = value;
  return e;
};
const date = (s) => (s ? new Date(s).toLocaleString() : "Not supplied");
const qty = (v) => (v == null ? "Unknown" : String(v));
const tabs = [
  "Home",
  "Sources",
  "Inventory",
  "Reconciliation",
  "Explore",
  "Cross-reference",
  "Exceptions",
  "Reports",
  "Help",
];
const tabLabels = { Home: "Start here", Sources: "My files", Inventory: "Store inventory", Reconciliation: "Check orders", Explore: "Find information", "Cross-reference": "Match item codes", Exceptions: "Fix issues", Reports: "Reports", Help: "Help & practice" };
let state,
  active = tabs[0],
  filter = "All",
  search = "",
  token = sessionStorage.getItem("omni.key") || "";
if (/^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
  token = location.hash.slice(1);
  history.replaceState(null, "", location.pathname);
  sessionStorage.setItem("omni.key", token);
}
const notice = (s) => {
  const msg = $("#message");
  msg.textContent = s;
  if ($("dialog").open) {
    let err = $("#modal .alert");
    if (!err) {
      err = node("p", null, "alert");
      $("#modal").prepend(err);
    }
    err.textContent = s;
  }
};
async function api(path, body, download = false) {
  const opts = {
    headers: { Authorization: "Bearer " + token },
    cache: "no-store",
  };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch("/api/" + path, opts);
  if (!r.ok) {
    let msg = "Request failed";
    try {
      msg = (await r.json()).error;
    } catch {}
    const error = Error(msg);
    error.status = r.status;
    error.retryAfter = Number(r.headers.get("Retry-After")) || 1;
    throw error;
  }
  if (download === "stream") return r;
  return download ? r.blob() : r.json();
}
async function download(path, name) {
  const url = URL.createObjectURL(await api(path, undefined, true));
  const a = node("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function grid(headers, rows) {
  const t = node("table"),
    h = node("tr");
  for (const label of headers) h.append(node("th", label));
  const head = node("thead");
  head.append(h);
  t.append(head);
  const body = node("tbody");
  for (const row of rows) {
    const tr = node("tr");
    for (const value of row) {
      const td = node("td");
      if (value instanceof Node) td.append(value);
      else td.textContent = value ?? "Not supplied";
      tr.append(td);
    }
    body.append(tr);
  }
  t.append(body);
  return box("wrap", t);
}
function modal(...content) {
  $("#modal").replaceChildren(...content);
  const heading = $("#modal h2");
  if (heading) {
    heading.id = "dialog-title";
    $("dialog").removeAttribute("aria-label");
    $("dialog").setAttribute("aria-labelledby", "dialog-title");
  } else {
    $("dialog").removeAttribute("aria-labelledby");
    $("dialog").setAttribute("aria-label", "Omni details");
  }
  if (!$("dialog").open) $("dialog").showModal();
}
$("#close").onclick = () => $("dialog").close();
$(".skip-link").onclick = (event) => { event.preventDefault(); $("#page").focus(); };
function title(name, desc, ...actions) {
  return box(
    "top",
    box("", node("h1", name), node("p", desc)),
    box("actions", ...actions),
  );
}
function metric(label, value, cls = "") {
  return box("metric " + cls, node("span", label), node("strong", value));
}
function panel(name, ...parts) {
  return box("panel", node("h2", name), ...parts);
}
async function refresh() {
  state = await api("workspace");
  render();
}
async function navigate(tab) {
  active = tab;
  notice("");
  $("#page").replaceChildren();
  await refresh();
  $("#page").focus();
}
function render() {
  $("#lock-workspace").hidden = false;
  $("#lock-workspace").onclick = () => {
    sessionStorage.removeItem("omni.key");
    token = "";
    location.replace(location.pathname);
  };
  $("#identity").textContent = state.tenant + " · " + state.user;
  $("#edition").textContent = state.shared
    ? "Shared workspace"
    : "Local edition";
  $("#crumb").textContent = tabLabels[active];
  $("nav").replaceChildren(
    ...tabs.map((t) => {
      const b = btn(tabLabels[t], () => navigate(t), active === t ? "active" : "");
      if (t === active) b.setAttribute("aria-current", "page");
      return b;
    }),
  );
  const content = {
    Home: homePage,
    Help: helpPage,
    Reconciliation: dashboard,
    Sources: sources,
    Inventory: inventoryPage,
    Explore: explore,
    "Cross-reference": cross,
    Exceptions: exceptions,
    Reports: reports,
  }[active]();
  $("#page").replaceChildren(...content);
}
function countSteps() {
  const steps = node("ol", null, "steps");
  for (const [label, detail] of [
    ["Choose your store", "Pick the store where you counted the items."],
    ["Check your file", "Choose a spreadsheet and preview the item codes and quantities."],
    ["Save counts", "Check the store and date before saving. Missing items stay unchanged."],
  ]) {
    const item = node("li");
    item.append(node("strong", label), node("span", detail));
    steps.append(item);
  }
  return steps;
}
function taskCard(label, detail, action, primary = false) {
  return box("task-card" + (primary ? " task-primary" : ""),
    node("h2", label), node("p", detail),
    btn(label, action, primary ? "accent" : ""));
}
function dailyActionPanel() {
  // The workspace response is already scoped to the signed-in user.
  const filesWithWarnings = state.sources.filter((source) => source.warning).length;
  const invitations = state.invitations.length;
  const files = box("daily-files",
    node("h3", "Files to check"),
    node("p", filesWithWarnings + " saved " + (filesWithWarnings === 1 ? "file has" : "files have") + " an import warning."),
    node("p", invitations + " pending " + (invitations === 1 ? "sharing invitation" : "sharing invitations") + "."),
    btn("Review my files", () => navigate("Sources")));
  const inventory = box("daily-inventory", node("p", "Checking your stores..."));
  inventory.setAttribute("aria-live", "polite");
  // Re-render only this still-mounted panel; navigation can replace it while waiting.
  const load = async () => {
    try {
      const { stores } = await api("inventory-stores");
      if (!inventory.isConnected) return;
      if (!stores.length) {
        inventory.replaceChildren(
          node("h3", "No stores available"),
          node("p", "There are no stores assigned to this workspace yet."),
          btn("Open store inventory", () => navigate("Inventory")));
        return;
      }
      const review = await api("stock-review", {store: null, flag: "any", days: 7, offset: 0});
      if (!inventory.isConnected) return;
      const summary = review.summary;
      inventory.replaceChildren(
        node("h3", "Inventory attention"),
        box("metrics",
          metric("Out of stock", summary.out, summary.out ? "short" : ""),
          metric("Low stock", summary.low, summary.low ? "review" : ""),
          metric("Overdue counts", summary.overdue, summary.overdue ? "review" : "")),
        node("p", summary.rows === 0 ? "There are no saved item counts yet."
          : summary.flagged === 0 ? "No saved counts need attention under these filters."
          : summary.flagged + " distinct store/item counts need attention."),
        node("p", "Based on saved counts in your accessible stores. Overdue means last counted on or before " + review.cutoff + ". One count may have several flags."),
        btn("Open stock review", () => stockReview(stores), "accent"));
    } catch (e) {
      if (!inventory.isConnected) return;
      inventory.replaceChildren(
        node("h3", "Could not check inventory"),
        node("p", "The totals are unavailable. Retry rather than assuming there are no issues."),
        btn("Retry inventory check", load));
    }
  };
  // API continuation yields until the returned element is mounted by render().
  load();
  return panel("Today's actions",
    node("p", "See what needs attention before you start. These are saved observations, not a live stock feed."),
    btn("Refresh dashboard", refresh),
    inventory,
    files);
}
function homePage() {
  return [
    title("Welcome to Omni", "Choose what you want to do. You do not need to know SQL or work with databases."),
    dailyActionPanel(),
    box("task-grid",
      taskCard("Open store inventory", "Record stock counts, find items and check what is running low.", () => navigate("Inventory"), true),
      taskCard("Import a file", "Keep your spreadsheets and approved exports together in one place.", () => navigate("Sources")),
      taskCard("Find information", "Search files that you have access to.", () => navigate("Explore")),
    ),
    box("panel getting-started",
      node("h2", "Taking inventory? Three steps."),
      countSteps(),
      node("p", "Nothing is added to your inventory until you save the reviewed counts."),
      btn("Show me how", () => navigate("Help"))),
    box("panel",
      node("h2", "Working with purchase orders?"),
      node("p", "Check orders, investigate missing information and open reports using the menu. These tools are separate from store counts."),
      btn("Check orders", () => navigate("Reconciliation"))),
  ];
}
function helpPage() {
  return [
    title("Help & practice", "Start with a small spreadsheet and learn at your own pace."),
    panel("How to record stock", countSteps(),
      btn("Open store inventory", () => navigate("Inventory"), "accent")),
    panel("What should my spreadsheet look like?",
      node("p", "These are example items, not real inventory. Keep item codes as text so their leading zeros are preserved."),
      grid(["Item code", "Item name", "Quantity on hand"], [["00042", "Cable ties", "12"], ["00071", "Labels", "0"]]),
      node("p", "A zero means you counted none. An item missing from your file does not mean zero."),
      node("p", "If you are training, use a separate test workspace and fictional data, not your store's real records.")),
    panel("What do these words mean?",
      node("p", "Item code (SKU): the number or barcode that identifies your product."),
      node("p", "Preview: see what Omni will use before you save."),
      node("p", "Low stock: a count at or below the item's chosen low-stock level."),
      node("p", "Reference file: a file you keep and search without using it for purchasing calculations.")),
    panel("Need to find a saved file?",
      node("p", "Choose My files, then enter a name in the search box. You can inspect records or download a copy of the original file you can access."),
      btn("Open my files", () => navigate("Sources"))),
  ];
}
function evidence(items) {
  return items.map((e) => {
    const f = e.fields;
    const card = box(
      "evidence",
      node("h3", e.source + " · " + e.table + " · " + e.location),
      node(
        "p",
        Object.entries(f)
          .filter(([, v]) => v)
          .map(([k, v]) => k + " = " + v)
          .join("  ·  "),
      ),
      node("p", "Unit calculation: " + e.conversion),
      node(
        "small",
        "File modified " +
          date(e.source_modified) +
          " · Imported " +
          date(e.refreshed) +
          " · Version " +
          e.version.slice(0, 12),
      ),
    );
    if (e.alias_confirmation)
      card.append(
        node(
          "p",
          "Alias confirmed by " +
            e.alias_confirmation.by +
            " on " +
            date(e.alias_confirmation.confirmed),
        ),
      );
    for (const [col, formula] of Object.entries(e.formulas))
      card.append(
        node(
          "p",
          "Column " + (Number(col) + 1) + " stored formula: " + formula,
        ),
      );
    if (e.original_row)
      card.append(node("p", "Original row: " + e.original_row.join(" | ")));
    const src = state.sources.find((s) => s.id === e.source_id);
    if (src)
      card.append(
        box(
          "",
          btn(
            "Open original file",
            () =>
              download("source/" + src.id + "/original/" + e.version, src.name),
            "link",
          ),
        ),
      );
    return card;
  });
}
async function lineDetails(r) {
  const latest = await api("workspace");
  const current = latest.report.lines.find(
    (l) => l.supplier === r.supplier && l.po === r.po && l.line === r.line,
  );
  if (!current) {
    state = latest;
    render();
    throw Error("This line is no longer available.");
  }
  r = current;
  state = latest;
  modal(
    node("h2", r.po + " / line " + r.line + " · " + r.sku),
    node(
      "p",
      latest.report.receipt_coverage?.complete
        ? qty(r.ordered) + " ordered − " + qty(r.received) +
          " received = " + qty(r.outstanding) + " outstanding"
        : qty(r.ordered) + " ordered · " + qty(r.received) +
          " observed received · Outstanding unknown (incomplete receipt coverage)",
    ),
    ...evidence(r.evidence),
  );
}
function lines(rows) {
  return grid(
    [
      "Purchase order",
      "SKU",
      "Supplier",
      "Ordered",
      state.report.receipt_coverage?.complete ? "Received" : "Observed received",
      "Outstanding",
      "Status",
      "Evidence",
    ],
    rows.map((r) => [
      r.po + " / " + r.line,
      r.sku,
      r.supplier,
      qty(r.ordered),
      qty(r.received),
      qty(r.outstanding),
      node("span", r.status, "badge " + r.status.toLowerCase()),
      btn("Trace", () => lineDetails(r), "link"),
    ]),
  );
}
function dashboard() {
  const r = state.report;
  const top = title(
    "Purchase reconciliation",
    "Compare supplier orders with warehouse receipts.",
    btn("Import a file", importer, "accent"),
  );
  if (!state.sources.length)
    return [
      top,
      box(
        "empty",
        node("h2", "Start with three files"),
        node(
          "p",
          "Import supplier orders, warehouse receipts and sales, or explore a synthetic December close.",
        ),
        btn(
          "Load example workspace",
          async () => {
            await api("sample", {});
            await refresh();
          },
          "accent",
        ),
      ),
    ];
  const selected = r.lines.filter(
    (l) => filter === "All" || l.status === filter,
  );
  const chips = box(
    "chips",
    ...["All", "Short", "Review", "Complete", "Over"].map((v) =>
      btn(
        v,
        () => {
          filter = v;
          render();
        },
        v === filter ? "active" : "",
      ),
    ),
  );
  const question = input();
  question.placeholder = "Which purchase orders are still short?";
  const response = box("");
  const ask = () => {
    const text = question.value.trim().toLowerCase();
    const category = /short|unreceived|outstanding/.test(text)
      ? "Short"
      : /unknown|unresolved|exception|review/.test(text)
        ? "Review"
        : /complete|fully received/.test(text)
          ? "Complete"
          : null;
    if (!category) {
      response.replaceChildren(
        node("p", "Ask about short, completed or unresolved purchase orders."),
      );
      return;
    }
    const matches = r.lines.filter((x) => x.status === category);
    response.replaceChildren(
      node(
        "p",
        matches.length +
          " " +
          category.toLowerCase() +
          " line(s) in this report.",
      ),
      lines(matches),
    );
  };
  question.onkeydown = (e) => {
    if (e.key === "Enter") ask();
  };
  return [
    top,
    box(
      "metrics",
      metric(
        "Short PO lines",
        r.lines.filter((l) => l.status === "Short").length,
        "primary",
      ),
      metric(
        "Lines to review",
        r.lines.filter((l) => l.status === "Review").length,
      ),
      metric("Connected files", state.sources.length),
    ),
    panel(
      "Ask about purchases",
      box("bar", field("Question", question), btn("Find order lines", ask)),
      response,
    ),
    coveragePanel(r.receipt_coverage),
    panel("Order lines", chips, lines(selected)),
    panel(
      "Sales by SKU",
      grid(
        ["Supplier", "SKU", "Sold", "Customer returns", "Evidence"],
        r.sales.map((s) => [
          s.supplier,
          s.sku,
          qty(s.sold),
          qty(s.returned),
          btn(
            "Trace",
            async () => {
              const fresh = await api("workspace");
              const current = fresh.report.sales.find(
                (v) => v.sku === s.sku && v.supplier === s.supplier,
              );
              if (!current)
                throw Error("Sales evidence is no longer available.");
              state = fresh;
              modal(
                node("h2", "Sales · " + s.sku),
                ...evidence(current.evidence),
              );
            },
            "link",
          ),
        ]),
      ),
    ),
    node(
      "p",
      "Coverage is limited to your visible files and selected ranges. " +
        r.definition,
      "foot",
    ),
    ...state.sources
      .filter((s) => s.warning)
      .map((s) => node("p", s.name + " · " + s.warning)),
  ];
}
const catalogOrigins = [
  ["aws-quick", "AWS Quick export"],
  ["excel", "Excel workbook"],
  ["sql", "SQL snapshot"],
  ["file", "Other file"],
];
const originLabels = Object.fromEntries(catalogOrigins);
let catalogFilter = { search: "", origin: "", collection: "" };

function catalogFields(existing) {
  const origin = select(catalogOrigins, existing.origin);
  const collection = input(existing.collection);
  collection.maxLength = 80;
  const tags = input(existing.tags.join(", "));
  tags.maxLength = 480;
  return {
    controls: box("grid", field("Source type", origin), field("Collection", collection), field("Tags (comma separated)", tags)),
    read: () => ({
      origin: origin.value,
      collection: collection.value,
      tags: tags.value.split(",").map((v) => v.trim()).filter(Boolean),
    }),
  };
}

function organize(s) {
  const fields = catalogFields(s.catalog);
  modal(
    node("h2", "Organize " + s.name),
    node("p", "These catalog labels are yours. They do not change the imported file or its version."),
    fields.controls,
    btn("Save labels", async () => {
      await api("catalog-entry", { id: s.id, catalog: fields.read() });
      $("dialog").close();
      await refresh();
    }, "accent"),
  );
}

async function sourceHistory(s) {
  const entries = (await api("catalog-history/" + s.id)).versions;
  modal(
    node("h2", "Version history · " + s.name),
    node("p", "Up to 100 stored versions, with the active version first."),
    grid(["Version", "Imported", "Original size", "File"], entries.map((v) => [
      (v.active ? "Active · " : "") + v.version.slice(0, 12),
      date(v.imported),
      v.size_bytes.toLocaleString() + " bytes",
      btn("Download original · " + v.version.slice(0, 8), () =>
        download("source/" + s.id + "/original/" + v.version, s.name)),
    ])),
  );
}

function batchImporter() {
  const file = input("", "file");
  file.multiple = true;
  file.accept = ".csv,.tsv,.xlsx,.docx,.pdf,.json,.xml";
  const type = select([["", "Choose automatically"], ...catalogOrigins], "");
  const collection = input();
  collection.maxLength = 80;
  const queued = box(""), results = box("");
  const submit = btn("Import selected files", async () => {
    const picked = Array.from(file.files);
    if (!picked.length || picked.length > 20) throw Error("Choose 1 to 20 files.");
    file.disabled = true;
    type.disabled = true;
    collection.disabled = true;
    results.replaceChildren();
    try {
      for (const item of picked) {
        const status = node("p", item.name + " · Importing…");
        results.append(status);
        try {
          if (!item.size || item.size > 10 * 1024 * 1024) throw Error("Choose a nonempty file up to 10 MiB.");
          const data = await new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result.split(",")[1]);
            reader.onerror = () => reject(Error("File read failed."));
            reader.readAsDataURL(item);
          });
          const result = await api("batch-import", {
            name: item.name,
            data,
            catalog: { origin: type.value || (item.name.toLowerCase().endsWith(".xlsx") ? "excel" : "file"),
                       collection: collection.value, tags: [] },
          });
          status.textContent = item.name + (result.status === "unchanged" ? " · Already imported" : " · Imported");
        } catch (err) {
          status.textContent = item.name + " · Not imported: " + err.message;
          status.className = "alert";
        }
      }
      await refresh();
    } finally {
      file.disabled = false;
      type.disabled = false;
      collection.disabled = false;
    }
  }, "accent");
  file.onchange = () => {
    queued.replaceChildren(...Array.from(file.files).slice(0, 20).map((f) => node("p", f.name)));
  };
  results.setAttribute("aria-live", "polite");
  modal(node("h2", "Import several files"),
    node("p", "Choose up to 20 files. Each becomes its own reference source. An existing file is never replaced by a batch import."),
    field("Files to import", file), field("Source type", type), field("Collection (optional)", collection),
    queued, submit, results);
}
function largeUploadLab() {
  const pick = node("input");
  pick.type = "file";
  pick.accept = ".csv,text/csv,.json,application/json";
  const output = box("");
  const limitText = node("p", "Checking the server's upload limit...");
  const progress = node("p", "");
  progress.setAttribute("role", "status");
  const pause = btn("Pause upload", () => { paused = true; });
  const cancelTransfer = btn("Cancel upload", () => {
    if(window.confirm("Cancel this upload? Stored chunks can be retried later.")) {
      paused = true; cancelRequested = true;
    }
  });
  const beginUpload = btn("Start new chunked upload", newUpload, "accent");
  pause.disabled = cancelTransfer.disabled = beginUpload.disabled = true;
  let busy = false, paused = false, cancelRequested = false, timer = null;
  let model = null;
  const visible = () => output.isConnected && $("dialog").open;
  const mib = n => (n/(1024*1024)).toLocaleString(undefined,{maximumFractionDigits:2});
  const validFile = file => file && model && file.size>0 &&
    file.size<=model.cap_bytes && /\.(csv|json)$/i.test(file.name);
  const phaseLabel = value => {
    const phase = String(value || "").replace(/[_-]+/g," ");
    return phase ? " | "+phase : "";
  };
  function setBusy(value) {
    busy=value;
    beginUpload.disabled=value || !model;
    pause.disabled=cancelTransfer.disabled=!value;
  }
  async function labRequest(path,body,canStop=false) {
    // Account quotas still apply. Replaying verified chunks is idempotent, so
    // retry only rate-limited requests and honor the server's wait interval.
    for(let attempt=0;attempt<120;attempt++){
      if(canStop && (paused || !visible()))return null;
      try { return await api(path,body); }
      catch(e){
        if(e.status!==429 || attempt===119)throw e;
        const seconds=Math.max(1,Math.min(60,e.retryAfter||1));
        progress.textContent="Server is pacing requests. Waiting "+seconds+" seconds; stored data is safe.";
        // Poll pause during the wait instead of tying up the interface.
        for(let i=0;i<seconds;i++){
          if(canStop && (paused || !visible()))return null;
          await new Promise(resolve=>setTimeout(resolve,1000));
        }
      }
    }
  }
  async function upload(job, file) {
    if (!job || job.name !== file.name || job.size !== file.size) throw Error("Choose the same filename and size to resume.");
    if (!validFile(file)) throw Error("File does not match the current server upload limit.");
    if (!crypto.subtle) throw Error("This local browser cannot verify chunk checksums.");
    paused=false; cancelRequested=false;setBusy(true);
    clearTimeout(timer);
    try {
      const count = Math.ceil(file.size / model.chunk_bytes);
      // Replay the checksums from chunk 0; already verified identical chunks
      // are not appended twice. This detects selection of the wrong file.
      for (let index=0; index<count; index++) {
        if (paused || !visible()) break;
        const begin=index*model.chunk_bytes, end=Math.min(begin+model.chunk_bytes,file.size);
        const data = new Uint8Array(await file.slice(begin,end).arrayBuffer());
        const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),
                         x=>x.toString(16).padStart(2,"0")).join("");
        let str="";
        for(let off=0;off<data.length;off+=32768)str+=String.fromCharCode(...data.subarray(off,off+32768));
        const result=await labRequest("large-files-append",{job:job.id,index,data:btoa(str),digest},true);
        if(!result)break;
        progress.textContent="Verified "+(index+1)+" / "+count+" chunks ("+Math.floor(result.received/result.size*100)+"% stored).";
      }
      if(cancelRequested){
        await labRequest("large-files-cancel",{job:job.id,confirm:true});
        progress.textContent="Upload cancelled. Use Retry job to restore the upload.";
      }else if(paused)progress.textContent="Upload paused; reselect the same file to resume.";
    } finally {setBusy(false);if(visible())await refreshJobs();}
  }
  async function newUpload() {
    const file=pick.files[0];
    if(!model)throw Error("Refresh jobs to check the current server limit.");
    if(!validFile(file))throw Error("Choose a CSV or JSON file up to "+mib(model.cap_bytes)+" MiB.");
    if(busy)return;
    // Disable other upload starts while the job is being allocated.
    busy=true;beginUpload.disabled=true;
    try {
      const job=await labRequest("large-files-create",{name:file.name,size:file.size});
      await upload(job,file);
    } finally {setBusy(false);}
  }
  async function getDownload(job,format){
    const ext={"xlsx":".xlsx","sqlite":".sqlite3","json":".json"}[format];
    const name="omni-large-"+job.id.slice(0,8)+ext;
    const expected=job.result?.[format+"_bytes"];
    // Supported browsers write the verified server response directly to a
    // selected file. This avoids accumulating a 500 MiB+ response in a Blob.
    if(typeof window.showSaveFilePicker==="function"){
      let handle;
      try {handle=await window.showSaveFilePicker({suggestedName:name});}
      catch(e){if(e.name==="AbortError")return;throw e;}
      const response=await api("large-files-download",{job:job.id,format},"stream");
      if(!response.body)throw Error("This browser cannot stream the verified download.");
      const sink=await handle.createWritable();
      let received=0,last=0;
      try{
        const count=new TransformStream({
          transform(chunk,controller){
            received+=chunk.byteLength;
            if(received-last>=8*1024*1024){
              progress.textContent="Saving "+mib(received)+" MiB"+(Number.isFinite(expected)?" of "+mib(expected)+" MiB":"")+".";
              last=received;
            }
            controller.enqueue(chunk);
          },
          flush(){
            if(Number.isFinite(expected)&&received!==expected)throw Error("Download ended early; retry the verified file.");
          }
        });
        await response.body.pipeThrough(count).pipeTo(sink);
        progress.textContent="Saved verified "+format+" download ("+mib(received)+" MiB).";
      }catch(e){
        try{await sink.abort();}catch{}
        throw e;
      }
      return;
    }
    // Fallback browsers may buffer the result. Be explicit rather than
    // claiming bounded browser memory for an implementation that uses Blob.
    if(expected>100*1024*1024 && !window.confirm("This browser cannot save directly to disk. A "+mib(expected)+" MiB download may use browser memory. Continue?"))return;
    const blob=await api("large-files-download",{job:job.id,format},true);
    if(Number.isFinite(expected)&&blob.size!==expected)throw Error("Download length does not match the verified receipt.");
    const url=URL.createObjectURL(blob),a=node("a");
    a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
  }
  function receipt(job){
    const r=job.result;
    const details=node("details");
    details.append(node("summary","Conversion receipt"));
    const rows=node("p",r.rows.toLocaleString()+" rows | "+r.columns+" columns"+(Number.isInteger(r.data_values)?" | "+r.data_values.toLocaleString()+" values":"")+(Number.isInteger(r.xlsx_sheets)?" | "+r.xlsx_sheets+" Excel sheet(s)":""));
    const checked=node("p",r.sqlite_and_xlsx_exact&&r.json_exact?"Verified exact Excel, SQLite and JSON readback.":"Readback verification incomplete.");
    const source=node("p",r.source_unchanged?"Original preserved.":"Original integrity not confirmed.");
    details.append(rows,checked,source);
    for(const [label,key] of [["Original SHA-256","source_sha256"],["Record digest","row_digest"],["Excel SHA-256","xlsx_sha256"],["SQLite SHA-256","sqlite_sha256"],["JSON SHA-256","json_sha256"]]){
      if(r[key]){const line=node("p",label+": ");line.append(node("code",r[key]));details.append(line);}
    }
    details.className="evidence";
    details.open=true;
    return details;
  }
  function confirmJob(path,id,message){
    return async()=>{
      if(busy)throw Error("Pause the active upload first.");
      if(window.confirm(message)){
        await labRequest(path,{job:id,confirm:true});await refreshJobs();
      }
    };
  }
  async function refreshJobs(){
    clearTimeout(timer);
    if(!visible() || busy)return;
    model=await labRequest("large-files");
    if(!visible() || busy)return;
    limitText.textContent="Fictional data only. Up to "+mib(model.cap_bytes)+" MiB, uploaded in "+mib(model.chunk_bytes)+" MiB checked chunks. The original stays intact; Excel, SQLite and JSON results are separate files.";
    beginUpload.disabled=false;
    const capacity=Number.isInteger(model.max_jobs_per_user)?model.max_jobs_per_user:(Number.isInteger(model.max_jobs)?model.max_jobs:null);
    const children=[node("p","Retained jobs: "+model.jobs.length+(capacity?" / "+capacity:"")+".")];
    for(const j of model.jobs){
      const actions=[];
      if(j.state==="uploading" && j.received<j.size)actions.push(btn("Resume same file",async()=>{
        if(busy)return;
        const file=pick.files[0];if(!file)throw Error("Select the same file again first.");
        await upload(j,file);
      }));
      if((j.state==="uploading" && j.received===j.size)||j.state==="queued")
        actions.push(btn(j.state==="queued"?"Restart queued worker":"Process verified upload",async()=>{
          if(busy)throw Error("Pause the active upload first.");
          await labRequest("large-files-finish",{job:j.id,confirm:true});await refreshJobs();
        },"accent"));
      if(["uploading","queued","running"].includes(j.state))actions.push(btn("Cancel job",confirmJob("large-files-cancel",j.id,"Cancel this temporary job? Verified input is retained for retry.")));
      if(["cancelled","failed"].includes(j.state))actions.push(btn("Retry job",confirmJob("large-files-retry",j.id,"Retry this job with its retained input? Select the same file to finish an incomplete upload."),"accent"));
      if(j.state==="complete"){
        actions.push(btn("Download Excel",()=>getDownload(j,"xlsx"),"accent"),btn("Download SQLite",()=>getDownload(j,"sqlite")),btn("Download JSON",()=>getDownload(j,"json")));
      }
      if(!["queued","running","cancelling"].includes(j.state))actions.push(btn("Discard temporary job",confirmJob("large-files-discard",j.id,"Discard this temporary lab job and its generated files?")));
      const bar=node("progress");
      bar.max=j.size;
      bar.value=j.received;
      bar.setAttribute("aria-label","Stored upload bytes");
      const status=node("p",j.state+phaseLabel(j.phase)+" | "+mib(j.received)+" / "+mib(j.size)+" MiB stored.");
      const processed=Number.isInteger(j.rows_processed)&&["running","cancelling"].includes(j.state)?
        [node("p",j.rows_processed.toLocaleString()+" rows processed in current phase.")]:[];
      children.push(panel(j.name,status,bar,...processed,
        ...(j.state==="complete"&&j.result?[receipt(j)]:[]),
        ...(j.state==="failed"?[node("p","Conversion failed safely. Retry retained input, or discard and choose a valid CSV or flat JSON file.")]:[]),
        ...(j.state==="cancelling"?[node("p","Waiting for the worker to stop safely.")]:[]),
        box("actions",...actions)));
    }
    output.replaceChildren(...children);
    if(model.jobs.some(j=>["queued","running","cancelling"].includes(j.state))){
      timer=setTimeout(()=>refreshJobs().catch(e=>notice(e.message)),2500);
    }
  }
  modal(node("h2","Large CSV / JSON upload (local pilot)"),limitText,
    node("p","This uses local disk storage, not encrypted by Omni. For production data, storage and hosted access must be qualified first."),
    field("Choose a CSV or JSON file",pick),box("actions",beginUpload,pause,cancelTransfer,
    btn("Refresh jobs",refreshJobs)),progress,output);
  refreshJobs().catch(e=>notice(e.message));
}

function sources() {
  const searchInput = input(catalogFilter.search, "search");
  searchInput.placeholder = "File, collection, tag, or owner";
  const origin = select([["", "All source types"], ...catalogOrigins], catalogFilter.origin);
  const collections = [...new Set(state.sources.map((s) => s.catalog.collection).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b));
  const collection = select([["", "All collections"], ...collections.map((c) => [c, c])], catalogFilter.collection);
  if (!collections.includes(catalogFilter.collection)) collection.value = "";
  const list = box(""),
    count = node("p");
  count.setAttribute("aria-live", "polite");
  const draw = () => {
    catalogFilter = { search: searchInput.value, origin: origin.value, collection: collection.value };
    const terms = catalogFilter.search.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const hits = state.sources.filter((s) => {
      const haystack = [
        s.name, s.owner, s.config.table, s.config.role, s.catalog.collection, ...s.catalog.tags
      ].join(" ").toLowerCase();
      return (!origin.value || s.catalog.origin === origin.value) &&
        (!collection.value || s.catalog.collection === collection.value) &&
        terms.every((term) => haystack.includes(term));
    }).sort((a, b) => b.refreshed.localeCompare(a.refreshed) || b.id - a.id);
    count.textContent = hits.length + " of " + state.sources.length + " sources";
    list.replaceChildren(...hits.map((s) => {
      const actions = [
        btn("Inspect records", () => browse(s)),
        btn("Organize", () => organize(s)),
        btn("Version history", () => sourceHistory(s)),
        btn("Group and summarize", () => summarize(s)),
        btn("Original file", () => download("source/" + s.id + "/original", s.name)),
      ];
      if (s.owner === state.user) actions.push(btn("Manage", () => manage(s)));
      return box(
        "card source",
        box("bar", node("h2", s.name), node("span", originLabels[s.catalog.origin], "badge complete")),
        node("p", (s.catalog.collection || "Unfiled") + (s.catalog.tags.length ? " · " + s.catalog.tags.join(", ") : "")),
        node("p", s.config.table + " · " + s.config.role + " · Owner " + s.owner + " · Imported " + date(s.refreshed)),
        node("p", s.config.coverage || "Coverage not supplied"),
        node("small", "Active version " + s.version.slice(0, 12)),
        node("p", s.warning || "Stored snapshot · manual refresh"),
        box("actions", ...actions),
      );
    }));
    if (!hits.length) {
      list.append(node("p", state.sources.length ? "No sources match these filters." : "Import a file to start your catalog."));
      if (!state.sources.length) list.append(btn("Load example workspace", async () => {
        await api("sample", {});
        await refresh();
      }));
    }
  };
  searchInput.oninput = origin.onchange = collection.onchange = draw;
  draw();
  return [
    title("My files", "Add a spreadsheet or approved export, or find a file you already saved.",
          box("actions", btn("Import a file", importer, "accent"),
              btn("Import several files", batchImporter),
              ...(state.large_file_pilot ? [btn("Large CSV / JSON lab", largeUploadLab)] : []),
              btn("Store inventory", () => navigate("Inventory")))),
    panel("Find a file",
      box("grid", field("Search catalog", searchInput), field("Source type", origin), field("Collection", collection)),
      count),
    ...state.invitations.map((s) =>
      box("card", node("h2", s.name), node("p", "Shared by " + s.owner),
        btn("Include in my workspace", async () => {
          await api("accept", { id: s.id });
          await refresh();
        })),
    ),
    list,
  ];
}
const inventoryLabels = { out: "Out of stock", low: "Low stock", counted: "Counted" };
const inventoryFieldLabels = {
  sku: "Item code (SKU / barcode)",
  quantity: "Quantity on hand",
  name: "Item name (optional)",
  reorder_at: "Low-stock threshold (optional)",
};
let selectedStore = null;

function localDate() {
  const d = new Date();
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()]
    .map((n) => String(n).padStart(2, "0")).join("-");
}

function addInventoryStore() {
  const name = input();
  name.required = true;
  name.maxLength = 80;
  name.placeholder = "Example: Downtown store";
  modal(node("h2", "Add a store"), field("Store name", name),
    btn("Add store", async () => {
      selectedStore = (await api("inventory-store", { name: name.value })).id;
      $("dialog").close();
      await refresh();
    }, "accent"));
}

function manageStoreAccess(site) {
  const user = input(), role = select([["staff", "Staff: save counts"], ["manager", "Manager: view counts"]], "staff");
  user.maxLength = 128;
  const listing = box("", node("p", "Loading assignments…"));
  const show = async () => {
    const { members } = await api("inventory-access-list", { store: site.id });
    listing.replaceChildren(...members.map((m) => box("bar",
      node("span", m.user + " · " + (m.role === "staff" ? "Staff" : "Manager")),
      btn("Remove access for " + m.user, async () => {
        await api("inventory-access", { store: site.id, user: m.user, role: null });
        await show();
      }),
    )));
    if (!members.length) listing.append(node("p", "No staff or managers assigned."));
  };
  modal(node("h2", "Store access · " + site.name),
    node("p", "Use an account already created in this workspace. Staff can save counts. Managers can review counts for this store."),
    field("Existing account name", user), field("Access", role),
    btn("Save assignment", async () => {
      await api("inventory-access", { store: site.id, user: user.value, role: role.value });
      user.value = "";
      await show();
    }, "accent"), listing);
  show().catch((e) => notice(e.message));
}

function stockBalancePlanner() {
  const days = input("7", "number");
  days.min = "1";
  days.max = "30";
  const output = box("", node("p", "Checking saved counts..."));
  output.setAttribute("aria-live", "polite");
  let generation = 0;
  const show = async () => {
    const id = ++generation;
    output.replaceChildren(node("p", "Checking saved counts..."));
    try {
      const r = await api("stock-balance", {days: Number(days.value)});
      if (!output.isConnected || generation !== id) return;
      output.replaceChildren(
        node("p", r.stores + " accessible stores. Counts dated after " + r.cutoff + " through " + r.as_of + "."),
        ...(r.rows.length ? [
          node("p", "Suggested moves are allocated in order; later rows include earlier suggested changes. Confirm stock, item and location before any transfer."),
          grid(["Item", "From store", "To store", "Units", "From: projected after", "To: projected after"],
            r.rows.map(x => [
              x.sku + " - " + x.item,
              x.donor + " (counted " + x.donor_date + ")",
              x.recipient + " (counted " + x.recipient_date + ")",
              String(x.units),
              x.donor_before + " to " + x.donor_after + " (min. " + x.donor_threshold + ")",
              x.recipient_before + " to " + x.recipient_after + " (min. " + x.recipient_threshold + ")"
            ])),
          ...(r.truncated ? [node("p", "Showing the first 100 suggestions. Other potential moves are not included.")] : [])
        ] : [node("p", r.stores < 2
          ? "You need access to at least two stores to compare stock."
          : "No eligible suggestions. Counts may be stale, item names may differ, thresholds may be unknown, or no usable surplus is available.")])
      );
    } catch (e) {
      if (output.isConnected && generation === id) output.replaceChildren(node("p", "Could not calculate suggestions: " + e.message));
    }
  };
  modal(node("h2", "Balance stock between stores"),
    node("p", "Planning only. Omni compares the latest saved counts for exactly matching item codes and names. It suggests moves only when both stores have thresholds and recent counts. Donors stay above their thresholds."),
    node("p", "This does not transfer inventory, change counts, reserve stock or create purchase orders."),
    box("grid", field("Count freshness (days)", days), btn("Check suggestions", show, "accent")), output);
  show();
}

function stockReview(stores) {
  const pick = select([["", "All my stores"], ...stores.map((s) => [String(s.id), s.name])], "");
  const flag = select([["any", "All items needing review"], ["out", "Out of stock"], ["low", "Low stock"], ["overdue", "Overdue count"]], "any");
  const days = input("7", "number");
  days.min = "1";
  days.max = "90";
  const output = box("");
  let generation = 0;
  const run = async (offset = 0) => {
    const id = ++generation;
    const r = await api("stock-review", { store: pick.value ? Number(pick.value) : null,
      flag: flag.value, days: Number(days.value), offset });
    if (!output.isConnected || id !== generation) return;
    output.replaceChildren(
      box("metrics", metric("Out of stock", r.summary.out), metric("Low stock", r.summary.low),
        metric("Overdue counts", r.summary.overdue)),
      node("p", "Overdue means last counted on or before " + r.cutoff + ". One item can have more than one flag."),
      ...(r.rows.length ? [grid(["Store", "Item code", "Item", "On hand", "Last count", "Review"],
        r.rows.map((x) => [x.store, x.sku, x.item_name || "—", String(x.on_hand), x.counted_on,
          [x.out && "Out of stock", x.low && "Low stock", x.overdue && "Overdue count"].filter(Boolean).join(" · ")]))
      ] : [node("p", "No items match this review.")]),
      box("actions",
        ...(offset ? [btn("Previous page", () => run(Math.max(0, offset - 100)))] : []),
        ...(r.next_offset != null ? [btn("Next page", () => run(r.next_offset))] : [])),
    );
  };
  const refreshView = () => run().catch((e) => notice(e.message));
  pick.onchange = flag.onchange = days.onchange = refreshView;
  modal(node("h2", "Stock review"), node("p", "Review saved store counts. No messages or purchase orders are sent."),
    box("grid", field("Store", pick), field("Show", flag), field("Overdue after days", days)),
    btn("Balance stock between stores", stockBalancePlanner), output);
  refreshView();
}

const movementKindOptions = [
  ["", "All movement types"], ["receipt", "Delivery / receipt"], ["sale", "Sale"],
  ["transfer_in", "Transfer in"], ["transfer_out", "Transfer out"],
  ["return_in", "Return in"], ["return_out", "Return to supplier"]
];

function movementLedger(site) {
  const query = input("", "search"), kind = select(movementKindOptions, "");
  query.placeholder = "Item code or movement ID";
  const start = input("", "date"), end = input("", "date"), output = box("");
  output.setAttribute("aria-live", "polite");
  let generation = 0;
  const load = async (offset = 0) => {
    const g = ++generation;
    const r = await api("inventory-movement-list", {store:site.id, query:query.value, kind:kind.value,
      start:start.value, end:end.value, offset});
    if (g !== generation || !output.isConnected) return;
    output.replaceChildren(
      ...(r.rows.length ? [grid(["Date", "Item code", "Movement ID", "Type", "Quantity", "Signed effect", "Approved by", "Approved at", "Evidence"],
        r.rows.map(x => [x.movement_date,x.sku,x.movement_id,
          movementKindOptions.find(([k]) => k===x.kind)?.[1] || x.kind,
          String(x.quantity), String(x.signed), x.approved_by, date(x.approved_at), x.source_id == null ? x.location :
          "Version " + x.source_version.slice(0,12) + " / " + x.location]))] :
        [node("p", "No approved movements match this search.")]),
      box("actions", ...(offset ? [btn("Previous page", () => load(Math.max(0,offset-100)))] : []),
        ...(r.next_offset != null ? [btn("Next page", () => load(r.next_offset))] : []))
    );
  };
  for (const c of [query,kind,start,end]) c.onchange=() => {
    generation++; output.replaceChildren(node("p", "Choose Search ledger to apply the new filters."));
  };
  modal(node("h2", "Movement ledger: " + site.name),
    node("p", "Approved deliveries, sales, transfers and returns. These records do not change saved physical counts. Item codes must exactly match the count codes."),
    box("actions", ...(["owner","manager"].includes(site.role) ? [btn("Approve movement file", () => approveMovementFile(site), "accent")] : []),
      btn("Compare expected stock", () => reconcileLedger(site))),
    box("grid",field("Find movement or item",query),field("Movement type",kind),
      field("From date (optional)",start),field("To date (optional)",end)),
    btn("Search ledger", () => load(), "accent"), output);
  load().catch(e => notice(e.message));
}

function approveMovementFile(site) {
  const sources = state.sources.filter(s => s.config.role === "reference");
  const source = select([["","Choose your movement Reference file"],...sources.map(s => [String(s.id),s.name])],"");
  const output = box("");
  let generation=0;
  source.onchange=() => {generation++; output.replaceChildren();};
  modal(node("h2","Approve movement evidence: " + site.name),
    node("p","First import a Reference CSV in My files. The exact headers are: store_id, sku, movement_date, movement_id, kind, quantity. Every row must have store ID " + site.id + "; dates YYYY-MM-DD, unique movement IDs, unsigned whole quantities, and types receipt, sale, transfer_in, transfer_out, return_in or return_out."),
    node("p","Use one store per file and item codes matching saved counts. Only the file owner can approve it. Approved movement facts are shared with assigned store members and retained as ledger facts if the original file is removed. This does not share the original file."),
    field("Movement file",source),
    btn("Preview movements",async () => {
      const selected=sources.find(s => String(s.id)===source.value);
      if (!selected) throw Error("Choose an imported Reference file.");
      const request=++generation;
      const body={store:site.id,source:selected.id,version:selected.version};
      const r=await api("inventory-movement-preview",body);
      if (request!==generation || !output.isConnected) return;
      const checked=input("","checkbox");
      const save=btn("Approve and save ledger movements",async () => {
        if(request!==generation || !output.isConnected) throw Error("Preview is no longer current.");
        const result=await api("inventory-movement-save",{...body,receipt:r.receipt,confirm:checked.checked});
        if(request!==generation || !output.isConnected) return;
        output.replaceChildren(node("p", result.already_approved ?
          "This version is already approved. Nothing was added." : result.saved + " movement rows saved. Physical counts are unchanged."),
          btn("Open movement ledger",() => movementLedger(site)));
      },"accent");
      output.replaceChildren(node("p",r.count + " movement rows ready for review. No physical counts are changed."),
        grid(["Date","Item code","Movement ID","Type","Quantity","Source row"],r.rows.map(x => [
          x.movement_date,x.sku,x.movement_id,x.kind,String(x.quantity),x.location])),
        ...(r.truncated ? [node("p","Preview shows first 100 rows. Review the entire original file before confirming.")] : []),
        ...(r.already_approved ? [node("p","This source version is already approved.")] :
          [field("I reviewed the full file and approve these movement facts for this store's shared ledger.", checked),save]));
    },"accent"), output,btn("Back to ledger",() => movementLedger(site)));
}

function reconcileLedger(site,initialSku="") {
  const sku=input(initialSku), opening=input("","date"), closing=input("","date");
  const complete=input("","checkbox"), boundaries=input("","checkbox"), output=box("");
  let generation=0;
  for(const c of [sku,opening,closing]) c.onchange=() => {
    generation++; complete.checked=false; boundaries.checked=false; output.replaceChildren();
  };
  for(const c of [complete,boundaries]) c.onchange=() => {generation++;output.replaceChildren();};
  modal(node("h2","Compare expected stock: " + site.name),
    node("p","Compare two existing physical count snapshots using approved movement ledger evidence between the dates. An unconfirmed or ambiguous interval remains unknown."),
    field("Exact item code used in stored counts",sku),field("Opening count date",opening),
    field("Closing count date",closing),
    field("I confirm all movements for this store, item and interval are approved in the ledger without overlaps.",complete),
    field("I confirm no movements occurred on either count date.",boundaries),
    btn("Calculate expected stock",async () => {
      const g=++generation;
      const r=await api("inventory-movement-reconcile",{store:site.id,sku:sku.value,
        opening_date:opening.value,closing_date:closing.value,complete:complete.checked,boundaries_clear:boundaries.checked});
      if(g!==generation || !output.isConnected) return;
      output.replaceChildren(box("metrics",metric("Opening count",qty(r.opening)),
        metric("Net movements",qty(r.net_movement)),metric("Expected closing",qty(r.expected)),
        metric("Physical closing",qty(r.actual)),metric("Variance (actual - expected)",qty(r.variance))),
        ...r.reasons.map(x => node("p",x,"alert")),
        ...(!r.reasons.length ? [node("p","Comparison only; not a live stock balance."),
          ...(r.trace.length ? [grid(["Date","Movement","Type","Quantity","Effect"],r.trace.map(x=>[
            x.movement_date,x.movement_id,x.kind,String(x.quantity),String(x.signed)]))]
            : [node("p","No ledger records in the confirmed interval.")])] : []));
    },"accent"),output,btn("Back to ledger",() => movementLedger(site)));
}

function forecastInventory(site) {
  const sku=input(""), start=input("","date"), end=input("","date");
  const lead=input("7","number"), buffer=input("3","number");
  const complete=input("","checkbox"), available=input("","checkbox"), current=input("","checkbox");
  const output=box("");
  let generation=0;
  const clear=() => {generation++; output.replaceChildren();};
  for(const c of [sku,start,end]) c.oninput=() => {
    complete.checked=false; available.checked=false; current.checked=false; clear();
  };
  for(const c of [lead,buffer,complete,available,current]) c.oninput=clear;
  const show=async () => {
    const g=++generation;
    output.replaceChildren(node("p","Checking your saved counts and approved sales..."));
    try {
      const r=await api("inventory-forecast",{store:site.id,sku:sku.value,start:start.value,end:end.value,
        lead_days:lead.value==="" ? null : Number(lead.value),buffer_days:buffer.value==="" ? null : Number(buffer.value),
        complete:complete.checked,available:available.checked,count_current:current.checked});
      if(g!==generation || !output.isConnected) return;
      output.replaceChildren(
        node("p",r.status==="estimate" ? "Planning estimate only; review before ordering." : "Forecast unavailable. Review the reasons below."),
        box("metrics",metric("Current count",qty(r.on_hand)),metric("Observed sales",qty(r.sales_units)),
          metric("Sales per day",qty(r.sales_per_day)),metric("Suggested order units",qty(r.suggested_order_units))),
        ...(r.counted_on ? [node("p","Saved count date: "+r.counted_on)] : []),
        ...r.reasons.map(x=>node("p",x,"alert")),
        ...r.flags.map(x=>node("p",x,"alert")),
        ...(r.status==="estimate" ? [
          box("metrics",metric("Forecast through lead time",qty(r.lead_demand_units)),
            metric("Target with buffer",qty(r.target_units)),metric("Estimated days of stock",qty(r.stock_days_estimate))),
          grid(["History","Recorded units"],[["Previous 7 days",String(r.prior_week_sales)],["Latest 7 completed days",String(r.recent_week_sales)]]),
          node("p","Estimate uses gross recorded sales over the full reviewed period, rounded up to whole units for targets. It does not account for open purchase orders, future promotions, transfers or returns. No order is placed.")
        ] : []));
    } catch (e) {
      if(g===generation && output.isConnected) output.replaceChildren(node("p",e.message,"alert"));
    }
  };
  modal(node("h2","Forecast and reorder: "+site.name),
    node("p","Use a current physical count and a complete approved sales history. Select 14 to 90 completed days ending yesterday (server date)."),
    field("Exact item code",sku),box("grid",field("History start",start),field("History end",end)),
    box("grid",field("Supplier lead time (days, 1 to 90)",lead),field("Extra coverage (days, 0 to 30)",buffer)),
    field("I reviewed the approved ledger and confirm all sales, including days without sales, are covered for this item and store.",complete),
    field("I confirm the item was available for sale throughout this history (no stockouts or unknown availability).",available),
    field("I confirm today's unique physical count is current and no stock movements occurred after it.",current),
    btn("Calculate estimate",show,"accent"),output);
}

function investigateDiscrepancy(site, sku, rows) {
  const dates = [...new Set(rows.map((r) => r.counted_on))].sort();
  const sources = state.sources.filter((s) => s.config.role === "reference");
  const datesOptions = dates.map((d) => [d, d]);
  const opening = select(datesOptions, dates.at(-2)), closing = select(datesOptions, dates.at(-1));
  const source = select([["", "Choose a Reference file"], ...sources.map((s) => [String(s.id), s.name])], "");
  const complete = input("", "checkbox"), boundaries = input("", "checkbox");
  const result = box("");
  let generation = 0;
  for (const control of [opening, closing, source, complete, boundaries]) {
    control.onchange = () => {
      generation++;
      result.replaceChildren();
      if ([opening, closing, source].includes(control)) {
        complete.checked = false;
        boundaries.checked = false;
      }
    };
  }
  modal(
    node("h2", "Investigate discrepancy: " + site.name + " / " + sku),
    node("p", "Store ID for the evidence file: " + site.id + ". Count changes alone do not prove a shortage or sales."),
    node("p", "Import a full Reference file with exact columns store_id, sku, movement_date, movement_id, kind, quantity. Use ISO dates, unique movement IDs, whole unsigned quantities, and kinds receipt, sale, transfer_in, transfer_out, return_in or return_out."),
    field("Opening count date", opening), field("Closing count date", closing),
    field("Movement evidence", source),
    field("I confirm complete, non-overlapping movement evidence for this store, item and interval.", complete),
    field("I confirm no movements occurred on either count date.", boundaries),
    btn("Compare counts", async () => {
      const selected = sources.find((s) => String(s.id) === source.value);
      if (!selected) throw Error("Choose an imported Reference file.");
      const request = ++generation;
      const reply = await api("inventory-discrepancy", {store: site.id, sku, source: selected.id,
        version: selected.version, opening_date: opening.value, closing_date: closing.value,
        complete: complete.checked, boundaries_clear: boundaries.checked});
      if (!result.isConnected || generation !== request) return;
      result.replaceChildren(
        node("p", "Evidence: " + reply.source.name + " / version " + reply.source.version.slice(0, 12)),
        box("metrics", metric("Opening counted", qty(reply.opening)), metric("Net movements", qty(reply.net_movement)),
          metric("Expected closing", qty(reply.expected)), metric("Actual closing", qty(reply.actual)),
          metric("Variance (actual - expected)", qty(reply.variance))),
        ...(reply.reasons.length ? reply.reasons.map((reason) => node("p", reason, "alert")) : [
          node("p", "Variance is a comparison of saved snapshots and supplied evidence, not a live balance or established cause."),
          ...(reply.trace.length ? [grid(["Date", "Movement ID", "Kind", "Quantity", "Signed", "Source row"],
            reply.trace.map((r) => [r.date, r.movement_id, r.kind, String(r.quantity), String(r.signed), r.location]))] :
            [node("p", "No matching movements in the confirmed complete interval.")]),
        ]),
      );
    }, "accent"), result,
  );
}

async function showItemHistory(site, sku, stillCurrent) {
  const { rows, has_older } = await api("inventory-item-history", {store: site.id, sku});
  if (!stillCurrent()) return;
  const latest = rows[0], previous = rows[1];
  const change = previous ? latest.on_hand - previous.on_hand : null;
  const difference = change === null ? "Not enough counts" :
    change === 0 ? "No change" : (change > 0 ? "+" : "") + change;
  modal(
    node("h2", site.name + " / " + sku + " count history"),
    node("p", latest ? latest.item_name || sku : "No saved counts for this item."),
    node("p", "Saved count snapshots only. Dates without counts are unknown; no sales, transfers or live balances are inferred."),
    ...(latest ? [
      box("metrics", metric("Latest saved count", latest.on_hand),
        metric("Change from previous count", difference),
        metric("Latest count date", latest.counted_on)),
      node("p", previous ? "Compared with the prior saved snapshot on " + previous.counted_on + ". Multiple counts on the same day appear in newest-saved order." :
        "Save another count before comparing stock changes."),
      ...([...new Set(rows.map((r) => r.counted_on))].length >= 2
        ? [btn("Investigate discrepancy", () => investigateDiscrepancy(site, sku, rows))] : []),
      node("p", has_older ? "Showing the latest 100 saved counts; older snapshots also exist." : "All saved counts, newest counted date first."),
      grid(["Counted on", "Quantity", "Relative count", "Status", "Saved at"], rows.map((r) => {
        const bar = node("meter");
        bar.min = 0;
        bar.max = Math.max(1, ...rows.map((snapshot) => snapshot.on_hand));
        bar.value = r.on_hand;
        bar.setAttribute("aria-label", r.counted_on + ": " + r.on_hand + " counted");
        return [r.counted_on, String(r.on_hand), bar, inventoryLabels[r.status], r.recorded_at];
      })),
    ] : []),
  );
}

async function correctionsCenter(site, offset = 0) {
  const report = await api("inventory-corrections", {store: site.id, offset});
  modal(node("h2", site.name + " / Correct a count"),
    node("p", "Reverse an incorrect saved count. Original data and the reason remain in history. Newer valid counts stay unchanged."),
    ...(report.rows.length ? [grid(["Count date", "File", "Items", "Status", "Correction"], report.rows.map((r) => [
      r.counted_on, r.source, String(r.item_count), r.voided_at ? "Reversed" : "Saved",
      r.voided_at ? box("", node("p", r.reason), node("small", r.actor + " / " + r.voided_at)) :
        btn("Review reversal", () => correctionReview(site,r,offset))
    ]))] : [node("p", "No saved count batches.")]),
    box("actions", ...(offset ? [btn("Previous page", () => correctionsCenter(site, Math.max(0,offset-100)))] : []),
      ...(report.next_offset != null ? [btn("Next page", () => correctionsCenter(site, report.next_offset))] : []))
  );
}
function correctionReview(site, batch, offset) {
  const reason = input(""); reason.maxLength = 240;
  modal(node("h2", "Review reversal for " + site.name),
    node("p", batch.counted_on + " / " + batch.source + " / " + batch.item_count + " items"),
    node("p", "Enter a short correction reason. Avoid private personal details."),
    field("Reason for correction", reason),
    box("actions", btn("Back to history", () => correctionsCenter(site, offset)),
      btn("Preview reversal", async () => {
        const body = {store: site.id, batch: batch.id, reason: reason.value};
        const p = await api("inventory-correction-preview", body);
        const confirm = input("", "checkbox");
        modal(node("h2", "Confirm correction preview"),
          node("p", "Reason: " + p.reason),
          box("metrics", metric("Current items affected", p.changed), metric("Become unknown", p.unknown),
            metric("Newer counts unchanged", p.unchanged)),
          node("p", "Only this batch is marked reversed. An earlier valid count returns if available; otherwise the count is unknown, not zero."),
          ...(p.sample.length ? [grid(["Item code", "Current count", "After reversal", "Earlier count date"], p.sample.map(r =>
            [r.sku, String(r.before), r.after == null ? "Unknown" : String(r.after), r.after_date || "No earlier count"]))] : []),
          ...(p.changed > p.sample.length ? [node("p", "Showing first " + p.sample.length + " of " + p.changed + " affected items.")] : []),
          field("I reviewed the effect and confirm this reversal.", confirm),
          box("actions", btn("Back to history", () => correctionsCenter(site, offset)),
            btn("Reverse this count", async () => {
              if (!confirm.checked) throw Error("Check the confirmation box before reversing this count.");
              await api("inventory-correction-save", {...body, receipt: p.receipt, confirm:true});
              $("dialog").close();
              await refresh();
              notice("Count reversed. The original evidence and reason remain in correction history.");
            }, "accent")))
      }, "accent"))
  );
}

async function productIdentities(site, offset = 0) {
  const report = await api("product-identities", {store: site.id, offset});
  const system = input(), alternate = input(), canonical = input(), evidence = input();
  const confirmed = input("", "checkbox");
  modal(node("h2", "Product identities - " + site.name),
    node("p", "Match an alternate item code to an existing Omni code for a named source system. This affects future counts only. Never guess or combine past counts."),
    ...(report.can_manage ? [
      node("h3", "Approve a match"),
      field("Source system (for example, register export)", system),
      field("Item code in that source", alternate),
      field("Existing Omni item code in this store", canonical),
      field("Evidence or reason these are the same product", evidence),
      field("I verified these codes refer to the same product.", confirmed),
      btn("Approve this match", async () => {
        if (!confirmed.checked) throw Error("Confirm the product identity first.");
        await api("product-identity-approve", {store: site.id, source_system: system.value,
          alternate: alternate.value, canonical: canonical.value, evidence: evidence.value, confirmed: true});
        await productIdentities(site);
      }, "accent"),
      node("h3", "Approved identity history"),
      ...(report.rules.length ? [grid(["Source system", "Alternate code", "Omni code", "Reason", "Approved by", "Saved count uses", "Status"],
        report.rules.map((r) => [r.source_system, r.alternate, r.canonical, r.evidence,
          r.approved_by + " / " + r.approved_at, String(r.count_uses),
          r.revoked_at ? "Revoked by " + r.revoked_by + " / " + r.revoked_at : btn("Revoke future use", () => {
            modal(node("h2", "Stop using this code match?"),
              node("p", r.alternate + " in " + r.source_system + " will no longer resolve to " + r.canonical + ". Saved counts will remain unchanged."),
              btn("Keep match", () => productIdentities(site, offset)),
              btn("Confirm revoke", async () => {
                await api("product-identity-revoke", {store: site.id, id: r.id, confirmed: true});
                await productIdentities(site, offset);
              }, "accent"));
          })]))] : [node("p", "No approved matches yet.")]),
      box("actions",
        ...(offset > 0 ? [btn("Previous page", () => productIdentities(site, offset - 100))] : []),
        ...(report.next_offset != null ? [btn("Next page", () => productIdentities(site, report.next_offset))] : [])),
    ] : [node("p", "Ask a manager or store owner to approve alternate item codes.")]),
    node("p", "Active source systems: " + (report.systems.join(", ") || "none")));
}

function inventoryPage() {
  const area = box("", node("p", "Loading your stores…"));
  api("inventory-stores").then(({ stores }) => {
    if (!area.isConnected) return;
    if (!stores.length) {
      area.replaceChildren(panel("Start here",
        node("p", state.shared ? "Ask your administrator to provision a store and assign your account."
          : "Add a store, then import a file with an item code and a quantity column."),
        ...(state.shared ? [] : [btn("Add your first store", addInventoryStore, "accent")])));
      return;
    }
    if (!stores.some((s) => s.id === selectedStore)) selectedStore = stores[0].id;
    const pick = select(stores.map((s) => [String(s.id), s.name]), String(selectedStore));
    const query = input("", "search"), attention = input("", "checkbox");
    query.placeholder = "Search item name or SKU";
    const results = box(""), storeActions = box("actions");
    function drawActions() {
      const site = stores.find((s) => s.id === Number(pick.value));
      const canCount = site && ["owner", "staff"].includes(site.role);
      storeActions.replaceChildren(
        ...(canCount ? [btn("Import a count file", () => importer("Inventory"), "accent"),
                        btn("Use an imported file", () => inventoryCount(site.id, site.name))] : []),
        btn("Stock review", () => stockReview(stores)),
        ...(["owner", "manager"].includes(site?.role) ? [btn("Correct a count", () => correctionsCenter(site))] : []),
        ...(site && ["owner", "manager"].includes(site.role) ? [btn("Product identities", () => productIdentities(site))] : []),
        btn("Movement ledger", () => movementLedger(site)),
        ...(["owner", "manager"].includes(site?.role) ? [btn("Forecast and reorder", () => forecastInventory(site))] : []),
        ...(site?.role === "owner" && state.shared ? [btn("Manage store access", () => manageStoreAccess(site))] : []),
        ...(!state.shared ? [btn("Add another store", addInventoryStore)] : []),
      );
    }
    drawActions();
    let generation = 0;
    let appliedQuery = "";
    let appliedAttention = false;
    const load = async (offset = 0) => {
      const request = ++generation;
      selectedStore = Number(pick.value);
      const report = await api("inventory-list", {
        store: selectedStore, query: appliedQuery, attention: appliedAttention, offset,
      });
      if (!area.isConnected || request !== generation) return;
      const { summary, rows } = report;
      results.replaceChildren(
        box("metrics",
          metric("Items counted", summary.items),
          metric("Out of stock", summary.out),
          metric("Low stock", summary.low)),
        node("p", summary.latest_count_date ? "Latest count date: " + summary.latest_count_date
          : "No counts saved yet. Import a count file to get started."),
        ...(rows.length ? [grid(
          ["Item code", "Item", "On hand", "Status", "Counted on", "History"],
          rows.map((r) => [
            r.sku, r.item_name || "—", String(r.on_hand),
            node("span", inventoryLabels[r.status], "badge " +
              (r.status === "out" ? "short" : r.status === "low" ? "review" : "complete")),
            r.counted_on,
            btn("View history", () => showItemHistory(report.store, r.sku,
              () => area.isConnected && request === generation)),
          ]),
        )] : [node("p", summary.items ? "No items match this filter." : "Items will appear here after you save a count.")]),
        box("actions",
          ...(offset ? [btn("Previous page", () => load(Math.max(0, offset - 100)))] : []),
          ...(report.next_offset != null ? [btn("Next page", () => load(report.next_offset))] : []),
          ...(report.history.length ? [btn("Count history", () => modal(
            node("h2", report.store.name + " · Count history"),
            grid(["Count date", "File", "Items", "Source version", "Status"], report.history.map((h) =>
              [h.counted_on, h.source, String(h.item_count), h.source_version.slice(0, 12), h.reversed ? "Reversed" : "Saved"])),
          ))] : []),
        ),
      );
    };
    const searchInventory = async () => {
      appliedQuery = query.value;
      appliedAttention = attention.checked;
      await load();
    };
    pick.onchange = () => {
      drawActions();
      load().catch((e) => notice(e.message));
    };
    query.onkeydown = (e) => {
      if (e.key === "Enter") searchInventory().catch((err) => notice(err.message));
    };
    attention.onchange = () => searchInventory().catch((e) => notice(e.message));
    area.replaceChildren(
      panel("Select a store", field("Store", pick), storeActions),
      panel("Current inventory",
        node("p", "These are the latest saved counts, not live sales balances. Items missing from a file are not counted as zero."),
        box("grid", field("Find an item", query), field("Only low or out of stock", attention), btn("Search items", searchInventory)),
        results),
    );
    return load();
  }).catch((e) => { if (area.isConnected) area.replaceChildren(node("p", e.message, "alert")); });
  return [
    title("Store inventory", "Choose a store, check your counts, then save.", btn("Help with inventory", () => navigate("Help"))),
    box("panel getting-started", countSteps()),
    area,
  ];
}

function inventoryCount(store, storeName, sourceId, presetDate, presetColumns, presetVersion, presetSystem) {
  const eligible = state.sources.filter((s) => s.owner === state.user && !["Pages", "Paragraphs"].includes(s.config.table));
  if (!eligible.length) {
    modal(node("h2", "Import a count file first"),
          node("p", "Use a spreadsheet or export containing one row per item."),
          btn("Import count file", () => importer("Inventory"), "accent"));
    return;
  }
  const file = select([["", "Choose a file"], ...eligible.map((s) => [String(s.id), s.name])],
    sourceId ? String(sourceId) : "");
  const when = input(presetDate || localDate(), "date");
  const mapper = box("");
  let nonce = 0;
  const showColumns = async () => {
    const generation = ++nonce;
    mapper.replaceChildren();
    if (!file.value) return;
    const d = await api("inventory-source", { source: Number(file.value), store });
    const identities = await api("product-identities", {store});
    if (generation !== nonce || !mapper.isConnected) return;
    const selections = {};
    const restoring = presetColumns && Number(file.value) === sourceId && d.version === presetVersion;
    const columnName = (i) => "Column " + (i + 1) + ": " + (d.columns[i] || "(no heading)");
    const choices = [["", "Not selected"], ...d.columns.map((_, k) => [String(k), columnName(k)])];
    mapper.append(node("h3", "Column check"));
    mapper.append(node("p", restoring
      ? "Your previous choices are shown for review."
      : d.saved_mapping
      ? "Your saved column choices matched this file. Please check them again before saving."
      : d.layout === "changed"
      ? "Your saved layout no longer matches. Nothing was selected automatically. Choose the columns again."
      : "Omni recognizes some familiar column headings. Check these suggestions and choose any missing columns."));
    for (const [key, label] of Object.entries(inventoryFieldLabels)) {
      const chosen = restoring ? presetColumns[key] : d.suggested[key];
      selections[key] = select(choices, chosen == null ? "" : String(chosen));
      const candidates = d.column_candidates[key] || [];
      const hint = node("small", restoring ? "Previous choice; review it."
        : d.saved_mapping ? (chosen == null ? "Not used in your saved layout." : "Matched your approved layout.")
        : candidates.length > 1 ? "Several possible headings: " + candidates.map(columnName).join("; ") + ". Choose the correct column yourself."
        : d.layout === "changed" ? "Layout changed; select the correct column, or leave optional fields blank."
        : chosen != null ? "Recognized heading: " + columnName(chosen) + "."
        : (key === "sku" || key === "quantity") ? "Needs review: no recognized heading. Select a column."
        : "Optional; no recognized heading.");
      const control = field(label, selections[key]);
      control.append(hint);
      selections[key].onchange = () => { hint.textContent = "Your choice; check it against the spreadsheet."; };
      mapper.append(control);
    }
    mapper.append(node("p", "Keep item codes as text in Excel to preserve leading zeros (for example, 00007). Omni cannot restore zeros already lost in the spreadsheet."));
    const system = select([["", "No - file already uses Omni codes"], ...identities.systems.map((name) => [name, name])], presetSystem || "");
    if (identities.systems.length || presetSystem) {
      mapper.append(field("Does this file use an approved alternate code system?", system));
      mapper.append(node("small", "Choose the exact system from which the file came. All codes must have an approved match; otherwise saving is blocked."));
      if (presetSystem && !identities.systems.includes(presetSystem)) {
        system.value = "";
        mapper.append(node("p", "Previously selected system is no longer active. Review your choice before continuing.", "alert"));
      }
    }
    const remember = input("", "checkbox");
    mapper.append(field("Remember these columns for this store after I save my counts", remember));
    mapper.append(btn("Preview counts", async () => {
      const chosen = Object.values(selections).map((v) => v.value).filter((v) => v !== "");
      if (!selections.sku.value || !selections.quantity.value)
        throw Error("Choose the item code and quantity columns first.");
      if (new Set(chosen).size !== chosen.length)
        throw Error("Choose a different spreadsheet column for each field.");
      const payload = {
        store, source: Number(file.value), counted_on: when.value, version: d.version,
        remember_mapping: remember.checked,
        source_system: system.value,
        columns: Object.fromEntries(Object.entries(selections).map(([k, v]) =>
          [k, v.value === "" ? null : Number(v.value)])),
      };
      const p = await api("inventory-preview", payload);
      if (!mapper.isConnected || generation !== nonce) return;
      const warnings = p.quality_warnings || [];
      const reviewed = input("", "checkbox");
      const reviewPanel = box("panel",
        node("h3", "Please double-check this count"),
        ...warnings.map((w) => node("p", w.message)),
        field("I reviewed the warnings and confirm this count is intentional.", reviewed),
      );
      modal(node("h2", "Review counts for " + p.store.name),
        node("p", p.item_count + " items · " + p.counted_on + " · " + p.file),
        node("p", p.out + " out of stock · " + p.low + " low stock" +
          (p.historical ? " · " + p.historical + " older counts will be kept as history" : "")),
        ...(p.source_system ? [node("p", "Using " + p.mapped_items + " approved identities from " + p.source_system + ". Review the source codes against their Omni item.")] : []),
        grid([...(p.source_system ? ["Source item code"] : []), "Omni item code", "Item", "Quantity", "Status"], p.sample.map((i) => [
          ...(p.source_system ? [i.original_code] : []), i.sku, i.item_name || "—", String(i.on_hand), inventoryLabels[i.status],
        ])),
        ...(p.item_count > p.sample.length ? [node("p", "Showing first " + p.sample.length + " of " + p.item_count + " items.")] : []),
        node("p", "Only the listed items are updated. A zero must be written explicitly in the file."),
        ...(warnings.length ? [reviewPanel] : []),
        box("actions", btn("Back to columns", () => inventoryCount(store, storeName, payload.source, payload.counted_on, payload.columns, payload.version, payload.source_system)),
          btn("Save counts", async () => {
            if (warnings.length && !reviewed.checked)
              throw Error("Please review the highlighted warnings and check the confirmation box before saving.");
            const result = await api("inventory-save", { ...payload, previous: p.previous,
                correction_revision: p.correction_revision,
              quality_acknowledged: warnings.length ? reviewed.checked : false,
              quality_receipt: p.quality_receipt, identity_receipt: p.identity_receipt });
            $("dialog").close();
            await refresh();
            const message = result.duplicate ? "This count was already saved." : result.item_count + " item counts saved for " + p.store.name + ".";
            notice(message + (result.mapping_saved ? " Column choices remembered." : ""));
          }, "accent")),
      );
    }, "accent"));
  };
  file.onchange = () => showColumns().catch((e) => notice(e.message));
  modal(node("h2", "Log a count · " + storeName),
        node("p", "Choose your spreadsheet, review the recognized headings, and preview the counts before saving."),
        field("Imported file", file), field("Date counted", when), mapper);
  showColumns().catch((e) => notice(e.message));
}

function manage(s) {
  const user = input();
  const actions = [];
  if (state.shared)
    for (const op of ["grant", "revoke"])
      actions.push(
        btn(
          op === "grant" ? "Share read access" : "Revoke access",
          async () => {
            await api(op, { id: s.id, user: user.value });
            notice("Access updated.");
          },
        ),
      );
  modal(
    node("h2", s.name),
    node(
      "p",
      "Reimport a file with this name to publish a new version. Deletion removes this source, its versions, and any store counts based on them.",
    ),
    ...(state.shared ? [field("Workspace user", user)] : []),
    box(
      "actions",
      ...actions,
      btn(
        "Delete source",
        async () => {
          if (
            !confirm(
              "Permanently delete " + s.name + " and its stored versions and linked store counts?",
            )
          )
            return;
          await api("delete", { id: s.id });
          $("dialog").close();
          await refresh();
        },
        "danger",
      ),
    ),
  );
}
async function browse(s) {
  const full = await api("source/" + s.id);
  const pick = select(
    full.tables.map((t) => [t.name, t.name]),
    s.config.table,
  );
  const query = input(),
    out = box("");
  query.placeholder = "Filter rows";
  const show = () => {
    const t = full.tables.find((t) => t.name === pick.value),
      rows = t.rows.filter((r) =>
        r.values.join(" ").toLowerCase().includes(query.value.toLowerCase()),
      );
    out.replaceChildren(
      node("p", rows.length + " matching rows · displaying first 100"),
      grid(
        ["Location", "Original values", "Inclusion"],
        rows
          .slice(0, 100)
          .map((r) => [
            r.location,
            r.values.join(" | "),
            r.excluded || "Available",
          ]),
      ),
    );
  };
  query.oninput = pick.onchange = show;
  show();
  modal(
    node("h2", s.name),
    field("Table or section", pick),
    field("Search records", query),
    out,
  );
}
function databaseExportBuilder() {
  const sources = state.sources.filter(s => s.owner === state.user && !s.warning &&
    !["Pages", "Paragraphs"].includes(s.config.table));
  const tables = [];
  const relationships = [];
  const picker = select([], "");
  const tableCards = box("");
  const relationCards = box("");
  const allColumns = () => tables.flatMap(t => t.columns.filter(c => c.use.checked).map(c => ({
    value: t.source.id + ":" + c.index,
    label: t.name.value + "." + c.name.value,
    t, c
  })));
  function refreshRelations() {
    const cols = allColumns();
    for (const r of relationships) {
      const oldChild = r.child.value, oldParent = r.parent.value;
      const opts = [["", "Choose a column"], ...cols.map(c => [c.value, c.label])];
      const parents = [["", "Choose a primary key"], ...cols.filter(c => c.t.primary.value === String(c.c.index)).map(c => [c.value, c.label])];
      for (const [control, choices, prior] of [[r.child, opts, oldChild], [r.parent, parents, oldParent]]) {
        control.replaceChildren();
        for (const [v, label] of choices) {
          const opt = node("option", label);
          opt.value = v;
          control.append(opt);
        }
        control.value = choices.some(o => o[0] === prior) ? prior : "";
      }
    }
  }
  function refreshPicker() {
    picker.replaceChildren();
    for (const [v, label] of [["", "Choose an imported file"], ...sources
      .filter(s => !tables.some(t => t.source.id === s.id)).map(s => [String(s.id), s.name])]) {
      const opt = node("option", label);
      opt.value = v;
      picker.append(opt);
    }
  }
  function refreshPrimary(t) {
    const old = t.primary.value;
    const opts = [["", "No primary key"], ...t.columns.filter(c => c.use.checked).map(c => [String(c.index), c.name.value])];
    t.primary.replaceChildren();
    for (const [v, label] of opts) {
      const opt = node("option", label);
      opt.value = v;
      t.primary.append(opt);
    }
    t.primary.value = opts.some(o => o[0] === old) ? old : "";
    refreshRelations();
  }
  function addRelationship() {
    if (relationships.length === 24) throw Error("Up to 24 relationships are supported.");
    if (tables.length < 2) throw Error("Add two datasets first.");
    const r = {child: select([], ""), parent: select([], "")};
    r.card = box("panel", field("Related column", r.child), field("References primary key", r.parent),
      btn("Remove relationship", () => {
        relationships.splice(relationships.indexOf(r), 1);
        r.card.remove();
      }));
    relationships.push(r);
    relationCards.append(r.card);
    refreshRelations();
  }
  async function addTable() {
    if (!picker.value) throw Error("Choose an imported file.");
    if (tables.length === 8) throw Error("Up to eight datasets are supported.");
    const source = sources.find(s => String(s.id) === picker.value);
    const info = await api("sql-export-describe", {source_id: source.id, version: source.version});
    let label = info.table_name, n = 2;
    while (tables.some(t => t.name.value.toLowerCase() === label.toLowerCase())) {
      label = info.table_name.slice(0, 50) + "_" + n++;
    }
    const t = {source, name: input(label), primary: select([], ""), columns: []};
    t.name.onchange = refreshRelations;
    t.primary.onchange = refreshRelations;
    t.columns = info.columns.map(c => {
      const use = input("", "checkbox");
      use.checked = c.index < 40;
      use.setAttribute("aria-label", "Include " + c.header);
      const name = input(c.name);
      name.setAttribute("aria-label", "SQL name for " + c.header);
      const type = select([["TEXT", "Text (preserves item codes)"], ["INTEGER", "Whole number"], ["REAL", "Decimal (approximate)"]], "TEXT");
      type.setAttribute("aria-label", "Data type for " + c.header);
      use.onchange = name.onchange = () => refreshPrimary(t);
      return {...c, use, name, type};
    });
    t.card = box("panel", node("h3", source.name), node("p", "Table: " + info.table + " · " + info.candidate_rows + " candidate rows"),
      field("SQL table name", t.name),
      info.columns.length > 40 ? node("p", "The first 40 columns are selected. Adjust the selection if you need different columns.") : node("p", "Choose the columns you want to keep."),
      grid(["Include", "Original heading", "SQL name", "Data type"], t.columns.map(c => [c.use, c.header, c.name, c.type])),
      field("Primary key (optional)", t.primary),
      btn("Remove dataset", () => {
        tables.splice(tables.indexOf(t), 1);
        t.card.remove();
        refreshPicker();
        refreshRelations();
      }));
    tables.push(t);
    tableCards.append(t.card);
    refreshPrimary(t);
    refreshPicker();
  }
  const editor = box("", node("p", "Choose your own imported tables, name the fields, and set any keys. Your original imports will stay unchanged. An exported file is a separate copy; protect it like the original data."),
    field("Imported dataset", picker), btn("Add dataset", addTable), tableCards,
    node("h3", "Optional relationships"),
    node("p", "A foreign key must reference another selected primary key. Unmatched codes block the export; use text for item codes with leading zeros."),
    relationCards, btn("Add relationship", addRelationship),
    btn("Preview database", async () => {
      const settings = {tables: tables.map(t => ({
        source_id: t.source.id, version: t.source.version, name: t.name.value,
        columns: t.columns.filter(c => c.use.checked).map(c => ({index: c.index, name: c.name.value, type: c.type.value})),
        primary_key: t.primary.value === "" ? null : t.columns.find(c => String(c.index) === t.primary.value)?.name.value
      })), relationships: relationships.map(r => {
        const cols = allColumns(), c = cols.find(x => x.value === r.child.value), p = cols.find(x => x.value === r.parent.value);
        if (!c || !p) throw Error("Choose both columns for every relationship, or remove the incomplete relationship.");
        return {table: c.t.name.value, column: c.c.name.value, references_table: p.t.name.value, references_column: p.c.name.value};
      })};
      const preview = await api("sql-export-preview", settings);
      const previewCards = preview.tables.map(t => panel(t.name,
        node("p", t.source + " · " + t.row_count + " rows · " + t.skipped_count + " hidden/total rows skipped"),
        grid(["SQL column", "Source heading", "Type", "Key"], t.columns.map(c => [c.name, c.header, c.type, t.primary_key === c.name ? "Primary key" : ""])),
        node("p", "First five rows (long values shortened for display). Blank cells become NULL."),
        grid(t.columns.map(c => c.name), t.preview.map(row => row.map(v => v === null ? "NULL" : v)))));
      modal(node("h2", "Review your SQLite database"),
        node("p", "All selected rows and keys were validated. Only selected data will be included. A separate download is not encrypted or controlled by Omni."),
        ...previewCards,
        preview.relationships.length ? panel("Foreign keys", grid(["Column", "References"], preview.relationships.map(r => [r.table + "." + r.column, r.references_table + "." + r.references_column]))) : node("p", "No foreign-key relationships selected."),
        box("actions", btn("Back to settings", () => modal(node("h2", "Build a SQLite database"), editor)),
          btn("Download SQLite database", async () => {
            const blob = await api("sql-export-download", {...settings, receipt: preview.receipt}, true);
            const url = URL.createObjectURL(blob);
            const a = node("a");
            a.href = url;
            a.download = "omni-export.sqlite";
            a.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
            notice("Database prepared for download. Original files are unchanged.");
          }, "accent")));
    }, "accent"));
  refreshPicker();
  modal(node("h2", "Build a SQLite database"), editor);
}

function transformationStudio() {
  const usable = state.sources.filter((s) => s.owner === state.user && !s.warning
    && !["Paragraphs", "Pages"].includes(s.config.table));
  if (!usable.length) {
    modal(node("h2", "Transform data"), node("p", "Import an owned file with a visible structured table first."));
    return;
  }
  const byId = (v) => usable.find((s) => String(s.id) === v);
  const source = select(usable.map((s) => [String(s.id), s.name]), String(usable[0].id));
  const output = input("transformed.xlsx"), controls = box("");
  let generation = 0;
  async function renderControls() {
    const run = ++generation;
    controls.replaceChildren(node("p", "Checking the selected file..."));
    const original = byId(source.value);
    let headers;
    try {
      const meta = await api("transform-describe", {source: original.id, version: original.version});
      if (run !== generation || !controls.isConnected) return;
      headers = meta.headers;
    } catch (e) {
      if (run === generation && controls.isConnected)
        controls.replaceChildren(node("p", e.message, "alert"));
      return;
    }
    const opts = [["", "None"], ...headers.map((h, i) => [String(i), h || "(blank header)"])];
    const append = select([["", "No second file"], ...usable.filter((s) => s.id !== original.id)
      .map((s) => [String(s.id), s.name])], "");
    const trim = select(opts, ""), dates = select(opts, ""), split = select(opts, "");
    const format = select([["%Y-%m-%d", "YYYY-MM-DD"], ["%m/%d/%Y", "MM/DD/YYYY"],
      ["%d/%m/%Y", "DD/MM/YYYY"]], "%Y-%m-%d");
    const delimiter = input("-"), left = input("Part 1"), right = input("Part 2");
    const duplicates = input("", "checkbox");
    controls.replaceChildren(
      node("p", "Steps run in order: append, trim, normalize dates, split, then remove exact duplicates. Ambiguous slash dates and formula or excluded rows are blocked."),
      field("Append a compatible owned file (optional; same columns)", append),
      box("grid", field("Trim outer whitespace from", trim),
        field("Normalize dates in", dates), field("Original date format", format),
        field("Split this column (keeps the original)", split), field("Exact delimiter", delimiter),
        field("First new column name", left), field("Second new column name", right),
        field("Remove exact duplicate rows after these changes", duplicates)),
      btn("Preview new dataset", async () => {
        const operations = [];
        if (trim.value !== "") operations.push({kind: "trim", column: Number(trim.value)});
        if (dates.value !== "") operations.push({kind: "normalize_date", column: Number(dates.value), format: format.value});
        if (split.value !== "") operations.push({kind: "split", column: Number(split.value),
          delimiter: delimiter.value, left: left.value, right: right.value});
        if (duplicates.checked) operations.push({kind: "deduplicate"});
        const body = {source: original.id, version: original.version, name: output.value.trim(), operations};
        if (append.value) {
          const another = byId(append.value);
          body.append = {source: another.id, version: another.version};
        }
        const review = await api("transform-preview", body);
        const confirmed = input("", "checkbox");
        modal(node("h2", "Review new reference dataset"),
          node("p", review.name + ": " + review.input_rows + " input rows, " + review.output_rows
            + " output rows, " + review.duplicates_removed + " duplicates removed."),
          node("p", "All output cells are literal text. Leading zeros and the original file remain intact. The new copy includes input revision IDs, table names and the recipe. Preview shows up to 12 rows."),
          grid(review.headers, review.sample),
          field("I reviewed the transformation and want a separate new file", confirmed),
          box("actions", btn("Change settings", () => transformationStudio()),
            btn("Save new reference dataset", async () => {
              if (!confirmed.checked) throw Error("Confirm the reviewed dataset before saving.");
              await api("transform-save", {...body, receipt: review.receipt, confirm: true});
              $("dialog").close();
              await refresh();
              notice("Saved the new Reference dataset. The original remains unchanged.");
            }, "accent")));
      }, "accent")
    );
  }
  source.onchange = renderControls;
  modal(node("h2", "Data transformation studio"),
    node("p", "Clean an imported table you own and save a separate Excel reference copy. No original data is overwritten."),
    field("Source file", source), field("New filename (.xlsx)", output), controls);
  renderControls();
}
function documentConverter() {
  const usable=state.sources.filter(s=>!s.warning);
  if (!usable.length) {
    modal(node("h2","Convert business documents"),node("p","Import a file or SQL snapshot first."));
    return;
  }
  const source=select(usable.map(s=>[String(s.id),s.name]),String(usable[0].id));
  const output=box("");
  let generation=0;
  const open=async()=>{
    const run=++generation;
    output.replaceChildren(node("p","Checking available sections..."));
    try {
      const selected=usable.find(s=>String(s.id)===source.value);
      const meta=await api("document-converter-describe",{source:selected.id,version:selected.version});
      if(run!==generation || !output.isConnected) return;
      if(!meta.tables.length) {output.replaceChildren(node("p","No visible source sections."));return;}
      const table=select(meta.tables.map(t=>[t.name,t.name+" ("+t.rows+" imported rows)"]),meta.tables[0].name);
      const header=input("1","number"),end=input("2","number");
      const format=select([["xlsx","Excel (literal text)"],["csv","CSV"],["tsv","TSV"],["json","JSON"],
        ["xml","XML"],["docx","Word table"],["pdf","PDF table"],["sqlite","SQLite database"]],"xlsx");
      const preview=box("");
      let reviewId=0;
      function invalidate(){reviewId++;preview.replaceChildren();}
      function range(){
        const t=meta.tables.find(t=>t.name===table.value);
        header.value=String(t.header);end.value=String(t.end);invalidate();
      }
      table.onchange=range;
      for(const c of [header,end,format]) c.oninput=invalidate;
      output.replaceChildren(field("Imported table or text section",table),
        box("grid",field("Header row (imported row position)",header),field("Last included row (inclusive)",end)),
        field("Download format",format),
        btn("Preview conversion",async()=>{
          const id=++reviewId;
          preview.replaceChildren(node("p","Building a bounded preview..."));
          try{
            const body={source:selected.id,version:selected.version,table:table.value,
              header:Number(header.value),end:Number(end.value),format:format.value};
            const r=await api("document-converter-preview",body);
            if(run!==generation || id!==reviewId || !preview.isConnected)return;
            const confirm=input("","checkbox");
            preview.replaceChildren(node("p",r.name+": "+r.rows+" data rows, "+r.headers.length+" columns. Preview file size "+r.preview_bytes+" bytes; preview shows up to 12 rows."),
              ...r.warnings.map(w=>node("p",w,"alert")),grid(r.headers,r.sample),
              field("I reviewed the exact selection, format and limitations and want a separate download.",confirm),
              btn("Download converted file",async()=>{
                if(!confirm.checked)throw Error("Confirm the reviewed conversion first.");
                if(run!==generation || id!==reviewId||!preview.isConnected)throw Error("Preview is no longer current.");
                const blob=await api("document-converter-download",{...body,receipt:r.receipt,confirm:true},true);
                if(run!==generation||id!==reviewId||!preview.isConnected)return;
                const url=URL.createObjectURL(blob),a=node("a");
                a.href=url;a.download=r.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
                notice("Downloaded converted data. The original is unchanged.");
              },"accent"));
          }catch(e){if(run===generation&&id===reviewId&&preview.isConnected)preview.replaceChildren(node("p",e.message,"alert"));}
        },"accent"),preview);
      range();
    }catch(e){if(run===generation&&output.isConnected)output.replaceChildren(node("p",e.message,"alert"));}
  };
  source.onchange=open;
  modal(node("h2","Convert business documents"),
    node("p","Choose imported data, review the selection, then download a file in a compatible format. Originals stay unchanged."),
    field("Source file",source),output);
  open();
}
function explore() {
  const sourceQuery = input(),
    hits = box("");
  const find = async () => {
    const result = await api("search", { query: sourceQuery.value });
    hits.replaceChildren(
      node(
        "p",
        result.capped
          ? "Showing the first 100 matches."
          : result.hits.length + " matches.",
      ),
      grid(
        ["Source", "Table or section", "Location", "Original text"],
        result.hits.map((h) => [h.source, h.table, h.location, h.excerpt]),
      ),
    );
  };
  const q = input(search);
  const result = box("");
  const sort = select(
    [
      ["po", "Purchase order"],
      ["sku", "SKU"],
      ["supplier", "Supplier"],
    ],
    "po",
  );
  function show() {
    search = q.value;
    const rows = state.report.lines
      .filter((l) =>
        [l.sku, l.po, l.supplier, l.description, l.status]
          .join(" ")
          .toLowerCase()
          .includes(search.toLowerCase()),
      )
      .sort((a, b) => a[sort.value].localeCompare(b[sort.value]));
    result.replaceChildren(lines(rows));
  }
  q.oninput = sort.onchange = show;
  show();
  return [
    title(
      "Explore",
      "Search order lines or inspect the original rows in any source.",
    ),
    panel(
      "Build and organize your data",
      node("p", "Clean your data, check how tables connect, then build a separate database. Originals stay unchanged."),
      box("task-grid",
        taskCard("Open transformation studio", "Clean or combine your files and save a reviewed copy.", transformationStudio),
        taskCard("Convert business documents", "Review imported data and download it as Excel, CSV, Word, PDF or another compatible format.", documentConverter),
        taskCard("Connect two tables", "Check matching item codes and spot missing or repeated keys.", dataRelationshipBuilder),
        taskCard("Build SQL database", "Choose tables, data types and relationships and download a SQLite database.", databaseExportBuilder, true)
      ),
    ),
    panel(
      "Order search",
      box("grid", field("Search", q), field("Sort by", sort)),
      result,
      btn("Save this search", async () => {
        const name = prompt("Name this view");
        if (name) {
          await api("view", { name, criteria: q.value });
          await refresh();
        }
      }),
    ),
    panel(
      "Saved searches",
      box(
        "actions",
        ...state.views.map((v) =>
          btn(v.name, () => {
            q.value = v.criteria;
            show();
          }),
        ),
      ),
    ),
    panel(
      "Saved analyses",
      node("p", "Rerun a saved summary on the latest version of its source."),
      state.analyses?.length
        ? grid(
            ["Analysis", "Source", "Actions"],
            state.analyses.map((analysis) => [
              analysis.name,
              analysis.source,
              box(
                "actions",
                btn("Run " + analysis.name, () => runSavedAnalysis(analysis.name)),
                btn("Delete " + analysis.name, async () => {
                  if (!confirm("Delete saved analysis “" + analysis.name + "”?")) return;
                  await api("analysis-delete", { name: analysis.name });
                  await refresh();
                  notice("Saved analysis deleted.");
                }),
              ),
            ]),
          )
        : node("p", "Save one from Sources → Group and summarize."),
    ),
    panel(
      "Original records",
      field("Search across documents and tables", sourceQuery),
      btn("Search all sources", find),
      hits,
      box("actions", ...state.sources.map((s) => btn(s.name, () => browse(s)))),
    ),
  ];
}
function dataRelationshipBuilder() {
  const eligible = state.sources.filter((s) => !s.warning && !["Pages", "Paragraphs"].includes(s.config.table));
  if (eligible.length < 2) {
    modal(node("h2", "Connect two tables"),
      node("p", "Import two visible, current tables first. Files with refresh warnings must be checked again before connecting."),
      btn("Import a file", () => importer("Explore"), "accent"));
    return;
  }
  const options = [["", "Choose a file"], ...eligible.map((s) => [String(s.id), s.name + " / " + s.config.table + " (" + s.owner + ")"])];
  const leftFile = select(options, ""), rightFile = select(options, "");
  const leftKey = select([["", "Choose a file first"]], ""), rightKey = select([["", "Choose a file first"]], "");
  const mode = select([["many-to-one", "Many left rows to one right row"], ["one-to-one", "One row to one row"]], "many-to-one");
  const result = box("");
  const leftInfo = node("p", "Choose the table you want to keep every usable row from.");
  const rightInfo = node("p", "Choose a lookup table with a unique key for each record.");
  let generation = 0;
  const clear = () => { ++generation; result.replaceChildren(); };
  async function loadColumns(file, key, info) {
    clear();
    const expected = file.value;
    key.replaceChildren(node("option", "Choose a key column"));
    key.options[0].value = "";
    key.disabled = true;
    const src = eligible.find((s) => String(s.id) === expected);
    if (!src) return;
    try {
      const meta = await api("relationship-columns", { id: src.id, version: src.version });
      if (file.value !== expected || !key.isConnected) return;
      const placeholder = node("option", "Choose a key column");
      placeholder.value = "";
      key.replaceChildren(placeholder);
      for (const c of meta.columns) {
        const o = node("option", c.label);
        o.value = String(c.index);
        key.append(o);
      }
      key.value = "";
      key.disabled = false;
      info.textContent = meta.table + " / " + meta.selected_rows + " selected rows before exclusions";
    } catch (e) {
      if (file.value === expected && key.isConnected) notice(e.message);
    }
  }
  leftFile.onchange = () => loadColumns(leftFile, leftKey, leftInfo);
  rightFile.onchange = () => loadColumns(rightFile, rightKey, rightInfo);
  leftKey.onchange = rightKey.onchange = mode.onchange = clear;
  leftKey.disabled = rightKey.disabled = true;
  function spec(file, key) {
    const source = eligible.find((s) => String(s.id) === file.value);
    if (!source || key.value === "" || key.disabled) throw Error("Choose both imported files and both key columns.");
    return { id: source.id, version: source.version, key: Number(key.value) };
  }
  const diagnostics = (side, name) => panel(name + " / " + side.name,
    node("p", side.key_label),
    grid(["Selected rows", "Usable rows", "Blank keys", "Excluded rows", "Formula keys omitted", "Duplicate keys", "Rows with duplicate keys", "Unmatched nonblank rows"],
      [[side.selected_rows, side.usable_rows, side.blank_rows, side.excluded_rows, side.formula_key_rows, side.duplicate_keys, side.duplicate_rows, side.unmatched_rows]]),
    ...(side.duplicate_sample.length ? [node("h3", "Repeated key examples"), grid(["Key", "Rows", "Locations"], side.duplicate_sample.map((r) => [r.key, r.rows, r.locations.join(", ")]))] : []),
    ...(side.unmatched_sample.length ? [node("h3", "Unmatched key examples"), grid(["Key", "Rows", "Locations"], side.unmatched_sample.map((r) => [r.key, r.rows, r.locations.join(", ")]))] : []),
    ...(side.blank_sample.length ? [node("p", "Blank key locations: " + side.blank_sample.join(", "))] : []),
    ...(side.excluded_sample.length ? [node("p", "Excluded locations: " + side.excluded_sample.join(", "))] : []),
    ...(side.formula_key_sample.length ? [node("p", "Formula key locations: " + side.formula_key_sample.join(", "))] : []));
  const run = btn("Preview relationship", async () => {
    const left = spec(leftFile, leftKey), right = spec(rightFile, rightKey);
    const attempt = ++generation;
    result.replaceChildren(node("p", "Checking the keys..."));
    try {
      const p = await api("relationship-preview", { left, right, cardinality: mode.value });
      if (generation !== attempt || !result.isConnected) return;
      result.replaceChildren(
        node("h3", p.blocked ? "Relationship blocked" : "Relationship preview"),
        box("grid", panel("Left: " + p.left.name, node("p", p.left.key_label)),
          panel("Match to right: " + p.right.name, node("p", p.right.key_label))),
        ...(p.blocked ? p.reasons.map((r) => node("p", r, "alert")) : [
          box("metrics", metric("Matched left rows", p.matched_rows), metric("Unmatched left rows", p.unmatched_left_rows), metric("Unmatched right rows", p.unmatched_right_rows)),
          node("p", p.result_rows + " result rows (one per usable left row). Blank keys never match. Unmatched left rows are retained."),
          ...(p.preview.length ? [grid(["Key", "Status", "Left location", ...p.left_fields.map((v) => "Left " + v), "Right location", ...p.right_fields.map((v) => "Right " + v)],
            p.preview.map((r) => [r.key, r.status, r.left_location, ...r.left_values, r.right_location, ...r.right_values]))] : [node("p", "No usable left rows in this selection.")]),
          node("p", "Showing up to " + p.preview_limit + " rows, first five other columns per side, and clipped text for readability.")
        ]),
        diagnostics(p.left, "Left table"), diagnostics(p.right, "Right table"),
        node("p", "Diagnostic examples are bounded; counts cover the complete selected range. This does not modify or combine your original files."));
    } catch (e) {
      if (generation === attempt) result.replaceChildren();
      throw e;
    }
  }, "accent");
  modal(node("h2", "Connect two tables"),
    node("p", "Match two tables by an existing ID, such as a product or store code. Text must match exactly, including leading zeros, case and spaces."),
    box("grid",
      panel("1. Left table", field("Left imported table", leftFile), field("Left key column", leftKey), leftInfo),
      panel("2. Right lookup table", field("Right imported table", rightFile), field("Right key column", rightKey), rightInfo)),
    field("3. Relationship type", mode),
    node("p", "Many-to-one keeps repeated left keys; both types require unique right keys. No rows are silently multiplied."),
    run, result);
}

function cross() {
  const mapped = state.report.lines.flatMap((l) =>
    l.evidence.filter((e) => e.alias_confirmation),
  );
  return [
    title(
      "Cross-reference",
      "Receipts match on supplier, PO, line and confirmed SKU.",
    ),
    panel(
      "Confirmed aliases",
      mapped.length
        ? grid(
            ["Supplier", "Source SKU", "Approved SKU", "Proof"],
            mapped.map((e) => [
              e.fields.supplier,
              e.fields.sku,
              e.alias_confirmation.sku,
              btn(
                "Inspect",
                () =>
                  modal(node("h2", "Confirmation evidence"), ...evidence([e])),
                "link",
              ),
            ]),
          )
        : node("p", "No active alias confirmations."),
    ),
    btn("Review proposed matches", () => navigate("Exceptions")),
  ];
}
function exceptions() {
  const list = state.report.issues;
  return [
    title(
      "Review exceptions",
      list.length + " evidence items require attention or were excluded.",
    ),
    ...list.map((i) =>
      box(
        "card",
        node("h2", i.reason),
        node(
          "p",
          i.evidence[0].source +
            " · " +
            i.evidence[0].location +
            " · SKU " +
            i.evidence[0].fields.sku,
        ),
        box(
          "actions",
          btn("View evidence", () =>
            modal(node("h2", i.reason), ...evidence(i.evidence)),
          ),
          ...(i.alias
            ? [
                btn("Preview alias correction", async () => {
                  const after = await api("alias-preview", i);
                  modal(
                    node("h2", i.alias + " → " + i.sku),
                    node(
                      "p",
                      "For supplier " +
                        i.supplier +
                        ". Confirm the product identity against the source notes.",
                    ),
                    lines(
                      after.lines.filter(
                        (l) => l.supplier === i.supplier && l.sku === i.sku,
                      ),
                    ),
                    ...evidence(i.evidence),
                    btn(
                      "Confirm supplier alias",
                      async () => {
                        await api("alias-confirm", i);
                        $("dialog").close();
                        await refresh();
                      },
                      "accent",
                    ),
                  );
                }),
              ]
            : []),
        ),
      ),
    ),
  ];
}
function summaryTable(rows, hasMeasure) {
  return grid(
    ["Group", "Column group", "Rows", "Sum", "Evidence"],
    rows.map((r) => [
      r.group, r.column, r.count, hasMeasure ? qty(r.total) : "—",
      r.locations.join(", "),
    ]),
  );
}
async function runSavedAnalysis(name) {
  const result = await api("analysis-run", { name });
  modal(
    node("h2", name),
    node("p", result.source + " · " + result.table),
    node("p", "Source revision: " + result.version),
    node("p", "Group: " + (result.labels.group ?? "None") +
      " · Column group: " + (result.labels.column ?? "None") +
      " · Sum: " + (result.labels.measure ?? "None")),
    node("p", "Filter: " + (result.settings.query || "None")),
    summaryTable(result.rows, result.settings.measure !== null),
    btn("Rerun latest revision", () => runSavedAnalysis(name)),
  );
}
async function summarize(s) {
  const src = await api("source/" + s.id);
  const t = src.tables.find((t) => t.name === s.config.table);
  const options = [
    ["", "None"],
    ...t.rows[s.config.header].values.map((v, i) => [String(i), v]),
  ];
  const group = select(options, "0"),
    column = select(options, ""),
    measure = select(options, ""),
    query = input(),
    out = box("");
  const idx = (el) => (el.value === "" ? null : Number(el.value));
  query.maxLength = 200;
  const name = input();
  name.maxLength = 80;
  const settings = () => ({
    id: s.id,
    group: idx(group),
    column: idx(column),
    measure: idx(measure),
    query: query.value,
  });
  const run = async () => {
    const request = settings();
    const rows = await api("pivot", request);
    out.replaceChildren(summaryTable(rows, request.measure !== null));
  };
  modal(
    node("h2", "Summarize " + s.name),
    node(
      "p",
      "Uses the selected range and excludes flagged rows. Non-numeric or missing values make the group sum unknown.",
    ),
    box(
      "grid",
      field("Group by", group),
      field("Column group", column),
      field("Sum field", measure),
      field("Filter rows containing", query),
    ),
    btn("Calculate", run, "accent"),
    field("Name to save this analysis", name),
    btn("Save analysis", async () => {
      await api("analysis-save", { ...settings(), name: name.value, version: s.version });
      $("dialog").close();
      await navigate("Explore");
      notice("Analysis saved. Results are calculated again when you run it.");
    }),
    out,
  );
  await run();
}
async function historyView() {
  const history = await api("history");
  const latest = await api("workspace");
  const key = (r) => JSON.stringify([r.supplier, r.po, r.line]);
  const current = new Map(latest.report.lines.map((r) => [key(r), r]));
  modal(
    node("h2", "Compare saved reports"),
    node("p", "The five most recent snapshots are retained per user."),
    ...history.map((h) => {
      const prior = new Map(h.lines.map((r) => [key(r), r]));
      const keys = new Set([...prior.keys(), ...current.keys()]);
      return panel(
        date(h.saved),
        node(
          "p",
          h.receipt_coverage?.expected
            ? "Saved scope: " +
                h.receipt_coverage.expected.start +
                " through " +
                h.receipt_coverage.expected.end +
                " · " +
                h.receipt_coverage.expected.warehouses.join(", ")
            : "Saved with file-level coverage",
        ),
        grid(
          ["Supplier / PO / line", "Saved outstanding", "Current outstanding"],
          Array.from(keys, (k) => [
            JSON.parse(k).join(" / "),
            prior.has(k) ? qty(prior.get(k).outstanding) : "Not supplied",
            current.has(k) ? qty(current.get(k).outstanding) : "Not supplied",
          ]),
        ),
      );
    }),
    ...(history.length ? [] : [node("p", "No accessible snapshots yet.")]),
  );
}
function scopeFields(existing) {
  const start = input(existing?.start || "", "date"),
    end = input(existing?.end || "", "date");
  const names = input(existing?.warehouses.join(", ") || "");
  return {
    element: box(
      "grid",
      field("Start date", start),
      field("End date", end),
      field("Warehouses (comma-separated)", names),
    ),
    read: () => ({
      start: start.value,
      end: end.value,
      warehouses: names.value
        .split(",")
        .map((w) => w.trim())
        .filter(Boolean),
    }),
    entered: () => Boolean(start.value || end.value || names.value.trim()),
  };
}
const coverageLabels = {
  export_received: "Export received",
  zero_confirmed: "Zero receipts declared",
  missing: "Evidence missing",
  conflicting: "Conflicting evidence",
};
function coveragePanel(info) {
  if (!info) return node("p","Restart Omni to enable warehouse coverage checks.");
  const edit = btn(
    info.expected ? "Edit close scope" : "Set close scope",
    () => {
      const fields = scopeFields(info.expected);
      modal(
        node("h2", "Purchasing close scope"),
        node(
          "p",
          "Enter the expected receipt period and all warehouses for the orders in this workspace.",
        ),
        fields.element,
        btn(
          "Save close scope",
          async () => {
            await api("close-scope", fields.read());
            $("dialog").close();
            await refresh();
          },
          "accent",
        ),
      );
    },
  );
  if (!info.expected)
    return panel(
      "Receipt coverage",
      node(
        "p",
        info.mode === "scope required"
          ? "Set the expected close scope to evaluate warehouse exports."
          : "Using the completeness declarations on receipt files.",
      ),
      edit,
    );
  const p = info.expected;
  return panel(
    "Receipt coverage",
    node(
      "p",
      p.start +
        " through " +
        p.end +
        " · " +
        info.covered.length +
        " of " +
        p.warehouses.length +
        " warehouses covered",
    ),
    node("p", "Covered: " + (info.covered.join(", ") || "None")),
    node("p", "Missing: " + (info.missing.join(", ") || "None")),
    ...(info.warehouses?.length
      ? [grid(
          ["Warehouse", "Evidence status", "Receipt source versions"],
          info.warehouses.map((w) => [
            w.warehouse,
            coverageLabels[w.status] || w.status,
            w.evidence.map((s) => s.source + " · v" + s.version).join(", ") || "None",
          ]),
        )]
      : []),
    ...(!info.complete
      ? [node("p", "Final balances are unknown while receipt coverage is incomplete or conflicting.")]
      : []),
    ...info.problems.map((x) => node("p", x.source + " · " + x.reason)),
    edit,
  );
}
function reports() {
  const r = state.report;
  return [
    title(
      "Reports and evidence",
      "Export the current reconciliation with its calculation, provenance and coverage.",
      btn("Export evidence JSON", () =>
        download("export", "omni-reconciliation.json"),
      ),
      btn(
        "Export workbook",
        () => download("workbook", "omni-reconciliation.xlsx"),
        "accent",
      ),
    ),
    panel(
      "Purchasing reconciliation",
      coveragePanel(r.receipt_coverage),
      box(
        "actions",
        btn("Save snapshot", async () => {
          await api("snapshot", {});
          notice("Report snapshot saved.");
        }),
        btn("Compare snapshots", historyView),
      ),
      node("p", r.definition),
      node(
        "small",
        "Rule version " + r.version + " · Generated " + date(r.generated),
      ),
    ),
    panel(
      "SKU reconciliation",
      grid(
        [
          "Supplier",
          "SKU",
          "Ordered",
          state.report.receipt_coverage?.complete ? "Received" : "Observed received",
          "Sold",
          "Customer returns",
          "Outstanding",
        ],
        r.by_sku.map((s) => [
          s.supplier,
          s.sku,
          ...["ordered", "received", "sold", "returned", "outstanding"].map(
            (k) =>
              s[k] === null &&
              (k === "sold" || k === "returned") &&
              !r.sales.some((a) => a.supplier === s.supplier && a.sku === s.sku)
                ? "Not supplied"
                : qty(s[k]),
          ),
        ]),
      ),
    ),
    panel(
      "Source coverage",
      grid(
        ["Source", "Selected table", "Coverage", "Imported"],
        state.sources.map((s) => [
          s.name,
          s.config.table,
          s.config.coverage || "Not supplied",
          date(s.refreshed),
        ]),
      ),
    ),
  ];
}
function importer(returnTab = "Sources") {
  const file = input("", "file"), catalogName = input();
  catalogName.placeholder = "Leave blank to keep the filename";
  catalogName.maxLength = 110;
  file.onchange = () => { catalogName.value = ""; };
  file.accept = ".csv,.tsv,.xlsx,.docx,.pdf,.json,.xml";
  const next = btn(
    "Preview file",
    async () => {
      const selected = file.files[0];
      if (!selected || selected.size > 10 * 1024 * 1024)
        throw Error("Choose a file up to 10 MiB, then try again.");
      const data = await new Promise((res, rej) => {
        const reader = new FileReader();
        reader.onload = () => res(reader.result.split(",")[1]);
        reader.onerror = () => rej(Error("File read failed"));
        reader.readAsDataURL(selected);
      });
      const extension = selected.name.slice(selected.name.lastIndexOf("."));
      const custom = catalogName.value.trim();
      const name = !custom ? selected.name
        : custom.toLowerCase().endsWith(extension.toLowerCase()) ? custom : custom + extension;
      const source = {
        name,
        data,
        modified: new Date(selected.lastModified).toISOString(),
      };
      mapping(source, await api("preview", source), returnTab);
    },
    "accent",
  );
  modal(
    node("h2", "Choose a file to import"),
    node(
      "p",
      "CSV, TSV, XLSX, DOCX, text PDF, JSON, and XML · up to 10 MiB. Download an authorized AWS Quick export before importing. SQL snapshots can be imported by the administrator or uploaded from an approved export.",
    ),
    field("Choose a file", file),
    field("Optional name in Omni (keeps the original file type)", catalogName),
    node("p", "Use a different name to keep separate sources with the same filename."),
    next,
  );
}
function mapping(source, preview, returnTab = "Sources") {
  const labels = catalogFields(preview.catalog || {
    origin: source.name.toLowerCase().endsWith(".xlsx") ? "excel" : "file",
    collection: "", tags: [],
  });
  const tables = preview.tables.filter((t) => t.count && !t.hidden);
  if (!tables.length) throw Error("No visible tables.");
  const tp = select(
    tables.map((t) => [t.name, t.name]),
    tables[0].name,
  );
  const role = select(
    Object.keys(preview.required).map((k) => [k, ({ reference: "Keep as a reference file", orders: "Purchase orders", receipts: "Received goods", sales: "Sales records" })[k] || k]),
    "reference",
  );
  const header = input("1", "number"),
    end = input(String(tables[0].count), "number"),
    coverage = input(),
    complete = input("", "checkbox"),
    area = box(""),
    sample = box("");
  const receiptScope = scopeFields(null);
  const receiptPanel = box(
    "",
    node("h3", "Receipt export coverage"),
    node(
      "p",
      "Use the full export with its header first. Map the warehouse column for multi-warehouse files. To declare zero receipts, use a full, header-only export scoped to one warehouse and the full close period.",
    ),
    receiptScope.element,
    field(
      "For an unscoped close, this file covers every expected warehouse and date",
      complete,
    ),
  );
  let controls = {};
  const table = () => tables.find((t) => t.name === tp.value);
  const refreshMap = () => {
    const t = table(),
      h = t.rows[Number(header.value) - 1];
    receiptPanel.hidden = role.value !== "receipts";
    controls = {};
    area.replaceChildren();
    if (!h) return;
    for (const f of role.value === "reference" ? [] : preview.fields) {
      const opts = [
        ["", "Unmapped"],
        ...h.values.map((v, i) => [String(i), v || "Column " + (i + 1)]),
      ];
      const idx = h.values.findIndex((v) => v.toLowerCase().trim() === f);
      const c = select(opts, idx < 0 ? "" : String(idx));
      controls[f] = c;
      area.append(
        field(f + (preview.required[role.value].includes(f) ? " *" : ""), c),
      );
    }
    const rows = t.rows.slice(Number(header.value), Number(header.value) + 4);
    sample.replaceChildren(
      node("p", "Preview · " + t.count + " populated rows"),
      grid(
        ["Location", ...h.values],
        rows.map((r) => [r.location, ...r.values]),
      ),
    );
  };
  tp.onchange = () => {
    header.value = "1";
    end.value = table().count;
    refreshMap();
  };
  role.onchange = header.onchange = refreshMap;
  refreshMap();
  const advanced = node("details", null, "import-options");
  advanced.append(node("summary", "Optional file settings"),
    box("grid",
      field("How will you use this file?", role),
      field("Row with column names (first 50 populated rows)", header),
      field("Last populated row to include", end)),
    labels.controls,
    node("p", "For receipts and sales, use a unique transaction line identifier. Hidden rows and labeled subtotals are excluded."),
    box("grid", area),
    field("Reporting period, warehouses and export filters", coverage),
    receiptPanel);
  if (preview.base || returnTab !== "Inventory") advanced.open = true;
  modal(
    node("h2", "Check " + source.name),
    node(
      "p",
      preview.base
        ? "This import will replace your active version of this filename."
        : returnTab === "Inventory"
          ? "Check that the item codes and counts look right. If your file has extra title rows or a different layout, open Optional file settings."
          : "Choose the sheet or table and check your file settings.",
    ),
    field("Sheet or table", tp),
    sample,
    advanced,
    btn(
      "Save file to Omni",
      async () => {
        const columns = {};
        for (const [f, c] of Object.entries(controls))
          if (c.value !== "") columns[f] = Number(c.value);
        await api("import", {
          ...source,
          base: preview.base,
          catalog: labels.read(),
          config: {
            table: tp.value,
            role: role.value,
            header: Number(header.value) - 1,
            end: Number(end.value),
            columns,
            coverage: coverage.value,
            complete:
              role.value === "receipts" &&
              !receiptScope.entered() &&
              complete.checked,
            ...(role.value === "receipts" && receiptScope.entered()
              ? { receipt_scope: receiptScope.read() }
              : {}),
            modified: source.modified,
          },
        });
        $("dialog").close();
        active = returnTab;
        await refresh();
        if (returnTab === "Inventory" && selectedStore) {
          const imported = state.sources.find((s) => s.name === source.name && s.owner === state.user);
          const { stores } = await api("inventory-stores");
          const site = stores.find((s) => s.id === selectedStore);
          if (site && imported) inventoryCount(site.id, site.name, imported.id);
        }
      },
      "accent",
    ),
  );
  area.className = "grid";
}
async function start() {
  try {
    await refresh();
  } catch (e) {
    if (e.status === 403) {
      sessionStorage.removeItem("omni.key");
      token = "";
    }
    const key = input("", "password");
    key.autocomplete = "off";
    key.spellcheck = false;
    $("#lock-workspace").hidden = true;
    $("#page").replaceChildren(
      title("Open your workspace", "Enter your provisioned workspace key."),
      field("Workspace key", key),
      btn(
        "Open workspace",
        async () => {
          const proposed = key.value.trim();
          if (!/^[A-Za-z0-9_-]{43}$/.test(proposed)) throw Error("Enter a valid workspace key.");
          token = proposed;
          await refresh();
          sessionStorage.setItem("omni.key", token);
          notice("");
        },
        "accent",
      ),
    );
    if (token) notice(e.message);
  }
}
start();
