// Phase 6.2: attach the readable CSRF cookie to same-origin state-changing API requests.
(() => {
 const originalFetch=window.fetch.bind(window);
 window.fetch=(input,init={})=>{
  const url=typeof input==="string"?input:(input&&input.url)||"";
  const method=String(init.method||(input&&input.method)||"GET").toUpperCase();
  if(url.startsWith("/api/")&&!["GET","HEAD","OPTIONS"].includes(method)&&!url.startsWith("/api/auth/login")){
   const cookie=document.cookie.split("; ").find(x=>x.startsWith("comicbox_csrf="));
   const token=cookie?decodeURIComponent(cookie.slice("comicbox_csrf=".length)):"";
   if(token){
    const headers=new Headers(init.headers||(input instanceof Request?input.headers:undefined));
    headers.set("X-CSRF-Token",token);
    init={...init,headers,credentials:init.credentials||"same-origin"};
   }
  }
  return originalFetch(input,init);
 };
})();

// Phase 6.1 — login/session UI. API-wide enforcement is introduced in Phase 6.2.
(() => {
 const gate=document.getElementById("auth-gate"),form=document.getElementById("auth-login-form");
 if(!gate||!form)return;
 let csrfToken="";
 const error=document.getElementById("auth-error"),submit=document.getElementById("auth-submit");
 const showGate=()=>{gate.hidden=false;document.body.classList.add("auth-required")};
 const hideGate=()=>{gate.hidden=true;document.body.classList.remove("auth-required")};
 const finishAuthCheck=()=>document.body.classList.remove("auth-checking");
 const showUser=(username)=>{
  const actions=document.querySelector(".top-actions");if(!actions||document.getElementById("auth-user-chip"))return;
  const chip=document.createElement("span");chip.id="auth-user-chip";chip.className="auth-user-chip";chip.textContent=username;
  const button=document.createElement("button");button.id="auth-logout";button.className="auth-logout-button";button.type="button";button.textContent="退出登录";
  button.addEventListener("click",async()=>{try{await fetch("/api/auth/logout",{method:"POST",headers:{"X-CSRF-Token":csrfToken}})}finally{location.reload()}});
  actions.prepend(chip,button);
 };
 const loadSession=async()=>{
  try{const r=await fetch("/api/auth/me",{credentials:"same-origin",cache:"no-store"});const data=await r.json();
   if(data.authenticated){csrfToken=data.csrf_token||"";hideGate();showUser(data.user.username);return true}
   showGate();return false;
  }catch{showGate();return false}
  finally{finishAuthCheck()}
 };
 form.addEventListener("submit",async e=>{
  e.preventDefault();error.hidden=true;submit.disabled=true;submit.textContent="正在登录…";
  try{const r=await fetch("/api/auth/login",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},
   body:JSON.stringify({username:document.getElementById("auth-username").value,password:document.getElementById("auth-password").value})});
   const data=await r.json();if(!r.ok)throw new Error(data.detail||"登录失败");
   csrfToken=data.csrf_token||"";document.getElementById("auth-password").value="";hideGate();showUser(data.username);
   finishAuthCheck();show("library-view");await loadLibrary();
  }catch(err){error.textContent=err.message||"登录失败，请检查账号和密码";error.hidden=false}
  finally{submit.disabled=false;submit.textContent="登录"}
 });
 window.comicboxAuthReady=loadSession();
})();

