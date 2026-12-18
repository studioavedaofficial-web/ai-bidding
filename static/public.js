"use strict";
window.lucide?.createIcons();
const byId = id => document.getElementById(id);
const sources = [...document.querySelectorAll("[data-code]")];
const feeds = new Map();
const snapshots = JSON.parse(byId("initial").textContent);
const checking = new Set();
const pageSize = 12;
let page = 1;
const day = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", year:"numeric", timeZone:"Asia/Karachi"});
const clock = new Intl.DateTimeFormat("en-GB", {hour:"2-digit", minute:"2-digit", timeZone:"Asia/Karachi"});
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function external() { const el = node("span",""); el.setAttribute("aria-hidden","true"); el.className="external"; return el; }
function draw() {
  const filter = byId("source").value;
  const words = byId("q").value.trim().toLowerCase().split(/\s+/);
  const now = Date.now();
  const entries = [...feeds.values()].flat().filter(r =>
    (!filter || r.code === filter) && r.end > now &&
    words.every(w => r.search.includes(w)));
  entries.sort((a,b) => byId("sort").value === "soon" ? a.end-b.end :
    b.published.localeCompare(a.published) || a.end-b.end);
  const count = Math.max(1, Math.ceil(entries.length/pageSize));
  page = Math.min(count, Math.max(1, page));
  const pending = filter ? checking.has(filter) : checking.size>0;
  byId("total").textContent = entries.length+" open "+(entries.length===1?"notice":"notices")+(pending?" · Checking sources…":"");
  const list = byId("list");
  list.replaceChildren();
  for (const r of entries.slice((page-1)*pageSize, page*pageSize)) {
    const a = document.createElement("a");
    a.href = r.url;
    a.rel = "noopener noreferrer";
    a.target = "_blank";
    const title = node("div",r.title);
    title.append(node("sub",r.department+(r.city==="Unspecified"?"":" · "+r.city)));
    const deadline = node("span", day.format(r.end));
    deadline.append(node("sub",r.timed?"Closes "+clock.format(r.end):"Closing date"));
    a.append(title,node("span",r.name),deadline,external());
    list.append(a);
  }
  if (!entries.length) list.append(node("p",pending?"Loading public notices…":"No matching open notices. Try another filter or check the official sources below."));
  byId("pages").textContent = page+" / "+count;
  byId("prev").disabled = page===1;
  byId("next").disabled = page===count;
}
function storePage(source, feed, earlier) {
  const {code,name} = source.dataset;
  const stamp = Date.parse(feed.checked);
  const label = (earlier?"Earlier listing · "+day.format(stamp):name);
  feeds.set(code,feed.rows.map(r=>({...r,code,name:earlier?name+" · Prior check":label,end:Date.parse(r.deadline),
    search:[r.title,r.department,r.city,r.category,name].join(" ").toLowerCase()})));
  source.querySelector("sub").textContent = (earlier?label:feed.partial?"Partial":"Checked")+" · "+clock.format(stamp)+" PKT";
}
async function load(source) {
  const {code,name} = source.dataset;
  const status = source.querySelector("sub");
  checking.add(code);
  status.textContent = "Checking…";
  try {
    const res = await fetch("/listings/"+code+"/", {signal: AbortSignal.timeout(55000)});
    if (!res.ok) throw new Error();
    const feed = await res.json();
    if (!feed.checked) throw new Error();
    snapshots[code]=feed;
    storePage(source,feed,false);
  } catch {
    const prev = snapshots[code];
    if (prev && Date.now()-Date.parse(prev.checked)<86400000) {
      storePage(source,prev,true);
    } else {
      feeds.set(code,[]);
      status.textContent = "Unavailable · Open portal";
    }
  }
  checking.delete(code);
  draw();
}
for(const id of ["q","source","sort"]) byId(id).oninput=()=>{page=1;draw();};
for(const id of ["prev","next"]) byId(id).onclick=()=>{
  page += id==="prev"?-1:1;
  draw();
  byId("board").scrollIntoView();
};
for (const source of sources) {
  const previous = snapshots[source.dataset.code];
  if (previous) storePage(source,previous,true);
  load(source);
}
draw();
setInterval(()=>{if(!document.hidden) sources.forEach(load);},900000);