const $ = id => document.getElementById(id);
const CACHE_KEY = "comicbox.library.snapshot.v3";
const SCROLL_KEY = "comicbox.reader.scroll-step.v1";
const state = {items:[], filtered:[], comic:null, page:1, view:"all", folder:"", fit:false, observer:null, saveTimer:null, pollTimer:null, expanded:new Set([""])};
const encPath = p => p.split("/").map(encodeURIComponent).join("/");
const api = async (url, opts={}) => { const r=await fetch(url,opts); if(!r.ok){let d=`${r.status}`;try{d=(await r.json()).detail||d}catch{}throw Error(d)} return r };
const natural = (a,b) => String(a).localeCompare(String(b),undefined,{numeric:true,sensitivity:"base"});
function volumeChapter(item){
  const m=item?.metadata||{};
  const pick=(...values)=>values.find(v=>v!==undefined&&v!==null&&String(v).trim()!=="");
  const number=pick(m.volume_number,m.volume,m.number,m.chapter_number,m.chapter);
  if(number!==undefined){
    const nums=String(number).match(/\d+(?:\.\d+)?/g);
    if(nums?.length)return nums.map(Number);
  }
  const label=String(pick(m.display_name,item?.title,item?.filename)||"");
  const matches=label.match(/(?:vol(?:ume)?|第)\s*(\d+(?:\.\d+)?)|(?:ch(?:apter)?|话|話)\s*(\d+(?:\.\d+)?)/ig);
  if(matches?.length){const nums=matches.join(" ").match(/\d+(?:\.\d+)?/g);if(nums?.length)return nums.map(Number)}
  const tail=label.match(/(?:^|\s|[-_])(?:第)?(\d+(?:\.\d+)?)(?:卷|章|话|話)?$/);
  return tail?[Number(tail[1])]:null;
}
function compareComic(a,b){
  const av=volumeChapter(a),bv=volumeChapter(b);
  if(av&&bv){for(let i=0;i<Math.max(av.length,bv.length);i++){const d=(av[i]??-1)-(bv[i]??-1);if(d)return d}}
  else if(av&&!bv)return -1; else if(!av&&bv)return 1;
  return natural(a.title||a.filename,b.title||b.filename);
}
function syncPageIndicator(value){$("page-indicator").textContent=value;$("desktop-page-indicator").textContent=value}
function syncReaderTitle(value){$("reader-title").textContent=value;$("desktop-reader-title").textContent=value}
function syncFitLabel(){const label=state.fit?"原始比例":"适屏";$("fit-toggle").textContent=label;$("desktop-fit-toggle").textContent=label}
function setStatus(ok,t){$("server-status").classList.toggle("ok",ok);$("server-status").lastChild.textContent=t}
function updateGlobalBackButton(){const button=$("global-back");if(!button)return;const libraryVisible=!$("library-view").hidden;const folderDepth=String(state.folder||"").split("/").filter(Boolean).length;const hasLibraryParent=libraryVisible&&state.view==="all"&&Boolean(state.folder);const hasFolderParent=(libraryVisible&&folderDepth>0);const disabled=$("admin-view").hidden&&$("reader-view").hidden&&$("detail-view").hidden&&!hasFolderParent;button.disabled=disabled;button.setAttribute("aria-disabled",String(disabled));button.title=disabled?"已在漫画库首页":"返回上一级"}
function show(v){["library-view","detail-view","reader-view","admin-view"].forEach(id=>$(id).hidden=id!==v);document.body.classList.toggle("reader-active",v==="reader-view");document.body.classList.toggle("library-active",v==="library-view");document.body.classList.toggle("admin-active",v==="admin-view");updateGlobalBackButton();window.scrollTo(0,0)}
function saveSnapshot(){try{localStorage.setItem(CACHE_KEY,JSON.stringify({saved:Date.now(),items:state.items}))}catch{}}
function loadSnapshot(){try{const d=JSON.parse(localStorage.getItem(CACHE_KEY)||"null");if(d&&Array.isArray(d.items)){state.items=d.items;renderCategoryNav();renderLibrary();$("cache-status").textContent="已显示本地缓存 · 后台检查更新";setStatus(true,"已加载缓存");return true}}catch{}return false}
function pathParent(p){const a=(p||"").split("/").filter(Boolean);a.pop();return a.join("/")}
function folderTree(){const root={name:"全部漫画库",path:"",children:new Map()};for(const item of state.items){const parts=(item.folder||"").split("/").filter(Boolean);let node=root,path="";for(const part of parts){path=path?path+"/"+part:part;if(!node.children.has(part))node.children.set(part,{name:part,path,children:new Map()});node=node.children.get(part)}}return root}
function renderCategoryNav(){
 const tree=folderTree();
 for(const navId of ["category-nav","mobile-category-nav"]){
  const nav=$(navId);if(!nav)continue;nav.replaceChildren();
  function add(node,depth){
   const row=document.createElement("div");row.className="tree-row"+(node.path===state.folder?" selected":"");row.style.setProperty("--depth",depth);
   const has=node.children.size>0;
   const toggle=document.createElement("button");toggle.type="button";toggle.className="tree-toggle";toggle.textContent=has?(state.expanded.has(node.path)?"▾":"▸"):"";toggle.disabled=!has;toggle.setAttribute("aria-label",state.expanded.has(node.path)?"折叠目录":"展开目录");
   toggle.onclick=e=>{e.stopPropagation();if(state.expanded.has(node.path))state.expanded.delete(node.path);else state.expanded.add(node.path);renderCategoryNav()};
   const pick=document.createElement("button");pick.type="button";pick.className="tree-name";pick.textContent=node.name;pick.title=node.path||node.name;
   pick.onclick=()=>{state.folder=node.path;state.view="all";if(["recent","reading"].includes($("sort").value))$("sort").value="title";let p=node.path;while(p){state.expanded.add(p);p=pathParent(p)}renderCategoryNav();renderLibrary();updateGlobalBackButton();show("library-view");setFolderDrawer(false)};
   row.append(toggle,pick);nav.append(row);
   if(state.expanded.has(node.path)){[...node.children.values()].sort((a,b)=>natural(a.name,b.name)).forEach(child=>add(child,depth+1))}
  }
  add(tree,0);
 }
}
function directChildren(folder){const prefix=folder?folder+"/":"";const dirs=new Set();for(const x of state.items){const p=x.folder||"";if(!p.startsWith(prefix)||p===folder)continue;const first=p.slice(prefix.length).split("/")[0];if(first)dirs.add(folder?folder+"/"+first:first)}return [...dirs].sort(natural)}
function folderCover(folder){return state.items.filter(x=>(x.folder||"")===folder||(x.folder||"").startsWith(folder+"/")).sort(compareComic)[0]}
function renderLibrary(){const q=$("search").value.trim().toLocaleLowerCase(),sort=$("sort").value;let a=state.items.filter(x=>!q||`${x.title} ${x.filename} ${x.category} ${x.folder} ${x.metadata?.series||""}`.toLocaleLowerCase().includes(q));if(state.view==="recent"||sort==="recent")a.sort((x,y)=>(y.modified_at||0)-(x.modified_at||0));else if(state.view==="reading"||sort==="reading")a=a.filter(x=>x.last_page>0).sort((x,y)=>(y.progress_updated||0)-(x.progress_updated||0));else if(!q)a=a.filter(x=>(x.folder||"")===state.folder);if(sort==="pages")a.sort((x,y)=>y.page_count-x.page_count||compareComic(x,y));else if(sort==="pages-asc")a.sort((x,y)=>x.page_count-y.page_count||compareComic(x,y));else if(sort==="title")a.sort(compareComic);state.filtered=a;$("comic-grid").replaceChildren();$("total-count").textContent=state.items.length;const dirs=(state.view==="all"&&!q)?directChildren(state.folder):[];const crumbs=state.folder?state.folder.split("/"):[];$("folder-breadcrumb").textContent="全部漫画库"+(crumbs.length?" / "+crumbs.join(" / "):"");$("folder-up").hidden=!state.folder;$("folder-up").onclick=()=>{state.folder=pathParent(state.folder);renderCategoryNav();renderLibrary()};let shown=0;for(const folder of dirs){const card=document.createElement("article");card.className="folder-card";card.tabIndex=0;const cover=document.createElement("div");cover.className="folder-cover";const item=folderCover(folder);if(item){const img=document.createElement("img");img.loading="lazy";img.decoding="async";img.alt="";img.src=`/api/folders/${encPath(folder)}/cover`;img.onerror=()=>{img.onerror=null;img.src=`/api/comics/${encPath(item.id)}/pages/1`};cover.append(img)}else cover.textContent="📁";const name=document.createElement("div");name.className="comic-title";name.textContent=folder.split("/").at(-1);const count=state.items.filter(x=>(x.folder||"").startsWith(folder+"/")||(x.folder||"")===folder).length;const sub=document.createElement("div");sub.className="comic-sub";sub.textContent=`${count} 部漫画`;const hint=document.createElement("div");hint.className="folder-card-hint";hint.innerHTML='<span>进入系列</span><span aria-hidden="true">›</span>';card.append(cover,name,sub,hint);card.onclick=()=>{state.folder=folder;let p=folder;while(p){state.expanded.add(p);p=pathParent(p)}renderCategoryNav();renderLibrary()};card.onkeydown=e=>{if(e.key==="Enter")card.click()};$("comic-grid").append(card);shown++}for(const item of a){const card=document.createElement("article");card.className="comic-card";card.tabIndex=0;const cover=document.createElement("div");cover.className="cover";const img=document.createElement("img");img.className="cover-image";img.loading="lazy";img.decoding="async";img.alt="";img.src=`/api/comics/${encPath(item.id)}/pages/1`;img.onerror=()=>img.remove();const tag=document.createElement("span");tag.className="format-tag";tag.textContent=item.format;cover.append(img,tag);const title=document.createElement("div");title.className="comic-title";title.textContent=item.title;const meta=document.createElement("div");meta.className="comic-sub";meta.textContent=`${item.page_count} 页${item.last_page?` · 读至 ${item.last_page} 页`:""}`;const actions=document.createElement("div");actions.className="comic-actions";const read=document.createElement("button");read.type="button";read.className="read-button";read.textContent="开始阅读";read.onclick=e=>{e.stopPropagation();openComic(item,true)};actions.append(read);card.append(cover,title,meta,actions);card.onclick=()=>openComic(item);card.onkeydown=e=>{if(e.key==="Enter")openComic(item)};$("comic-grid").append(card);shown++}$("message").hidden=shown>0;$("message").textContent=state.items.length?(state.view==="all"&&dirs.length===0&&a.length===0?"此目录暂无漫画或下级系列":"没有找到匹配的漫画"):"漫画库正在首次建立索引，请稍候…";updateGlobalBackButton();}
async function checkHealth(){try{await api("/api/health");setStatus(true,"服务器已连接")}catch{setStatus(false,"服务器暂不可用")}}
function schedulePoll(){clearTimeout(state.pollTimer);state.pollTimer=setTimeout(loadFresh,1800)}
async function loadFresh(){try{const d=await(await api("/api/library")).json();if(Array.isArray(d.items)){state.items=d.items;saveSnapshot();renderCategoryNav();renderLibrary()}$("cache-status").textContent=d.scanning?`已显示缓存 · 正在后台检查 NAS（${d.count} 部）`:`索引已更新 · ${d.count} 部漫画`;setStatus(true,"服务器已连接");if(d.scanning)schedulePoll()}catch(e){$("cache-status").textContent="离线模式 · 显示本地缓存";setStatus(false,"服务器暂不可用");if(!state.items.length){$("message").hidden=false;$("message").textContent=`读取失败：${e.message}`}}}
async function loadLibrary(){const hadCache=loadSnapshot();if(!hadCache){$("cache-status").textContent="首次建立索引…";setStatus(false,"正在建立索引")}checkHealth();await loadFresh()}
async function openComic(item,direct=false){try{const d=await(await api(`/api/comics/${encPath(item.id)}`)).json();state.comic={...d,...item};if(direct){startReading();return}$("detail-title").textContent=d.title||item.title;$("detail-edit-metadata").hidden=String(d.format||item.format).toUpperCase()!=="CBX";$("detail-meta").replaceChildren();[d.format||item.format,`${d.page_count||item.page_count} 页`,item.folder||"漫画"].forEach(t=>{const s=document.createElement("span");s.textContent=t;$("detail-meta").append(s)});$("detail-description").textContent=d.metadata?.summary||d.metadata?.series||item.folder||"";$("detail-cover").replaceChildren();const im=document.createElement("img");im.className="detail-cover-image";im.src=`/api/comics/${encPath(item.id)}/pages/1`;$("detail-cover").append(im);show("detail-view")}catch(e){alert(`无法打开漫画：${e.message}`)}}
function pageUrl(n){return `/api/comics/${encPath(state.comic.id)}/pages/${n}`}
function saveProgress(){if(!state.comic)return;clearTimeout(state.saveTimer);state.saveTimer=setTimeout(()=>fetch(`/api/comics/${encPath(state.comic.id)}/progress`,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({page:state.page})}).then(()=>{const x=state.items.find(i=>i.id===state.comic.id);if(x){x.last_page=state.page;x.progress_updated=Date.now()/1000;saveSnapshot()}}).catch(()=>{}),350)}
function preload(n){if(!state.comic||n<1||n>state.comic.page_count)return;const im=new Image();im.src=pageUrl(n)}
function comicFolder(item){const folder=String(item?.folder||"").trim();return folder||pathParent(item?.id||item?.path||"")}
function siblingComics(item){const folder=comicFolder(item);return state.items.filter(x=>comicFolder(x)===folder).sort(compareComic)}
function updateEdgeNavigation(){
 const c=state.comic;if(!c)return;
 const same=siblingComics(c),i=same.findIndex(x=>x.id===c.id);
 const hasPrev=i>0,hasNext=i>=0&&i<same.length-1;
 const previous=$("previous-comic"),next=$("next-comic"),nav=$("comic-edge-nav");
 previous.hidden=!hasPrev;next.hidden=!hasNext;
 const atBoundary=Number(state.page)===1||Number(state.page)===Number(c.page_count||1);
 nav.hidden=!(hasPrev||hasNext);
 nav.classList.toggle("edge-nav-boundary",atBoundary);
 if(atBoundary)nav.classList.add("edge-nav-visible");
 else nav.classList.remove("edge-nav-visible");
}
function startReading(){const c=state.comic;state.page=Math.max(1,Math.min(c.last_page||1,c.page_count||1));syncReaderTitle(c.title||"ComicBox");$("reader-stage").replaceChildren();state.observer?.disconnect();state.observer=new IntersectionObserver(entries=>{const visible=entries.filter(e=>e.isIntersecting).sort((a,b)=>b.intersectionRatio-a.intersectionRatio)[0];if(visible){const n=Number(visible.target.dataset.page);if(n){state.page=n;syncPageIndicator(`${n} / ${c.page_count}`);saveProgress();preload(n+1);preload(n+2);updateEdgeNavigation()}}},{threshold:[.2,.45,.7]});for(let n=1;n<=c.page_count;n++){const wrap=document.createElement("div");wrap.className="reader-page";const img=document.createElement("img");img.dataset.page=n;img.alt=`第 ${n} 页`;img.loading=n<=3?"eager":"lazy";img.decoding="async";img.src=pageUrl(n);img.onclick=()=>{state.fit=!state.fit;$("reader-stage").classList.toggle("fit-width",state.fit)};wrap.append(img);$("reader-stage").append(wrap);state.observer.observe(img)}show("reader-view");requestAnimationFrame(()=>{document.querySelector(`[data-page="${state.page}"]`)?.scrollIntoView({block:"start"});syncPageIndicator(`${state.page} / ${c.page_count}`);preload(state.page+1);preload(state.page+2);updateEdgeNavigation()})}
function getScrollStep(){const saved=Number(localStorage.getItem(SCROLL_KEY));return Number.isFinite(saved)&&saved>=30&&saved<=100?saved:72}
function setScrollStep(value){const n=Math.max(30,Math.min(100,Number(value)||72));localStorage.setItem(SCROLL_KEY,String(n));$("scroll-step-value").textContent=`${n}%`;$("desktop-scroll-step-value").textContent=`${n}%`;$("scroll-step").value=String(n);$("desktop-scroll-step").value=String(n)}
function scrollReader(direction){const amount=Math.max(180,Math.floor(window.innerHeight*getScrollStep()/100))*direction;window.scrollBy({top:amount,behavior:"smooth"})}
function switchComic(delta){const same=siblingComics(state.comic);const i=same.findIndex(x=>x.id===state.comic.id);const next=same[i+delta];if(next)openComic(next,true)}
$("search").oninput=renderLibrary;$("sort").onchange=()=>{const v=$("sort").value;state.view=v==="recent"?"recent":v==="reading"?"reading":"all";if(state.view!=="all")state.folder="";renderCategoryNav();renderLibrary()};function applySort(v){$("sort").value=["title","pages","pages-asc"].includes(v)?v:"title";state.view=v==="recent"?"recent":v==="reading"?"reading":"all";if(state.view!=="all")state.folder="";renderCategoryNav();renderLibrary();[...$("library-tabs").children].forEach(x=>x.classList.toggle("active",x.dataset.view===state.view));$("mobile-sort-menu").hidden=true;$("mobile-sort-trigger").setAttribute("aria-expanded","false")}$("mobile-sort-trigger").onclick=()=>{const open=$("mobile-sort-menu").hidden;$("mobile-sort-menu").hidden=!open;$("mobile-sort-trigger").setAttribute("aria-expanded",String(open))};$("mobile-sort-menu").onclick=e=>{const b=e.target.closest("button[data-sort]");if(b)applySort(b.dataset.sort)};document.addEventListener("click",e=>{if(!e.target.closest("#mobile-sort")){if($("mobile-sort-menu"))$("mobile-sort-menu").hidden=true;if($("mobile-sort-trigger"))$("mobile-sort-trigger").setAttribute("aria-expanded","false")}});$("refresh").onclick=async()=>{const button=$("refresh");button.classList.add("is-refreshing");button.disabled=true;try{await api("/api/library/refresh",{method:"POST"});$("cache-status").textContent="已请求后台刷新…";schedulePoll()}catch{setStatus(false,"刷新失败")}finally{button.classList.remove("is-refreshing");button.disabled=false}};$("global-back").onclick=()=>{if($("global-back").disabled)return;if(!$("admin-view").hidden){closeAdmin();return}if(!$("reader-view").hidden){state.observer?.disconnect();show("detail-view");return}if(!$("detail-view").hidden){show("library-view");return}if(!$("library-view").hidden&&state.view==="all"&&state.folder){state.folder=pathParent(state.folder);renderCategoryNav();renderLibrary();return}};$("start-reading").onclick=startReading;
$("library-tabs").onclick=e=>{const b=e.target.closest("button[data-view]");if(!b)return;state.view=b.dataset.view;state.folder="";$("sort").value=state.view==="recent"?"recent":state.view==="reading"?"reading":"title";[...$("library-tabs").children].forEach(x=>x.classList.toggle("active",x===b));renderCategoryNav();renderLibrary()};
$("scroll-step").value=String(getScrollStep());$("desktop-scroll-step").value=String(getScrollStep());setScrollStep(getScrollStep());$("scroll-step").oninput=e=>setScrollStep(e.target.value);$("desktop-scroll-step").oninput=e=>setScrollStep(e.target.value);function toggleFit(){state.fit=!state.fit;$("reader-stage").classList.toggle("fit-width",state.fit);syncFitLabel()}$("fit-toggle").onclick=toggleFit;$("desktop-fit-toggle").onclick=toggleFit;function toggleFullscreen(){if(!document.fullscreenElement){const target=window.matchMedia("(min-width: 851px)").matches?document.documentElement:$("reader-view");target.requestFullscreen?.()}else document.exitFullscreen?.()}$("fullscreen").onclick=toggleFullscreen;$("desktop-fullscreen").onclick=toggleFullscreen;
$("previous-comic").onclick=()=>switchComic(-1);$("next-comic").onclick=()=>switchComic(1);
let edgeNavFrame=0,edgeNavHideTimer=0;
function revealEdgeNav(){const nav=$("comic-edge-nav");if(!nav||nav.hidden)return;nav.classList.add("edge-nav-visible");clearTimeout(edgeNavHideTimer);if(window.matchMedia("(max-width: 650px)").matches){edgeNavHideTimer=setTimeout(()=>{if(!nav.classList.contains("edge-nav-boundary"))nav.classList.remove("edge-nav-visible")},2000)}}
window.addEventListener("scroll",()=>{if(edgeNavFrame)return;edgeNavFrame=requestAnimationFrame(()=>{edgeNavFrame=0;updateEdgeNavigation();if(window.matchMedia("(max-width: 650px)").matches)revealEdgeNav()})},{passive:true});
window.addEventListener("pointermove",e=>{if(window.matchMedia("(min-width: 651px)").matches&&e.clientY>window.innerHeight-150&&Math.abs(e.clientX-window.innerWidth/2)<Math.min(260,window.innerWidth*.32))revealEdgeNav()},{passive:true});
window.addEventListener("resize",updateEdgeNavigation);
document.addEventListener("keydown",e=>{if($("reader-view").hidden||e.altKey||e.ctrlKey||e.metaKey)return;if(e.key==="ArrowDown"){e.preventDefault();scrollReader(1)}else if(e.key==="ArrowUp"){e.preventDefault();scrollReader(-1)}else if(e.key==="ArrowRight"){e.preventDefault();switchComic(1)}else if(e.key==="ArrowLeft"){e.preventDefault();switchComic(-1)}});
function setFolderDrawer(open){
 document.body.classList.toggle("drawer-open",open);
 $("drawer-backdrop").hidden=!open;
 $("mobile-folder-drawer").setAttribute("aria-hidden",String(!open));
 $("folder-menu").setAttribute("aria-expanded",String(open));
 if(open){$("mobile-category-nav").querySelector(".tree-name")?.focus()}
 else $("folder-menu").focus()
}
$("folder-menu").onclick=()=>setFolderDrawer(!document.body.classList.contains("drawer-open"));$("drawer-backdrop").onclick=()=>setFolderDrawer(false);document.addEventListener("keydown",e=>{if(e.key==="Escape"&&document.body.classList.contains("drawer-open"))setFolderDrawer(false)});

// Functional local library management, backed by the existing ComicBox library API.
let adminLibraryItems=[],adminLibraryPage=1,adminLibraryPageSize=30,adminLibraryScanning=false;
const adminSelectedComicIds=new Set();
let metadataEditorMode="single",metadataEditorIds=[];
function adminLibraryFiltered(){
 const q=$("admin-library-search").value.trim().toLocaleLowerCase();
 const format=$("admin-library-format").value,sort=$("admin-library-sort").value;
 let items=adminLibraryItems.filter(item=>{
  const hay=[item.title,item.filename,item.category,item.folder,item.metadata?.series,item.metadata?.writer].join(" ").toLocaleLowerCase();
  return (!q||hay.includes(q))&&(format==="all"||String(item.format||"").toUpperCase()===format);
 });
 if(sort==="pages-desc")items.sort((a,b)=>(b.page_count||0)-(a.page_count||0));
 else if(sort==="pages-asc")items.sort((a,b)=>(a.page_count||0)-(b.page_count||0));
 else if(sort==="recent")items.sort((a,b)=>(b.modified_at||0)-(a.modified_at||0));
 else items.sort((a,b)=>String(a.title||"").localeCompare(String(b.title||""),"zh-CN",{numeric:true,sensitivity:"base"}));
 return items;
}
function renderAdminLibrary(){
 const items=adminLibraryFiltered(),tbody=$("admin-library-rows");
 const totalPages=Math.max(1,Math.ceil(items.length/adminLibraryPageSize));
 adminLibraryPage=Math.min(Math.max(1,adminLibraryPage),totalPages);
 const start=(adminLibraryPage-1)*adminLibraryPageSize;
 const shown=items.slice(start,start+adminLibraryPageSize);
 tbody.replaceChildren();
 if(!shown.length){
  const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=7;td.textContent="没有符合条件的漫画。";tr.append(td);tbody.append(tr);
 }
 shown.forEach(item=>{
  const tr=document.createElement("tr");
  const selectCell=document.createElement("td"),check=document.createElement("input");check.type="checkbox";check.className="admin-library-row-select";check.dataset.comicId=item.id;check.checked=adminSelectedComicIds.has(item.id);check.disabled=String(item.format).toUpperCase()!=="CBX";check.title=check.disabled?"批量编辑目前仅支持 CBX":"选择此 CBX";selectCell.append(check);
  const title=document.createElement("td"),strong=document.createElement("strong"),filename=document.createElement("small");
  strong.textContent=item.title||item.filename;filename.textContent=item.filename||"";title.append(strong,filename);
  const fmt=document.createElement("td"),pill=document.createElement("span");pill.className="admin-format-pill "+String(item.format||"").toLowerCase();pill.textContent=item.format||"未知";fmt.append(pill);
  const pages=document.createElement("td");pages.textContent=Number(item.page_count||0).toLocaleString();
  const folder=document.createElement("td");folder.textContent=item.folder||"根目录";folder.title=folder.textContent;
  const progress=document.createElement("td");progress.textContent=item.last_page?`读至 ${item.last_page} / ${item.page_count||"?"}`:"未开始";
  const action=document.createElement("td");
  if(String(item.format).toUpperCase()==="CBX"){const edit=document.createElement("button");edit.type="button";edit.className="admin-quiet-button";edit.textContent="编辑信息";edit.dataset.editComicId=item.id;action.append(edit)}
  else action.textContent="—";
  tr.append(selectCell,title,fmt,pages,folder,progress,action);tbody.append(tr);
 });
 $("admin-library-empty").hidden=items.length>0;
 $("admin-library-result-count").textContent=items.length?`显示 ${start+1}–${start+shown.length} / ${items.length} 本（索引共 ${adminLibraryItems.length} 本）`:`显示 0 / 0 本（索引共 ${adminLibraryItems.length} 本）`;
 const pageLabel=`第 ${adminLibraryPage} / ${totalPages} 页`;
 ["admin-library-page-indicator","admin-library-page-indicator-top"].forEach(id=>$(id).textContent=pageLabel);
 ["admin-library-prev","admin-library-prev-top"].forEach(id=>$(id).disabled=adminLibraryPage<=1);
 ["admin-library-next","admin-library-next-top"].forEach(id=>$(id).disabled=adminLibraryPage>=totalPages);
 $("admin-library-page-size").value=String(adminLibraryPageSize);
 $("admin-library-page-size-top").value=String(adminLibraryPageSize);
 updateAdminSelectionUI();
}
const META_FIELDS=[
 ["title","漫画标题","text"],["custom_name","自定义名称","text"],["series","系列","text"],["writer","作者","text"],["number","作品编号","text"],
 ["summary","简介","textarea"],["source","来源","text"],["date","日期","date"],["language_iso","语言代码","text"],
 ["age_rating","年龄评级","text"],["black_and_white","黑白漫画","boolean"],["reading_direction","阅读方向","direction"],
 ["characters","角色","list"],["genres","类型","list"],["tags","标签","list"],["web","原始网页","url"]
];
function openMetadataEditor(ids,mode="single"){
 const unique=[...new Set(ids)].filter(Boolean);if(!unique.length)return;
 metadataEditorMode=mode;metadataEditorIds=unique;
 const items=unique.map(id=>adminLibraryItems.find(x=>x.id===id)).filter(Boolean);
 if(!items.length)return;
 if(items.some(x=>String(x.format).toUpperCase()!=="CBX")){alert("当前仅支持编辑 CBX 文件。");return}
 const single=mode==="single";const item=items[0],meta=item.metadata||{};
 $("metadata-editor-title").textContent=single?"编辑漫画信息":"批量编辑漫画信息";
 $("metadata-editor-subtitle").textContent=single?"仅更新 CBX manifest.json，保留图片、页面索引和漫画身份。":"只修改勾选启用的字段；未启用字段对所有漫画保持原样。";
 $("metadata-editor-target").textContent=single?(item.title||item.filename):`已选择 ${unique.length} 本 CBX 漫画`;
 const host=$("metadata-editor-fields");host.replaceChildren();
 META_FIELDS.forEach(([key,label,type])=>{
  const row=document.createElement("div");row.className="metadata-editor-field";
  const head=document.createElement("div");head.className="metadata-editor-field-head";
  const name=document.createElement("label");name.textContent=label;name.htmlFor=`metadata-field-${key}`;
  const apply=document.createElement("label");apply.className="metadata-field-apply";
  const enabled=document.createElement("input");enabled.type="checkbox";enabled.className="metadata-field-enabled";enabled.dataset.field=key;enabled.checked=single;enabled.hidden=single;
  if(!single){apply.append(enabled,document.createTextNode(" 修改此字段"));if(type==="list"){const operation=document.createElement("select");operation.className="metadata-list-operation";operation.dataset.operationField=key;[["add","添加"],["remove","移除"],["replace","替换全部"]].forEach(([v,t])=>{const option=document.createElement("option");option.value=v;option.textContent=t;operation.append(option)});apply.append(operation)}head.append(name,apply)}else head.append(name);
  let control;
  if(type==="textarea"){control=document.createElement("textarea");control.rows=3}
  else if(type==="boolean"){control=document.createElement("select");[["","未指定"],["true","是"],["false","否"]].forEach(([v,t])=>{const o=document.createElement("option");o.value=v;o.textContent=t;control.append(o)})}
  else if(type==="direction"){control=document.createElement("select");[["rtl","从右向左（RTL）"],["ltr","从左向右（LTR）"]].forEach(([v,t])=>{const o=document.createElement("option");o.value=v;o.textContent=t;control.append(o)})}
  else if(type==="list"){control=document.createElement("textarea");control.rows=2;control.placeholder="每行一个项目"}
  else{control=document.createElement("input");control.type=type}
  control.id=`metadata-field-${key}`;control.dataset.field=key;control.className="metadata-field-value";
  if(single){const value=meta[key];control.value=type==="list"?(Array.isArray(value)?value.join("\n"):""):type==="boolean"?(value===true?"true":value===false?"false":""):value??(key==="reading_direction"?"rtl":"")}
  else{control.disabled=true;enabled.onchange=()=>{control.disabled=!enabled.checked};}
  if(type==="boolean"&&!single)control.value="";
  row.append(head,control);host.append(row);
 });
 $("metadata-editor-message").hidden=true;$("metadata-editor-message").textContent="";$("metadata-editor-save").onclick=saveMetadataEditor;$("metadata-editor-save").disabled=false;$("metadata-editor-save").textContent="保存修改";
 $("admin-metadata-editor").hidden=false;document.body.classList.add("admin-dialog-open");
}
function closeMetadataEditor(){ $("admin-metadata-editor").hidden=true;document.body.classList.remove("admin-dialog-open"); }
function collectMetadataChanges(){
 const changes={};
 for(const [key,,type] of META_FIELDS){
  const input=$("metadata-field-"+key);if(!input)continue;
  if(metadataEditorMode==="batch"&&!$("metadata-editor-fields").querySelector(`.metadata-field-enabled[data-field="${key}"]`)?.checked)continue;
  let value=input.value;
  if(type==="list")value=value.split(/\r?\n|,/).map(x=>x.trim()).filter(Boolean);
  else if(type==="boolean")value=value===""?null:value==="true";
  changes[key]=value;
 }
 return changes;
}
async function saveMetadataEditor(){
 const changes=collectMetadataChanges();if(!Object.keys(changes).length){const m=$("metadata-editor-message");m.hidden=false;m.className="admin-settings-message error";m.textContent="请至少启用一个需要修改的字段。";return}
 const button=$("metadata-editor-save"),message=$("metadata-editor-message");button.disabled=true;button.textContent="正在保存…";message.hidden=true;
 try{
  if(metadataEditorMode==="single"){
   await api(`/api/comics/${encPath(metadataEditorIds[0])}/metadata`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({changes})});
   message.textContent="保存成功。原始 CBX 已备份。";
  }else{
   const list_operations={};$("metadata-editor-fields").querySelectorAll(".metadata-list-operation").forEach(select=>{if(changes[select.dataset.operationField])list_operations[select.dataset.operationField]=select.value});
   const response=await api("/api/comics/metadata/batch",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({comic_ids:metadataEditorIds,changes,list_operations})});
   const result=await response.json();
   const failed=(result.results||[]).filter(x=>!x.ok);
   message.textContent=`批量保存完成：成功 ${result.succeeded} 本，失败 ${result.failed} 本。`+(failed.length?" 失败项目："+failed.map(x=>`${x.id}（${x.error}）`).join("；"):"");
   if(failed.length){message.hidden=false;message.className="admin-settings-message error";button.disabled=false;button.textContent="关闭窗口";button.onclick=closeMetadataEditor;await loadAdminLibrary();return}
  }
  message.hidden=false;message.className="admin-settings-message success";button.textContent="完成";button.onclick=async()=>{button.onclick=null;closeMetadataEditor();await loadAdminLibrary()};
  await loadAdminLibrary();
 }catch(err){message.hidden=false;message.className="admin-settings-message error";message.textContent=`保存失败：${err.message}`;button.disabled=false;button.textContent="重试"}
}
$("admin-library-rows").addEventListener("change",e=>{const box=e.target.closest(".admin-library-row-select");if(!box)return;if(box.checked){if(adminSelectedComicIds.size>=100){box.checked=false;alert("一次最多批量编辑 100 本 CBX，请分批操作。");return}adminSelectedComicIds.add(box.dataset.comicId)}else adminSelectedComicIds.delete(box.dataset.comicId);updateAdminSelectionUI()});

function updateAdminSelectionUI(){const count=adminSelectedComicIds.size;$("admin-library-selected-count").textContent=`已选择 ${count} 本`;$("admin-library-bulk-edit").disabled=count===0;const filtered=adminLibraryFiltered();const start=(adminLibraryPage-1)*adminLibraryPageSize;const visible=filtered.slice(start,start+adminLibraryPageSize).filter(x=>String(x.format).toUpperCase()==="CBX");const selected=visible.filter(x=>adminSelectedComicIds.has(x.id)).length;const all=visible.length>0&&selected===visible.length;const check=$("admin-library-select-page");check.checked=all;check.indeterminate=selected>0&&!all;}
$("admin-library-select-page").onchange=e=>{const filtered=adminLibraryFiltered();const start=(adminLibraryPage-1)*adminLibraryPageSize;const visible=filtered.slice(start,start+adminLibraryPageSize).filter(x=>String(x.format).toUpperCase()==="CBX");visible.forEach(x=>{if(e.target.checked&&adminSelectedComicIds.size<100)adminSelectedComicIds.add(x.id);else if(!e.target.checked)adminSelectedComicIds.delete(x.id)});if(e.target.checked&&adminSelectedComicIds.size>=100)alert("批量编辑最多选择 100 本 CBX，已达到上限。");renderAdminLibrary();updateAdminSelectionUI()};
$("admin-library-clear-selection").onclick=()=>{adminSelectedComicIds.clear();renderAdminLibrary();updateAdminSelectionUI()};
$("admin-library-bulk-edit").onclick=()=>openMetadataEditor([...adminSelectedComicIds],"batch");
$("detail-edit-metadata").onclick=()=>{if(state.comic?.id)openMetadataEditor([state.comic.id])};
["metadata-editor-close","metadata-editor-cancel"].forEach(id=>$(id).onclick=closeMetadataEditor);
$("metadata-editor-save").onclick=saveMetadataEditor;
$("admin-metadata-editor").addEventListener("click",e=>{if(e.target.id==="admin-metadata-editor")closeMetadataEditor()});

function updateAdminLibraryStats(items){
 const total=items.length,pages=items.reduce((sum,x)=>sum+(Number(x.page_count)||0),0);
 const cbx=items.filter(x=>String(x.format).toUpperCase()==="CBX").length,cbz=items.filter(x=>String(x.format).toUpperCase()==="CBZ").length;
 $("admin-lib-total").textContent=total.toLocaleString();
 $("admin-lib-pages").textContent=pages.toLocaleString();
 $("admin-lib-cbx").textContent=cbx.toLocaleString();
 $("admin-lib-cbz").textContent=cbz.toLocaleString();
 const groups=[["CBX",cbx],["CBZ",cbz]],max=Math.max(1,...groups.map(x=>x[1]));
 const bars=$("admin-library-format-bars");bars.replaceChildren();
 groups.forEach(([name,count])=>{
  const row=document.createElement("div");row.className="admin-format-row";
  const label=document.createElement("span");label.textContent=name;
  const track=document.createElement("div");track.className="admin-format-track";
  const fill=document.createElement("span");fill.style.width=`${count/max*100}%`;fill.className=name.toLowerCase();track.append(fill);
  const value=document.createElement("b");value.textContent=count.toLocaleString();
  row.append(label,track,value);bars.append(row);
 });
}
async function loadAdminLibrary(){
 const message=$("admin-library-message");
 message.textContent="正在从服务器读取漫画库索引…";message.className="admin-settings-message";
 try{
  const [libraryResponse,settingsResponse]=await Promise.all([api("/api/library"),api("/api/admin/settings")]);
  if(!libraryResponse.ok)throw new Error((await libraryResponse.json()).detail||"读取漫画库失败");
  const data=await libraryResponse.json(),settings=await settingsResponse.json();
  adminLibraryItems=Array.isArray(data.items)?data.items:[];
  adminLibraryScanning=!!data.scanning;adminLibraryPage=1;
  $("admin-library-path").textContent=`当前路径：${settings.library_root||"—"}`;
  $("admin-library-updated").textContent=data.cache_updated_at?`索引更新：${new Date(data.cache_updated_at*1000).toLocaleString()}`:"尚无扫描记录";
  updateAdminLibraryStats(adminLibraryItems);renderAdminLibrary();
  if(data.scan_error){message.textContent=`扫描出现问题：${data.scan_error}`;message.className="admin-settings-message error";}
  else if(adminLibraryScanning){message.textContent=`正在扫描漫画库，当前已索引 ${adminLibraryItems.length.toLocaleString()} 本…`;message.className="admin-settings-message";}
  else{message.textContent=`读取完成，共找到 ${adminLibraryItems.length.toLocaleString()} 本漫画。`;message.className="admin-settings-message success";}
 }catch(err){message.textContent=`读取漫画库失败：${err.message||err}`;message.className="admin-settings-message error";}
}
$("admin-library-search").addEventListener("input",()=>{adminLibraryPage=1;renderAdminLibrary()});
$("admin-library-format").addEventListener("change",()=>{adminLibraryPage=1;renderAdminLibrary()});
$("admin-library-sort").addEventListener("change",()=>{adminLibraryPage=1;renderAdminLibrary()});
const setLibraryPageSize=value=>{adminLibraryPageSize=Number(value)||30;adminLibraryPage=1;renderAdminLibrary()};
const goLibraryPrev=()=>{if(adminLibraryPage>1){adminLibraryPage--;renderAdminLibrary()}};
const goLibraryNext=()=>{const total=Math.max(1,Math.ceil(adminLibraryFiltered().length/adminLibraryPageSize));if(adminLibraryPage<total){adminLibraryPage++;renderAdminLibrary()}};
$("admin-library-page-size").addEventListener("change",e=>setLibraryPageSize(e.target.value));
$("admin-library-page-size-top").addEventListener("change",e=>setLibraryPageSize(e.target.value));
$("admin-library-prev").onclick=goLibraryPrev;
$("admin-library-prev-top").onclick=goLibraryPrev;
$("admin-library-next").onclick=goLibraryNext;
$("admin-library-next-top").onclick=goLibraryNext;
$("admin-library-refresh").onclick=async()=>{
 const button=$("admin-library-refresh"),message=$("admin-library-message");
 button.disabled=true;button.textContent="正在启动扫描…";
 try{
  const response=await api("/api/library/refresh",{method:"POST"});
  if(!response.ok)throw new Error((await response.json()).detail||"无法启动扫描");
  message.textContent="已请求重新扫描，索引更新后会自动刷新列表。";message.className="admin-settings-message";
  await loadAdminLibrary();
  if(adminLibraryScanning){
   const poll=async()=>{if(!$("admin-view")||$("admin-view").hidden)return;await loadAdminLibrary();if(adminLibraryScanning)setTimeout(poll,2500);};
   setTimeout(poll,2500);
  }
 }catch(err){message.textContent=`重新扫描失败：${err.message||err}`;message.className="admin-settings-message error";}
 finally{button.disabled=false;button.textContent="↻ 重新扫描";}
};
$("admin-library-rows").onclick=async e=>{
 const edit=e.target.closest("button[data-edit-comic-id]");
 if(edit){openMetadataEditor([edit.dataset.editComicId]);return;}
 const button=e.target.closest("button[data-admin-comic-id]");if(!button)return;
 const item=adminLibraryItems.find(x=>x.id===button.dataset.adminComicId);if(!item)return;
 $("admin-view").hidden=true;document.body.classList.remove("admin-active");
 await openComic(item);
};

// Gallery import: ComicBox-owned UI connected to the existing GalleryToCbxWeb backend.
let galleryJobs=[];
let galleryQueuePage=1;
const GALLERY_QUEUE_PAGE_SIZE=10;
let gallerySettings={saveDir:"/library/ComicBox-Imports",minDelay:2,maxDelay:5,deleteTemp:true,autoResumeMinutes:60};
let galleryPollTimer=null;
let galleryServiceConnected=false;
const galleryStatusText={queued:"排队中",running:"下载中",waiting:"限流等待",paused:"已暂停",done:"已完成",error:"发生错误"};
function switchLibraryTab(tab){
 document.querySelectorAll("[data-library-tab]").forEach(b=>b.classList.toggle("active",b.dataset.libraryTab===tab));
 document.querySelectorAll("[data-library-panel]").forEach(p=>p.classList.toggle("active",p.dataset.libraryPanel===tab));
 if(tab==="online")loadGalleryState();
}
document.querySelectorAll("[data-library-tab]").forEach(b=>b.onclick=()=>switchLibraryTab(b.dataset.libraryTab));
function galleryMessage(text,error=false){const el=$("gallery-add-message");if(!el)return;el.textContent=text;el.className="admin-settings-message"+(error?" error":"");}
function renderGalleryJobs(){
 const list=$("gallery-job-list");if(!list)return;list.replaceChildren();
 if(!galleryJobs.length){const p=document.createElement("p");p.className="admin-muted";p.textContent="当前没有下载任务运行。下载队列处于空闲状态；粘贴 E-Hentai 画廊 URL 并点击「添加任务」即可开始。";list.append(p);}
 const pageCount=Math.max(1,Math.ceil(galleryJobs.length/GALLERY_QUEUE_PAGE_SIZE));
 galleryQueuePage=Math.min(Math.max(1,galleryQueuePage),pageCount);
 const pageJobs=galleryJobs.slice((galleryQueuePage-1)*GALLERY_QUEUE_PAGE_SIZE,galleryQueuePage*GALLERY_QUEUE_PAGE_SIZE);
 pageJobs.forEach(job=>{
  const card=document.createElement("article");card.className="admin-gallery-job";card.dataset.jobId=job.id;
  const top=document.createElement("div");top.className="admin-gallery-job-top";
  const title=document.createElement("div");title.className="admin-gallery-job-title";
  const name=document.createElement("b");name.textContent=job.title||job.url||"正在解析画廊…";
  const url=document.createElement("small");url.textContent=job.url||"";title.append(name,url);
  const state=document.createElement("span");state.className="admin-job-state "+job.status;state.textContent=galleryStatusText[job.status]||job.status;top.append(title,state);
  const progress=document.createElement("div");progress.className="admin-gallery-progress";
  const fill=document.createElement("span");fill.style.width=(job.total?Math.min(100,Math.round(job.done*100/job.total)):0)+"%";progress.append(fill);
  const meta=document.createElement("div");meta.className="admin-gallery-job-meta";
  const count=document.createElement("span");count.textContent=`${job.done||0} / ${job.total||"?"} 页`;
  const msg=document.createElement("span");
  const fallbackMessage=job.status==="running"?"GTB 正在执行下载任务。":
   job.status==="waiting"?"任务正在等待 GTB 继续处理。":
   job.status==="queued"?"任务已进入 GTB 队列，等待执行。":
   job.status==="paused"?"任务已暂停，可继续下载。":
   job.status==="done"?"下载任务已完成。":
   job.status==="error"?"任务发生错误，请查看 GTB 下载管理页的详细日志。":"GTB 未提供阶段说明。";
  msg.textContent=job.message||fallbackMessage;
  const actions=document.createElement("div");actions.className="admin-gallery-actions";
  if(job.status==="running"||job.status==="waiting"||job.status==="queued"){const b=document.createElement("button");b.dataset.galleryAction="pause";b.textContent="暂停";actions.append(b);}
  if(job.status==="paused"||job.status==="error"){const b=document.createElement("button");b.dataset.galleryAction="resume";b.textContent="继续";actions.append(b);}
  if(job.status!=="running"&&job.status!=="waiting"){const b=document.createElement("button");b.dataset.galleryAction="remove";b.textContent="移除记录";actions.append(b);}
  meta.append(count,msg,actions);card.append(top,progress,meta);list.append(card);
 });
 const pager=$("gallery-queue-pagination");
 if(pager){
  pager.replaceChildren();
  if(galleryJobs.length>GALLERY_QUEUE_PAGE_SIZE){
   const prev=document.createElement("button");prev.type="button";prev.className="admin-quiet-button";prev.textContent="上一页";prev.disabled=galleryQueuePage<=1;
   prev.onclick=()=>{galleryQueuePage--;renderGalleryJobs()};
   const label=document.createElement("span");label.className="admin-queue-page-label";label.textContent=`第 ${galleryQueuePage} / ${pageCount} 页 · 共 ${galleryJobs.length} 个任务 · 每页 ${GALLERY_QUEUE_PAGE_SIZE} 个`;
   const next=document.createElement("button");next.type="button";next.className="admin-quiet-button";next.textContent="下一页";next.disabled=galleryQueuePage>=pageCount;
   next.onclick=()=>{galleryQueuePage++;renderGalleryJobs()};
   pager.append(prev,label,next);pager.hidden=false;
  }else{pager.hidden=true;}
 }
 $("gallery-stat-total").textContent=galleryJobs.length;
 $("gallery-stat-running").textContent=galleryJobs.filter(x=>x.status==="running"||x.status==="waiting").length;
 $("gallery-stat-done").textContent=galleryJobs.filter(x=>x.status==="done").length;
 $("gallery-stat-paused").textContent=galleryJobs.filter(x=>["paused","queued","error"].includes(x.status)).length;
 const active=galleryJobs.some(x=>["running","waiting"].includes(x.status));
 const queued=galleryJobs.some(x=>x.status==="queued");
 const activity=$("gallery-queue-activity");
 if(activity)activity.textContent=active?"有下载任务正在运行。":queued?"当前没有正在下载的任务，队列中有待处理任务。":"目前没有下载任务运行，队列处于空闲状态；可在上方添加画廊 URL 开始下载。";
}
async function loadGalleryState(){
 try{
  const r=await api("/api/admin/gallery/state"),data=await r.json();
  galleryJobs=data.jobs||[];galleryQueuePage=Math.min(galleryQueuePage,Math.max(1,Math.ceil(galleryJobs.length/GALLERY_QUEUE_PAGE_SIZE)));gallerySettings=data.settings||gallerySettings;
  $("gallery-setting-output").textContent=gallerySettings.gtbSaveDir||gallerySettings.saveDir||"GTB 未返回保存目录";
  $("gallery-setting-delay").textContent=`${gallerySettings.minDelay}–${gallerySettings.maxDelay} 秒`;
  $("gallery-setting-resume").textContent=gallerySettings.autoResumeMinutes?`${gallerySettings.autoResumeMinutes} 分钟` : "手动继续";
  $("gallery-setting-temp").textContent=gallerySettings.deleteTemp?"验证成功后删除":"保留临时文件";
  galleryServiceConnected=true;
  const serviceStatus=$("gallery-service-status");if(serviceStatus)serviceStatus.textContent="● 内置导入引擎已连接";
  renderGalleryJobs();
  if(galleryPollTimer)clearTimeout(galleryPollTimer);
  if(galleryJobs.some(x=>["queued","running","waiting"].includes(x.status)))galleryPollTimer=setTimeout(loadGalleryState,2500);
 }catch(err){
  galleryServiceConnected=false;
  const serviceStatus=$("gallery-service-status");if(serviceStatus)serviceStatus.textContent="● 内置导入引擎不可用";
  galleryMessage("无法连接 ComicBox 内置画廊引擎："+(err.message||err),true);
  if(galleryPollTimer)clearTimeout(galleryPollTimer);
  galleryPollTimer=setTimeout(loadGalleryState,10000);
 }
}
$("gallery-add-job").onclick=async()=>{
 const input=$("gallery-url"),url=input.value.trim();
 if(!url){galleryMessage("请先输入画廊 URL。",true);return;}
 if(!/^https?:\/\/(?:www\.)?e-hentai\.org\/g\/\d+\/[0-9a-f]+\/?(?:\?.*)?$/i.test(url)){galleryMessage("目前只支持 E-Hentai 画廊地址。",true);return;}
 try{
  const r=await api("/api/admin/gallery/jobs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url})});
  const job=await r.json();input.value="";galleryMessage("已添加真实下载任务："+(job.title||job.url));await loadGalleryState();
 }catch(err){galleryMessage("添加任务失败："+(err.message||err),true);}
};
$("gallery-job-list").onclick=async e=>{
 const b=e.target.closest("button[data-gallery-action]");if(!b)return;
 const card=b.closest("[data-job-id]"),id=card?.dataset.jobId,action=b.dataset.galleryAction;if(!id)return;
 b.disabled=true;
 try{await api(`/api/admin/gallery/jobs/${encodeURIComponent(id)}/${action}`,{method:"POST"});await loadGalleryState();}
 catch(err){galleryMessage("任务操作失败："+(err.message||err),true);b.disabled=false;}
};
$("gallery-clear-done").onclick=async()=>{
 const done=galleryJobs.filter(x=>x.status==="done");
 for(const job of done){try{await api(`/api/admin/gallery/jobs/${encodeURIComponent(job.id)}/remove`,{method:"POST"});}catch{}}
 await loadGalleryState();
};
// Admin UI preview: page navigation only; all displayed values are mock data.
const adminTitles={dashboard:["仪表盘","漫画库与服务运行情况总览"],library:["漫画库管理","漫画资源位置与格式概览"],folders:["目录管理","查看漫画库目录结构"],scan:["扫描与索引","扫描任务与索引状态"],database:["数据库管理","数据库连接与存储信息"],system:["系统状态","服务运行环境与资源信息"],logs:["系统日志","查看服务事件与运行日志"],settings:["系统设置","ComicBox 基础配置" ]};
function showAdminPage(name){const page=adminTitles[name]?name:"dashboard";document.querySelectorAll("[data-admin-page]").forEach(b=>b.classList.toggle("active",b.dataset.adminPage===page));document.querySelectorAll("[data-admin-panel]").forEach(x=>x.classList.toggle("active",x.dataset.adminPanel===page));$("admin-page-title").textContent=adminTitles[page][0];$("admin-page-description").textContent=adminTitles[page][1];if(page==="settings")loadAdminSettings();if(page==="folders")loadAdminDirectories();if(page==="database")loadAdminDatabase();if(page==="scan"){loadAdminScanStatus();startAdminScanRefresh();}else stopAdminScanRefresh();if(page==="system"){loadAdminSystemStatus();startAdminSystemRefresh();}else stopAdminSystemRefresh();if(page==="library")loadAdminLibrary();if(page==="logs"){loadAdminLogs();startAdminLogsRefresh();}else stopAdminLogsRefresh();}

let adminScanTimer=null,adminScanLoading=false;
function isAdminScanActive(){return !$("admin-view").hidden&&document.querySelector('[data-admin-panel="scan"].active')&&document.visibilityState==="visible";}
function stopAdminScanRefresh(){if(adminScanTimer){clearInterval(adminScanTimer);adminScanTimer=null;}}
function startAdminScanRefresh(){stopAdminScanRefresh();if(!isAdminScanActive())return;adminScanTimer=setInterval(()=>{if(isAdminScanActive())loadAdminScanStatus();else stopAdminScanRefresh();},2500);}
function scanDuration(seconds){const n=Math.max(0,Math.floor(Number(seconds)||0));return `${Math.floor(n/60)}分${n%60}秒`;}
async function loadAdminScanStatus(){if(adminScanLoading)return;adminScanLoading=true;try{
 const r=await api("/api/admin/scan/status"),d=await r.json(),t=d.task||{},running=!!t.running;
 $("scan-indexed").textContent=Number(d.indexed_count||0).toLocaleString();
 $("scan-processed").textContent=Number(t.processed||0).toLocaleString();
 $("scan-failed").textContent=Number(t.failed||0).toLocaleString();
 const pct=Math.max(0,Math.min(100,Number(t.progress_percent)||0));$("scan-progress-bar").style.width=pct+"%";$("scan-progress-percent").textContent=pct.toFixed(1)+"%";
 $("scan-progress-label").textContent=t.current_file?`正在处理：${t.current_file}`:(t.status==="completed"?"最近一次扫描已完成":t.status==="failed"?"最近一次扫描失败":t.status==="interrupted"?"上次扫描因服务重启而中断":"等待扫描任务");
 const statusLabels={running:"● 扫描中",pausing:"● 正在暂停",paused:"● 已暂停",cancelling:"● 正在取消",cancelled:"● 已取消",completed:"● 已完成",failed:"● 扫描失败",interrupted:"● 上次扫描中断",starting:"● 正在启动",idle:"● 空闲"};$("scan-status-pill").textContent=statusLabels[t.status]||"● 空闲";
 const elapsed=t.started_at?(t.finished_at||Date.now()/1000)-Number(t.started_at):Number(t.duration_seconds)||0;
 $("scan-details-grid").innerHTML=[["扫描类型",t.scan_type==="full"?"完整扫描":t.scan_type==="incremental"?"增量扫描":"—"],["待处理",Math.max(0,Number(t.total||0)-Number(t.processed||0)).toLocaleString()],["耗时",scanDuration(elapsed)],["成功",Number(t.success||0).toLocaleString()],["开始时间",t.started_at?new Date(Number(t.started_at)*1000).toLocaleString():"—"],["任务状态",t.status||"idle"]].map(([a,b])=>`<div><small>${String(a)}</small><b>${String(b)}</b></div>`).join("");
 const diff=[["新增",t.added||0],["变更",t.changed||0],["未变化",t.unchanged||0],["移除",t.removed||0],["错误",t.errors??t.failed??0]];
 $("scan-diff-grid").innerHTML=diff.map(([a,b])=>`<div><small>${a}</small><b>${Number(b).toLocaleString()}</b></div>`).join("");
 try{const er=await(await api("/api/admin/scan/errors?limit=8")).json();$("scan-errors-list").textContent=er.items?.length?er.items.map(x=>`${x.comic_path} · ${x.error_type}: ${x.message}`).join("\n"):"暂无扫描错误";}catch{$("scan-errors-list").textContent="暂时无法读取错误明细";}
 $("scan-empty-state").hidden=!!t.task_id;
 $("scan-start-full").disabled=running;$("scan-start-incremental").disabled=running;$("scan-start-full").textContent=running?"扫描进行中…":"启动完整扫描";
 const paused=t.status==="paused", pausing=t.status==="pausing", cancelling=t.status==="cancelling";
 $("scan-pause").disabled=!running||paused||pausing||cancelling;
 $("scan-resume").disabled=!running||(!paused&&!pausing)||cancelling;
 $("scan-cancel").disabled=!running||cancelling;
 $("scan-pause").textContent=pausing?"正在暂停…":"暂停扫描";
 $("scan-resume").textContent=paused?"继续扫描":"继续扫描";
 $("scan-cancel").textContent=cancelling?"正在取消…":"取消扫描";
 if(t.error){$("scan-message").textContent="扫描失败："+t.error;$("scan-message").className="admin-settings-message error";}else if(t.status==="completed"){$("scan-message").textContent=`扫描完成：成功 ${t.success||0}，失败 ${t.failed||0}。`;$("scan-message").className="admin-settings-message success";}else if(t.status==="paused"){$("scan-message").textContent="扫描已暂停；可以继续或取消。";$("scan-message").className="admin-settings-message";}else if(t.status==="cancelled"){$("scan-message").textContent="扫描已取消；本次未完成结果未覆盖现有索引。";$("scan-message").className="admin-settings-message";}else if(running){$("scan-message").textContent="扫描正在后台运行；离开此页面不会中断任务。";$("scan-message").className="admin-settings-message";}
 }catch(e){$("scan-message").textContent="读取扫描状态失败："+(e.message||e);$("scan-message").className="admin-settings-message error";}finally{adminScanLoading=false;}}
async function startScan(type){const id=type==="full"?"scan-start-full":"scan-start-incremental",b=$(id);if(b)b.disabled=true;try{const r=await api(`/api/admin/scan/start?scan_type=${type}`,{method:"POST"}),d=await r.json();if(!r.ok)throw new Error(d.detail||d.message||"扫描启动失败");$("scan-message").textContent=d.message||"扫描请求已提交";await loadAdminScanStatus();}catch(e){$("scan-message").textContent="启动扫描失败："+(e.message||e);if(b)b.disabled=false;}}
$("scan-start-full")?.addEventListener("click",()=>startScan("full"));
$("scan-start-incremental")?.addEventListener("click",()=>startScan("incremental"));
$("scan-refresh")?.addEventListener("click",loadAdminScanStatus);
async function scanControlAction(action){const ids={pause:"scan-pause",resume:"scan-resume",cancel:"scan-cancel"},button=$(ids[action]);if(button)button.disabled=true;try{const r=await api(`/api/admin/scan/${action}`,{method:"POST"}),d=await r.json();if(!r.ok)throw new Error(d.detail||d.message||"操作失败");$("scan-message").textContent=d.message||"操作已提交";$("scan-message").className="admin-settings-message";await loadAdminScanStatus();}catch(e){$("scan-message").textContent=(e.message||e);$("scan-message").className="admin-settings-message error";await loadAdminScanStatus();}}
$("scan-pause")?.addEventListener("click",()=>scanControlAction("pause"));
$("scan-resume")?.addEventListener("click",()=>scanControlAction("resume"));
$("scan-cancel")?.addEventListener("click",()=>{if(confirm("确定取消当前扫描？本次未完成扫描结果不会覆盖现有索引。"))scanControlAction("cancel");});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"&&isAdminScanActive()){loadAdminScanStatus();startAdminScanRefresh();}else stopAdminScanRefresh();});

let adminLogsPage=1, adminLogsPages=1, adminLogsTimer=null, adminLogsDebounce=null, adminLogsLoading=false;
function isAdminLogsActive(){return !$("admin-view").hidden&&document.querySelector('[data-admin-panel="logs"].active')&&document.visibilityState==="visible";}
function stopAdminLogsRefresh(){if(adminLogsTimer){clearInterval(adminLogsTimer);adminLogsTimer=null;}}
function startAdminLogsRefresh(){stopAdminLogsRefresh();if(!isAdminLogsActive())return;adminLogsTimer=setInterval(()=>{if(isAdminLogsActive())loadAdminLogs();else stopAdminLogsRefresh();},15000);}
function logQueryString(includePage=true){
 const params=new URLSearchParams();
 const level=$("admin-logs-level")?.value||"",category=$("admin-logs-category")?.value||"",q=$("admin-logs-search")?.value.trim()||"";
 if(level)params.set("level",level);if(category)params.set("category",category);if(q)params.set("q",q);
 const start=$("admin-logs-start")?.value,end=$("admin-logs-end")?.value;
 if(start){const v=Date.parse(start);if(Number.isFinite(v))params.set("start",String(v/1000));}
 if(end){const v=Date.parse(end);if(Number.isFinite(v))params.set("end",String(v/1000));}
 if(includePage){params.set("page",String(adminLogsPage));params.set("page_size","50");}
 return params.toString();
}
function logDate(value){const d=new Date(Number(value)*1000);return Number.isNaN(d.getTime())?"—":d.toLocaleString();}
function logLevelClass(level){return "log-level-"+String(level||"INFO").toLowerCase();}
async function loadAdminLogs(){
 const message=$("admin-logs-message");if(!message||adminLogsLoading||!isAdminLogsActive())return;adminLogsLoading=true;
 message.textContent="正在读取系统日志…";message.className="admin-settings-message";
 try{
  const response=await api("/api/admin/logs?"+logQueryString());const data=await response.json();
  $("log-count-total").textContent=Number(data.overall_total??data.total??0).toLocaleString();
  for(const level of ["INFO","WARNING","ERROR","CRITICAL"])$("log-count-"+level.toLowerCase()).textContent=Number(data.counts?.[level]||0).toLocaleString();
  const category=$("admin-logs-category"),selected=category.value;
  category.replaceChildren();const allOption=document.createElement("option");allOption.value="";allOption.textContent="全部分类";category.append(allOption);
  for(const name of data.categories||[]){const option=document.createElement("option");option.value=name;option.textContent=name;category.append(option);}
  category.value=(data.categories||[]).includes(selected)?selected:"";
  const list=$("admin-log-list");list.replaceChildren();
  if(!data.items?.length){const empty=document.createElement("div");empty.className="admin-log-empty";empty.textContent="没有符合条件的日志记录。";list.append(empty);}
  else for(const item of data.items){
   const row=document.createElement("article");row.className="admin-log-row";
   const time=document.createElement("time");time.textContent=logDate(item.created_at);
   const level=document.createElement("b");level.className=logLevelClass(item.level);level.textContent=item.level;
   const body=document.createElement("div");body.className="admin-log-body";
   const heading=document.createElement("div");heading.className="admin-log-heading";
   const event=document.createElement("strong");event.textContent=item.event||"event";
   const categoryTag=document.createElement("span");categoryTag.textContent=item.category||"system";
   heading.append(event,categoryTag);
   const detail=document.createElement("p");detail.textContent=item.message||"";
   const source=document.createElement("small");source.textContent=item.source||"comicbox";
   body.append(heading,detail,source);row.append(time,level,body);list.append(row);
  }
  adminLogsPages=Number(data.pages||1);adminLogsPage=Number(data.page||1);
  $("admin-logs-count").textContent=`共 ${Number(data.total||0).toLocaleString()} 条记录`;
  $("admin-logs-page").textContent=`第 ${adminLogsPage} / ${adminLogsPages} 页`;
  $("admin-logs-prev").disabled=adminLogsPage<=1;$("admin-logs-next").disabled=adminLogsPage>=adminLogsPages;
  message.textContent=`最后更新：${new Date().toLocaleTimeString()} · 自动刷新间隔 15 秒`;
  message.className="admin-settings-message success";
 }catch(err){message.textContent="读取日志失败："+(err.message||err);message.className="admin-settings-message error";}finally{adminLogsLoading=false;}
}
function scheduleAdminLogsRefresh(){if(adminLogsDebounce)clearTimeout(adminLogsDebounce);adminLogsDebounce=setTimeout(()=>{adminLogsPage=1;loadAdminLogs();},300);}
["admin-logs-search","admin-logs-level","admin-logs-category","admin-logs-start","admin-logs-end"].forEach(id=>$(id)?.addEventListener(id==="admin-logs-search"?"input":"change",scheduleAdminLogsRefresh));
$("admin-logs-refresh")?.addEventListener("click",loadAdminLogs);
$("admin-logs-prev")?.addEventListener("click",()=>{if(adminLogsPage>1){adminLogsPage--;loadAdminLogs();}});
$("admin-logs-next")?.addEventListener("click",()=>{if(adminLogsPage<adminLogsPages){adminLogsPage++;loadAdminLogs();}});
$("admin-logs-export")?.addEventListener("click",()=>{window.location.href="/api/admin/logs/export?"+logQueryString(false);});
$("admin-logs-cleanup")?.addEventListener("click",async()=>{
 if(!confirm("确定删除 90 天以前的历史日志吗？此操作不可撤销。"))return;
 const button=$("admin-logs-cleanup");button.disabled=true;
 try{const response=await api("/api/admin/logs/cleanup",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({older_than_days:90})});const result=await response.json();$("admin-logs-message").textContent=`清理完成，删除 ${result.deleted} 条历史日志。`;await loadAdminLogs();}
 catch(err){$("admin-logs-message").textContent="清理失败："+(err.message||err);}
 finally{button.disabled=false;}
});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"&&isAdminLogsActive()){loadAdminLogs();startAdminLogsRefresh();}else stopAdminLogsRefresh();});

let adminSystemRefreshTimer=null,adminSystemLoading=false;
function isAdminSystemActive(){return document.body.classList.contains("admin-active")&&document.querySelector('[data-admin-panel="system"]')?.classList.contains("active")&&document.visibilityState==="visible";}
function stopAdminSystemRefresh(){if(adminSystemRefreshTimer){clearInterval(adminSystemRefreshTimer);adminSystemRefreshTimer=null;}}
function startAdminSystemRefresh(){stopAdminSystemRefresh();if(!isAdminSystemActive())return;adminSystemRefreshTimer=setInterval(()=>{if(isAdminSystemActive())loadAdminSystemStatus();else stopAdminSystemRefresh();},5000);}
function openAdmin(){["library-view","detail-view","reader-view","admin-view"].forEach(id=>$(id).hidden=id!=="admin-view");document.body.classList.remove("library-active","reader-active");document.body.classList.add("admin-active");updateGlobalBackButton();window.scrollTo(0,0);showAdminPage("dashboard");}
function closeAdmin(){stopAdminLogsRefresh();stopAdminSystemRefresh();document.body.classList.remove("admin-active");show("library-view");}
$("admin-open").onclick=openAdmin;$("admin-nav").onclick=e=>{const b=e.target.closest("button[data-admin-page]");if(b)showAdminPage(b.dataset.adminPage)};document.querySelectorAll("[data-admin-jump]").forEach(b=>b.onclick=()=>showAdminPage(b.dataset.adminJump));


async function loadAdminDatabase(){
 const message=$("database-message");
 try{
  const data=await(await api("/api/admin/database")).json();
  const state=data.status==="accessible"?"可读取":data.status==="missing"?"文件不存在":"异常";
  $("database-info-grid").innerHTML=[statusCard("数据库类型","SQLite","当前应用主数据库"),statusCard("文件状态",state,data.check_type||"文件元数据"),statusCard("数据库大小",fmtGB(data.size_bytes),"主数据库文件"),statusCard("WAL / SHM",`${fmtGB(data.wal_size_bytes)} / ${fmtGB(data.shm_size_bytes)}`,"SQLite sidecar 文件")].join("");
  $("database-path-label").textContent=`数据库路径：${data.path} · 备份目录：${data.backup_directory}`;
  const rows=data.backups||[];
  const safeName=n=>String(n).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  $("database-backup-list").innerHTML=rows.length?rows.map(b=>`<tr><td>${safeName(b.name)}</td><td>${fmtGB(b.size_bytes)}</td><td>${new Date(b.created_at*1000).toLocaleString()}</td><td><button class="admin-text-button" data-db-download="${safeName(b.name)}">下载</button> <button class="admin-text-button" data-db-delete="${safeName(b.name)}">删除</button></td></tr>`).join(""):'<tr><td colspan="4">暂无备份</td></tr>';
  message.textContent=`数据库状态已更新 · ${rows.length} 个备份`;
  $("database-backup-list").querySelectorAll("[data-db-download]").forEach(b=>b.addEventListener("click",()=>{window.location.href="/api/admin/database/backups/"+encodeURIComponent(b.dataset.dbDownload);}));
  $("database-backup-list").querySelectorAll("[data-db-delete]").forEach(b=>b.addEventListener("click",async()=>{const name=b.dataset.dbDelete;if(!confirm(`确定删除备份 ${name}？`))return;try{await api("/api/admin/database/backups/"+encodeURIComponent(name),{method:"DELETE"});await loadAdminDatabase();}catch(e){message.textContent="删除失败："+(e.message||e);}}));
 }catch(err){message.textContent="读取数据库信息失败："+(err.message||err);}
}
$("database-refresh")?.addEventListener("click",loadAdminDatabase);
$("database-create-backup")?.addEventListener("click",async()=>{const b=$("database-create-backup"),m=$("database-message");b.disabled=true;b.textContent="备份中…";try{const r=await api("/api/admin/database/backups",{method:"POST"});const d=await r.json();m.textContent=`备份创建成功：${d.backup.name}（${fmtGB(d.backup.size_bytes)}）`;await loadAdminDatabase();}catch(e){m.textContent="备份失败："+(e.message||e);}finally{b.disabled=false;b.textContent="立即创建备份";}});
$("database-restore-button")?.addEventListener("click",async()=>{const input=$("database-restore-file"),file=input.files?.[0],m=$("database-message"),b=$("database-restore-button");if(!file){m.textContent="请先选择数据库备份文件。";return;}if(!confirm(`即将使用 ${file.name} 替换当前数据库。系统会先自动备份当前数据库。请确认没有扫描或写入任务正在运行。继续吗？`))return;b.disabled=true;b.textContent="恢复中…";try{const body=new FormData();body.append("file",file);const r=await api("/api/admin/database/restore",{method:"POST",body});const d=await r.json();
 const result=$("database-restore-result");
 const safe=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 result.hidden=false;
 result.innerHTML=`<h3>数据库恢复成功并已验证</h3><div class="admin-system-grid">${statusCard("上传来源",safe(d.source_name))}${statusCard("SQLite 完整性",safe(d.integrity_check))}${statusCard("数据库结构",safe(d.schema_check))}${statusCard("恢复后数据库大小",fmtGB(d.restored_size_bytes))}${statusCard("漫画记录数",Number(d.library_cache_count??0).toLocaleString(),`恢复前：${Number(d.before_library_cache_count??0).toLocaleString()} · 上传备份：${Number(d.source_library_cache_count??0).toLocaleString()}`)}${statusCard("数据表数量",safe(d.table_count))}</div><p>恢复前安全备份：<b>${safe(d.safety_backup)}</b>（已保留，可用于回滚）</p><p>验证时间：${new Date(Number(d.verified_at)*1000).toLocaleString()}</p>`;
 m.textContent="恢复完成：上传文件已写入当前数据库，并通过恢复后完整性与记录数验证。";
 input.value="";await loadAdminDatabase();}catch(e){m.textContent="恢复失败："+(e.message||e);}finally{b.disabled=false;b.textContent="上传并恢复数据库";}});

function fmtDuration(seconds){if(seconds==null||!Number.isFinite(Number(seconds)))return "不可用";const s=Math.max(0,Number(seconds)),d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return `${d?d+"天 ":""}${h}小时 ${m}分钟`; }
function fmtGB(bytes){if(bytes==null)return "不可用";const n=Number(bytes);return n>=1073741824?`${(n/1073741824).toFixed(2)} GB`:n>=1048576?`${(n/1048576).toFixed(2)} MB`:n>=1024?`${(n/1024).toFixed(1)} KB`:`${n} B`;}
function fmtRate(bytes){if(bytes==null)return "采样中…";const n=Number(bytes);return n>=1048576?`${(n/1048576).toFixed(2)} MB/s`:n>=1024?`${(n/1024).toFixed(1)} KB/s`:`${n.toFixed(0)} B/s`;}
function statusCard(label,value,detail=""){return `<div><small>${label}</small><b>${value}</b><em>${detail}</em></div>`;}
async function loadAdminSystemStatus(){
 if(adminSystemLoading)return;adminSystemLoading=true;
 const refresh=$("system-status-refresh");if(refresh)refresh.disabled=true;
 try{const r=await api("/api/admin/system-status");const d=await r.json();
 const service=d.service||{};$("system-service-grid").innerHTML=[statusCard("服务状态",service.status==="running"?"运行正常":"异常",service.name),statusCard("容器运行时间",fmtDuration(service.container_uptime_seconds),"根据容器 PID 1 启动时间估算") ,statusCard("应用运行时间",fmtDuration(service.app_uptime_seconds),`主进程 PID ${service.main_pid??"—"}`),statusCard("监听地址",service.listen,"容器内部监听"),statusCard("版本",service.version,"应用版本"),statusCard("容器进程数",service.process_count==null?"不可用":`${service.process_count} 个`,`主进程 PID ${service.main_pid??"—"}`)].join("");
 const x=d.resources||{};$("system-resource-grid").innerHTML=[statusCard("CPU 使用率",x.cpu_percent==null?"暂不可用":`${x.cpu_percent}%`,"容器 CPU 采样值；首次读取可能暂无数据"),statusCard("内存工作集",fmtGB(x.memory_current_bytes),`原始缓存 ${fmtGB(x.memory_cache_bytes)} · 限制 ${fmtGB(x.memory_limit_bytes)}`),statusCard("内存占用率",x.memory_percent==null?"暂不可用":`${x.memory_percent}%`,"相对于容器内存限制"),statusCard("CPU 可见核心",x.cpu_count_visible??"不可用",`采样间隔 ${x.cpu_sample_interval_seconds??"—"} 秒 · 仅当前容器`)].join("");
 const disk=(name,v)=>statusCard(name,v.available?`${fmtGB(v.used_bytes)} / ${fmtGB(v.total_bytes)}`:"不可用",v.available?`已用 ${v.used_percent}% · 可用 ${fmtGB(v.free_bytes)} · ${v.filesystem||"文件系统未知"} · 挂载 ${v.mountpoint||"未知"}`:`${v.path} · ${v.error||"目录不可用"}`);
 $("system-storage-grid").innerHTML=[disk("漫画库文件系统",d.storage.library),disk("数据目录文件系统",d.storage.data)].join("");
 const db=d.database||{};$ ("system-db-grid").innerHTML=[statusCard("文件状态",db.status==="accessible"?"可读取":db.status==="missing"?"文件不存在":"异常",db.check_type||"文件元数据"),statusCard("数据库文件",fmtGB(db.size_bytes),db.path),statusCard("WAL / SHM",`${fmtGB(db.wal_size_bytes)} / ${fmtGB(db.shm_size_bytes)}`,"SQLite 写前日志 / 共享内存"),statusCard("完整性检查","未自动执行","点击按钮手动检查")].join("");
 const net=d.network||{};$ ("system-network-grid").innerHTML=[statusCard("累计接收",fmtGB(net.rx_bytes),"容器网络接口"),statusCard("累计发送",fmtGB(net.tx_bytes),"容器网络接口"),statusCard("实时接收速率",fmtRate(net.rx_bytes_per_second),"两次采样计算；首次采样不可用"),statusCard("实时发送速率",fmtRate(net.tx_bytes_per_second),"两次采样计算；首次采样不可用")].join("");
 const g=d.gtb||{};const gtbStatus=({connected:"已连接",unpaired:"未配对",auth_failed:"Token 认证失败",forbidden:"访问被拒绝",timeout:"连接超时",unavailable:"无法连接",service_error:"GTB 服务异常",http_error:"HTTP 请求异常",error:"检查异常"})[g.status]||g.status||"未知";const authStatus=({authenticated:"Token 已认证",rejected:"Token 被拒绝",forbidden:"权限被拒绝",not_confirmed:"尚未确认",not_checked:"未检查"})[g.auth_status]||"未检查";$ ("system-gtb-grid").innerHTML=[statusCard("连接状态",gtbStatus,g.configured?`HTTP ${g.http_status??"—"} · 响应时间 ${g.latency_ms??"—"} ms`:"尚未配置 GTB"),statusCard("Token 认证",authStatus,"通过现有 /api/v1/health 检查；GTB 不提供 API 版本机制")].join("");
 $("system-status-updated").textContent=`数据更新时间：${new Date(d.generated_at*1000).toLocaleString()} · 数据范围：ComicBox 容器`;
 }catch(err){$("system-status-updated").textContent=`读取系统状态失败：${err.message||err}`;}finally{if(refresh)refresh.disabled=false;adminSystemLoading=false;}
}
$("system-status-refresh")?.addEventListener("click",loadAdminSystemStatus);
$("system-db-check")?.addEventListener("click",async()=>{const button=$("system-db-check");button.disabled=true;button.textContent="检查中…";try{const result=await(await api("/api/admin/system-status/database-check",{method:"POST"})).json();alert(result.status==="ok"?`SQLite 完整性检查通过（${result.duration_ms} ms）`:`SQLite 检查结果：${result.status} · ${result.detail||""}`);}catch(err){alert("数据库检查失败："+(err.message||err));}finally{button.disabled=false;button.textContent="执行完整性检查";}});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"&&isAdminSystemActive()){loadAdminSystemStatus();startAdminSystemRefresh();}else stopAdminSystemRefresh();});

async function loadAdminSettings(){
 const message=$("admin-settings-message");message.textContent="正在读取服务器配置…";message.className="admin-settings-message";
 try{
  const cfg=await(await api("/api/admin/settings")).json();
  $("setting-library-root").textContent=cfg.library_root||"—";
  $("setting-library-input").value=cfg.library_root||"";
  $("setting-database-path").textContent=cfg.database_path||"—";
  $("setting-host").textContent=cfg.host||"—";
  $("setting-port").textContent=String(cfg.port??"—");
  $("setting-max-entries").textContent=Number(cfg.max_archive_entries||0).toLocaleString();
  $("setting-library-status").textContent=cfg.library_available?"目录存在且可访问":"目录不存在或不可访问";
  $("setting-db-status").textContent=cfg.database_exists?`文件存在 · ${formatBytes(cfg.database_size)}`:"数据库文件尚未创建";
  $("setting-library-result").textContent=cfg.library_available?"目录可访问":"目录不可访问";
  $("setting-db-result").textContent=cfg.database_exists?`文件可读取 · ${formatBytes(cfg.database_size)}`:"数据库文件尚未创建";
  message.textContent="已读取当前服务器的实际运行配置。配置为只读显示。";message.className="admin-settings-message success";
 }catch(err){message.textContent=`读取配置失败：${err.message||err}`;message.className="admin-settings-message error";}
}
function formatBytes(bytes){const n=Number(bytes)||0;if(n<1024)return `${n} B`;if(n<1048576)return `${(n/1024).toFixed(1)} KB`;if(n<1073741824)return `${(n/1048576).toFixed(1)} MB`;return `${(n/1073741824).toFixed(2)} GB`;}
$("admin-settings-reload").onclick=loadAdminSettings;
$("admin-test-api").onclick=async()=>{const out=$("setting-api-result");out.textContent="检测中…";try{const result=await(await api("/api/health")).json();out.textContent=result.status==="ok"?`连接正常 · ${result.version||"API OK"}`:"服务返回异常状态";}catch(err){out.textContent=`连接失败：${err.message||err}`;}};
$("admin-test-library").onclick=async()=>{const out=$("setting-library-result");out.textContent="检测中…";try{const cfg=await(await api("/api/admin/settings")).json();out.textContent=cfg.library_available?`目录可访问：${cfg.library_root}`:`目录不可访问：${cfg.library_root}`;}catch(err){out.textContent=`检测失败：${err.message||err}`;}};
$("admin-test-db").onclick=async()=>{const out=$("setting-db-result");out.textContent="检测中…";try{const cfg=await(await api("/api/admin/settings")).json();out.textContent=cfg.database_exists?`数据库文件存在 · ${formatBytes(cfg.database_size)}`:"数据库文件尚未创建";}catch(err){out.textContent=`检测失败：${err.message||err}`;}};

let adminFoldersPath="",adminFolderItems=[];
function renderAdminFolderRows(){
 const list=$("admin-folders-list"),query=($("admin-folders-search")?.value||"").trim().toLocaleLowerCase();
 const sort=$("admin-folders-sort")?.value||"name";
 let items=adminFolderItems.filter(item=>item.name.toLocaleLowerCase().includes(query));
 items.sort((a,b)=>{
  if(sort==="comic_desc")return b.recursive_comic_count-a.recursive_comic_count;
  if(sort==="comic_asc")return a.recursive_comic_count-b.recursive_comic_count;
  if(sort==="size_desc")return b.archive_bytes-a.archive_bytes;
  if(sort==="size_asc")return a.archive_bytes-b.archive_bytes;
  if(sort==="index_desc")return b.indexed_comic_count-a.indexed_comic_count;
  return a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:"base"});
 });
 list.replaceChildren();
 if(!items.length){const empty=document.createElement("p");empty.className="admin-muted";empty.textContent=query?"没有匹配的目录。":"此目录下没有可访问的子目录。";list.append(empty);return;}
 for(const item of items){
  const row=document.createElement("div");row.className="admin-folder-row";
  const open=document.createElement("button");open.type="button";open.className="admin-folder-open";
  open.innerHTML='<span aria-hidden="true">📁</span><span></span><span aria-hidden="true">›</span>';open.children[1].textContent=item.name;open.onclick=()=>loadAdminDirectories(item.path);
  const stats=document.createElement("span");stats.className="admin-folder-stats";
  const state=item.index_status==="indexed"?"已索引":item.index_status==="partial"?"部分索引":"未索引";
  stats.textContent=`${item.recursive_comic_count} 部漫画 · ${formatBytes(item.archive_bytes||0)} · ${item.recursive_directory_count} 个子目录 · ${state} ${item.indexed_comic_count||0}/${item.recursive_comic_count}`;
  row.append(open,stats);list.append(row);
 }
}
async function loadAdminDirectories(path=""){
 const list=$("admin-folders-list"),message=$("admin-folders-message");
 if(!list)return;
 list.textContent="正在读取真实目录…";message.textContent="正在读取目录信息…";message.className="admin-settings-message";
 try{
  const url="/api/admin/directories"+(path?"?path="+encodeURIComponent(path):"");
  const response=await api(url),data=await response.json();
  if(!response.ok)throw new Error(data.detail||"目录读取失败");
  adminFoldersPath=data.current;
  $("admin-folders-current").textContent=data.current;
  $("admin-folders-root").textContent="活动漫画库根目录："+data.active_root;
  const storage=data.storage||{},indexLabel=data.index_status==="indexed"?"已全部索引":data.index_status==="partial"?"部分索引":"尚未建立索引";
  $("admin-folders-summary").innerHTML=[
   ["当前目录",data.current],["递归漫画",Number(data.recursive_comic_count||0)],
   ["目录容量",formatBytes(data.archive_bytes||0)],["下级目录",Number(data.directory_count||0)],
   ["存储状态",storage.status==="available"?"容器内可访问":"不可访问"],
   ["索引状态",`${indexLabel} · ${data.indexed_comic_count||0}/${data.recursive_comic_count||0}`]
  ].map(([label,value])=>`<div><small>${String(label)}</small><b>${String(value)}</b></div>`).join("");
  $("admin-folders-up").disabled=!data.parent;
  $("admin-folders-up").onclick=()=>{if(data.parent)loadAdminDirectories(data.parent)};
  $("admin-folders-root-button").onclick=()=>loadAdminDirectories(data.mount_root);
  adminFolderItems=data.directories||[];renderAdminFolderRows();
  const warning=data.stats_truncated||data.stats_errors>0;
  message.textContent=`目录读取成功 · 容器内访问：${storage.status==="available"?"正常":"异常"} · NAS 远端健康：${storage.remote_nas_health==="unknown"?"未检测":"未知"} · 挂载点：${storage.mountpoint||"未识别"} · 索引：${data.indexed_comic_count||0}/${data.recursive_comic_count||0}。${storage.note||""}${warning?" · 部分统计达到安全上限或遇到不可读项目":""}`;
  message.className=`admin-settings-message ${warning?"":"success"}`;
 }catch(error){list.textContent="目录读取失败："+(error.message||error);message.textContent="请检查 NAS 挂载状态和容器目录权限。";message.className="admin-settings-message error";}
}
$("admin-folders-search")?.addEventListener("input",renderAdminFolderRows);
$("admin-folders-sort")?.addEventListener("change",renderAdminFolderRows);
$("admin-folders-refresh")?.addEventListener("click",()=>loadAdminDirectories(adminFoldersPath));

let adminPickerCurrent="",adminPickerSelected="",adminPickerTarget="settings";
async function loadAdminPickerDirectory(path){
 const list=$("admin-picker-list");list.innerHTML="<p>正在读取目录…</p>";
 try{
  const url="/api/admin/directories"+(path?"?path="+encodeURIComponent(path):"");
  const data=await(await api(url)).json();
  adminPickerCurrent=data.current;adminPickerSelected=data.current;
  $("admin-picker-current").textContent=data.current;
  $("admin-picker-selected").textContent="当前选择："+data.current;
  $("admin-picker-up").disabled=!data.parent;
  $("admin-picker-up").onclick=()=>{if(data.parent)loadAdminPickerDirectory(data.parent)};
  $("admin-picker-confirm").disabled=false;
  if(!data.directories.length){list.innerHTML="<p>此目录下没有可浏览的子目录。</p>";return;}
  list.innerHTML="";
  data.directories.forEach(item=>{
   const button=document.createElement("button");button.type="button";button.className="admin-picker-dir";
   button.innerHTML='<span class="folder-glyph">📁</span><span></span><span aria-hidden="true">›</span>';
   button.children[1].textContent=item.name;
   button.onclick=()=>loadAdminPickerDirectory(item.path);
   list.appendChild(button);
  });
 }catch(err){
  list.innerHTML="";const p=document.createElement("p");p.textContent="读取目录失败："+(err.message||err);list.appendChild(p);
  $("admin-picker-confirm").disabled=true;
 }
}
$("admin-browse-library-root").onclick=async()=>{
 adminPickerTarget="settings";
 $("admin-directory-picker").hidden=false;
 const initial=$("setting-library-input").value.trim()||"/library/ComicBox-Imports";
 await loadAdminPickerDirectory(initial);
};
$("admin-picker-close").onclick=()=>$("admin-directory-picker").hidden=true;
$("admin-directory-picker").onclick=e=>{if(e.target.id==="admin-directory-picker")$("admin-directory-picker").hidden=true;};

$("admin-picker-confirm").onclick=()=>{
 if(!adminPickerSelected)return;
 $("setting-library-input").value=adminPickerSelected;
 $("admin-settings-message").textContent="已选择目录，请点击“应用路径”完成切换。";
 $("admin-settings-message").className="admin-settings-message";
 $("admin-directory-picker").hidden=true;
};
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("admin-directory-picker").hidden)$("admin-directory-picker").hidden=true;});
$("admin-save-library-root").onclick=async()=>{
 const input=$("setting-library-input"),button=$("admin-save-library-root"),path=input.value.trim();
 if(!path){$("admin-settings-message").textContent="请输入漫画库目录路径。";$("admin-settings-message").className="admin-settings-message error";return;}
 if(!confirm(`确定将漫画库根目录切换为：\\n${path}\\n\\n不会移动或删除原漫画文件，切换后会重新扫描索引。`))return;
 button.disabled=true;button.textContent="正在应用…";
 try{
  const response=await api("/api/admin/library-root",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({path})});
  const result=await response.json();
  $("admin-settings-message").textContent=`路径已切换为 ${result.library_root}。后台正在重新建立索引。`;
  $("admin-settings-message").className="admin-settings-message success";
  await loadAdminSettings();
 }catch(err){
  $("admin-settings-message").textContent=`更改失败：${err.message||err}`;
  $("admin-settings-message").className="admin-settings-message error";
 }finally{button.disabled=false;button.textContent="应用路径";}
};
document.querySelectorAll("[data-copy-setting]").forEach(button=>button.onclick=async()=>{const value=$(button.dataset.copySetting)?.textContent||"";if(!value||value==="—")return;try{await navigator.clipboard.writeText(value);button.textContent="已复制";setTimeout(()=>button.textContent="复制",1200);}catch{button.textContent="复制失败";setTimeout(()=>button.textContent="复制",1200);}});


// GTB Service Token pairing: the saved credential is never fetched back into the browser.
async function loadGtbConnection(){
 const status=$("gtb-connection-status"),message=$("gtb-connection-message");
 try{
  const data=await(await api("/api/admin/gtb/connection")).json();
  status.textContent=data.paired?"已配对 · "+(data.base_url||""):"尚未配对";
  $("gtb-service-url").value=data.base_url||"http://gallerytocbx:8781";
  $("gtb-disconnect").disabled=!data.paired;
  message.textContent=data.paired?"已保存 Token（出于安全原因不回显）。如需更换，请输入新 Token 后重新配对。":"请输入 GTB 地址和 Service Token，然后测试连接。";
 }catch(err){status.textContent="状态读取失败";message.textContent="读取 GTB 连接状态失败："+err.message;message.className="admin-settings-message error";}
}
async function submitGtbPairing(save){
 const url=$("gtb-service-url").value.trim(),token=$("gtb-service-token").value;
 const message=$("gtb-connection-message"),button=$(save?"gtb-save-connection":"gtb-test-connection");
 if(!url||!token){message.textContent="请填写 GTB 服务地址和 Service Token。";message.className="admin-settings-message error";return;}
 button.disabled=true;button.classList.add("is-loading");button.textContent=save?"正在验证并保存…":"正在测试…";
 try{
  const endpoint=save?"/api/admin/gtb/connect":"/api/admin/gtb/test";
  const data=await(await api(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({base_url:url,token})})).json();
  message.textContent=save?"GTB Token 验证成功，配对信息已安全保存。":"GTB 连接和 Token 验证成功。";
  message.className="admin-settings-message success";
  if(save){$("gtb-service-token").value="";await loadGtbConnection();await loadGalleryState();}
 }catch(err){message.textContent="GTB 连接失败："+err.message;message.className="admin-settings-message error";}
 finally{button.disabled=false;button.classList.remove("is-loading");button.textContent=save?"验证并保存":"测试连接";}
}

const gtbModal=$("gtb-settings-modal");
$("open-gtb-settings").onclick=async()=>{gtbModal.hidden=false;document.body.classList.add("modal-open");await loadGtbConnection();$("gtb-service-url").focus();};
$("close-gtb-settings").onclick=()=>{gtbModal.hidden=true;document.body.classList.remove("modal-open");};
gtbModal.addEventListener("click",e=>{if(e.target===gtbModal){gtbModal.hidden=true;document.body.classList.remove("modal-open");}});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!gtbModal.hidden){gtbModal.hidden=true;document.body.classList.remove("modal-open");}});
$("gtb-test-connection").onclick=()=>submitGtbPairing(false);
$("gtb-save-connection").onclick=()=>submitGtbPairing(true);
$("gtb-disconnect").onclick=async()=>{
 const message=$("gtb-connection-message"),button=$("gtb-disconnect");
 if(!confirm("确定断开 GTB 配对？现有下载任务数据不会因此删除。"))return;
 button.disabled=true;button.classList.add("is-loading");
 try{await api("/api/admin/gtb/disconnect",{method:"POST"});$("gtb-service-token").value="";message.textContent="GTB 已断开配对。";message.className="admin-settings-message success";await loadGtbConnection();await loadGalleryState();}
 catch(err){message.textContent="断开失败："+err.message;message.className="admin-settings-message error";}
 finally{button.disabled=false;button.classList.remove("is-loading");}
};
loadGtbConnection().then(()=>loadGalleryState()).catch(()=>{});

// Alpha 1.23: initialize the visible library view state before loading cached or fresh data.
window.comicboxAuthReady?.then(authenticated=>{if(authenticated){show("library-view");loadLibrary()}});


(() => {
 const tab=document.querySelector(".admin-online-tab-tooltip");if(!tab)return;
 let timer=null,tip=null,lastEvent=null;
 const make=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text)el.textContent=text;return el;};
 const hide=()=>{if(timer)clearTimeout(timer);timer=null;if(tip){tip.remove();tip=null;}};
 tab.addEventListener("mouseenter",e=>{
  lastEvent=e;
  timer=setTimeout(()=>{
   tip=make("div","admin-hover-tooltip admin-online-tooltip-card");
   const head=make("div","admin-online-tooltip-head");
   head.append(make("span","admin-online-tooltip-icon","⇩"));
   const copy=make("div","admin-online-tooltip-copy");
   copy.append(make("b","","在线画廊导入"));
   copy.append(make("p","","输入画廊地址，获取作品信息与图片，并打包为 ComicBox CBX 文件。"));
   const tags=make("div","admin-online-tooltip-tags");
   ["元数据提取","断点续传","限流等待","CBX 自动打包"].forEach(t=>tags.append(make("span","",t)));
   copy.append(tags);head.append(copy);
   tip.append(head,make("span","admin-online-tooltip-status"+(galleryServiceConnected?"":" offline"),galleryServiceConnected?"● 内置导入引擎已连接":"● 正在检查导入服务连接"));
   document.body.appendChild(tip);
   const x=Math.min((lastEvent?.clientX||e.clientX)+14,window.innerWidth-365);
   const y=Math.min((lastEvent?.clientY||e.clientY)+18,window.innerHeight-150);
   tip.style.left=Math.max(8,x)+"px";tip.style.top=Math.max(8,y)+"px";
   requestAnimationFrame(()=>tip.classList.add("visible"));
  },1000);
 });
 tab.addEventListener("mousemove",e=>{lastEvent=e;if(tip){const x=Math.min(e.clientX+14,window.innerWidth-365);const y=Math.min(e.clientY+18,window.innerHeight-150);tip.style.left=Math.max(8,x)+"px";tip.style.top=Math.max(8,y)+"px";}});
 tab.addEventListener("mouseleave",hide);
 tab.addEventListener("blur",hide);
})();
