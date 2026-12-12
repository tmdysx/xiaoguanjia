"use strict";
/* 小管家的桌面外壳（Electron）。
   由 desktop.py 启动，Python 那边管后台、托盘、提醒；这里只管两件事：
   1. 主窗口：加载管家界面（http://127.0.0.1:端口）
   2. 内嵌浏览器：多个标签，每个是一个 WebContentsView，当前标签叠在界面「工作」右边那块区域上。
      开着本机 CDP 端口，Python（Playwright）接上来操作标着「管家」的那个标签 —— 你看到的就是管家在操作的。

   和 Python 的通信：标准输出发事件（一行一个 JSON）；命令走本机小口子（见 开命令口）。
   写法参考了 CatWork（Apache-2.0，github.com/Octane0411/CatWork）的 WebContentsView 嵌入方式。 */
const { app, BrowserWindow, WebContentsView, ipcMain, session, shell, Menu } = require("electron");
const path = require("path");
const http = require("http");
const crypto = require("crypto");

function 参数(名, 默认 = "") {
  const 前缀 = `--${名}=`;
  const 项 = process.argv.find((a) => a.startsWith(前缀));
  return 项 ? 项.slice(前缀.length) : 默认;
}
const 界面网址 = 参数("url", "http://127.0.0.1:8765");
const CDP端口 = 参数("cdp");
const 数据目录 = 参数("data");
const 图标 = 参数("icon");
const 浏览器分区 = "persist:butler-browser"; // 登录状态存这里，和界面本身分开

function 发事件(事件) {
  try { process.stdout.write(JSON.stringify(事件) + "\n"); } catch { /* Python 那边关了 */ }
}

if (数据目录) app.setPath("userData", 数据目录);
if (CDP端口) {
  app.commandLine.appendSwitch("remote-debugging-port", CDP端口);
  app.commandLine.appendSwitch("remote-debugging-address", "127.0.0.1");
}
app.setAppUserModelId("XiaoGuanJia.Butler.Desktop");
Menu.setApplicationMenu(null);

let 窗口 = null, 真退出 = false, 浏览位置 = null;

/* ---------- 内嵌浏览器：多标签 ----------
   当前标签摆到界面给的区域上，其他标签藏到看不见的角落（保持正常大小，藏着也能被管家操作、截图）。
   有一个标签标着「管家」：管家只操作这一个；没有时管家第一次要用就新开一个。 */
const 标签们 = new Map();  // id → { view, 图标, targetId }
let 当前标签 = 0, 管家标签 = 0, 下个标签 = 1, 会话准备好 = false;

/* 去掉 User-Agent 里的 Electron、外壳名，看起来和普通 Chrome 一样 */
function 普通UA(原) {
  return 原.split(" ").filter((段) => !/^(Electron|xiaoguanjia-shell)\//i.test(段)).join(" ");
}

function 准备会话() {
  if (会话准备好) return;
  会话准备好 = true;
  const 会话 = session.fromPartition(浏览器分区);
  会话.setUserAgent(普通UA(会话.getUserAgent()), "zh-CN,zh;q=0.9,en;q=0.8");
  // Electron 默认什么权限都给（摄像头、定位、通知…），网页一律不给，只留剪贴板写入和全屏
  const 允许 = new Set(["clipboard-sanitized-write", "fullscreen"]);
  会话.setPermissionRequestHandler((_wc, 权限, 回调) => 回调(允许.has(权限)));
  会话.setPermissionCheckHandler((_wc, 权限) => 允许.has(权限));
}

function 规范网址(网址) {
  网址 = String(网址 || "").trim();
  if (!网址) return "";
  if (!/^[a-z]+:/i.test(网址)) 网址 = /\s/.test(网址) || !网址.includes(".")
    ? "https://www.bing.com/search?q=" + encodeURIComponent(网址) : "https://" + 网址;
  return /^(https?:\/\/|about:blank$)/i.test(网址) ? 网址 : "";
}

function 新标签(网址 = "", { 管家 = false, 激活 = true } = {}) {
  准备会话();
  const id = 下个标签++;
  const view = new WebContentsView({
    webPreferences: { partition: 浏览器分区, sandbox: true, contextIsolation: true, backgroundThrottling: false },
  });
  view.setBackgroundColor("#FFFFFF");
  const 标 = { view, 图标: "", targetId: "" };
  标签们.set(id, 标);
  const wc = view.webContents;
  // 网页里开新窗口（target=_blank、window.open）：开成新标签
  wc.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) 新标签(url, { 激活: true });
    return { action: "deny" };
  });
  for (const 事 of ["did-navigate", "did-navigate-in-page", "page-title-updated", "did-start-loading", "did-stop-loading"]) wc.on(事, 报标签);
  wc.on("page-favicon-updated", (_e, 图标们) => { 标.图标 = 图标们[0] || ""; 报标签(); });
  wc.on("render-process-gone", (_e, 详情) => 发事件({ 事件: "浏览器崩溃", 原因: 详情.reason }));
  // 焦点在网页里时，截图快捷键（Ctrl+Alt+S 截这一屏、Ctrl+Alt+A 框选）也要能用：转给界面
  wc.on("before-input-event", (e, 输入) => {
    if (输入.type !== "keyDown" || !输入.control || !输入.alt) return;
    const 键 = String(输入.key).toLowerCase();
    if (键 !== "s" && 键 !== "a") return;
    e.preventDefault();
    if (窗口 && !窗口.isDestroyed()) 窗口.webContents.send("浏览器:快捷键", 键 === "s" ? "这一屏" : "框选");
  });
  窗口.contentView.addChildView(view);
  if (管家) 管家标签 = id;
  if (激活 || !当前标签) 当前标签 = id;
  wc.loadURL(规范网址(网址) || "about:blank").catch(() => {});
  摆好();
  报标签();
  return id;
}

function 关标签(id) {
  const 标 = 标签们.get(id);
  if (!标) return;
  标签们.delete(id);
  窗口.contentView.removeChildView(标.view);
  标.view.webContents.close();
  if (管家标签 === id) 管家标签 = 0;
  if (当前标签 === id) 当前标签 = [...标签们.keys()].pop() || 0;
  if (!标签们.size) 新标签();  // 至少留一个
  摆好();
  报标签();
}

function 切标签(id) {
  if (!标签们.has(id)) return;
  当前标签 = id;
  摆好();
  报标签();
}

function 摆好() {
  if (!窗口) return;
  const [宽, 高] = 窗口.getContentSize();
  const 大小 = 浏览位置 ? { width: 浏览位置.width, height: 浏览位置.height } : { width: 1280, height: 860 };
  for (const [id, 标] of 标签们) {
    标.view.setBounds(id === 当前标签 && 浏览位置 ? 浏览位置 : { x: 宽, y: 高, ...大小 });
  }
}

function 摆放(区) {
  浏览位置 = 区 && 区.width >= 20 && 区.height >= 20
    ? { x: Math.round(区.x), y: Math.round(区.y), width: Math.round(区.width), height: Math.round(区.height) } : null;
  摆好();
}

function 标签信息() {
  return {
    当前: 当前标签, 管家: 管家标签,
    标签: [...标签们].map(([id, { view, 图标 }]) => {
      const wc = view.webContents;
      return { id, 标题: wc.getTitle(), 网址: wc.getURL(), 图标, 加载中: wc.isLoading(),
        能后退: wc.navigationHistory.canGoBack(), 能前进: wc.navigationHistory.canGoForward() };
    }),
  };
}

let 报标签定时 = null;
function 报标签() {  // 合并一小段时间内的多次变化再发
  if (报标签定时) return;
  报标签定时 = setTimeout(() => {
    报标签定时 = null;
    if (窗口 && !窗口.isDestroyed()) 窗口.webContents.send("浏览器:标签", 标签信息());
  }, 50);
}

/* 管家要用的标签：没有就新开一个并切过去。返回它的 CDP targetId，Python 据此在 Playwright 里找到这一页 */
async function 管家的标签() {
  if (!标签们.has(管家标签)) 新标签("", { 管家: true, 激活: true });
  const 标 = 标签们.get(管家标签);
  if (!标.targetId) 标.targetId = await 查targetId(标.view.webContents);
  return { id: 管家标签, targetId: 标.targetId };
}

async function 查targetId(wc) {
  const 调试 = wc.debugger, 已连 = 调试.isAttached();
  if (!已连) 调试.attach("1.3");
  try { return (await 调试.sendCommand("Target.getTargetInfo")).targetInfo.targetId; }
  finally { if (!已连) 调试.detach(); }
}

/* ---------- 截图 ----------
   这一屏：capturePage；框选：先截这一屏，裁剪在界面里做；整页：CDP 截超出视口的整页（最长 15000 像素） */
const 整页最高 = 15000;  // 整页截图最多截这么高（CSS 像素），太长的页面只截上面

/* ---------- 整页截图：一屏一屏往下滚着截，界面里再拼成一张（见 工作.js 的 拼整页） ----------
   不用 CDP 的「截超出视口」：它会把视口临时拉得很高，网页重新排版，商品卡片的位置就对不上了。
   第一屏之后把吸顶 / 固定的元素（导航栏、悬浮按钮）先藏起来，免得每一屏都重复出现。 */

/* 这几个函数在网页里跑（用 toString 塞进去），不能用外面的变量 */
function 页内_准备() {
  return { 屏高: innerHeight, 页宽: innerWidth, 页高: document.documentElement.scrollHeight, 原位: scrollY };
}
async function 页内_滚到(y) {
  // 有的网站开了平滑滚动：强制立即滚到位，再等位置稳定（连续两次读到一样的值）
  const 根 = document.documentElement, 原 = 根.style.scrollBehavior;
  根.style.scrollBehavior = "auto";
  scrollTo({ top: y, left: 0, behavior: "instant" });
  let 上次 = -1;
  for (let i = 0; i < 20 && scrollY !== 上次; i++) { 上次 = scrollY; await new Promise((r) => setTimeout(r, 80)); }
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));  // 等画面真正画好
  await new Promise((r) => setTimeout(r, 150));  // 等懒加载的图
  根.style.scrollBehavior = 原;
  return scrollY;
}
function 页内_藏浮层(藏) {
  if (藏) {
    for (const e of document.querySelectorAll("body *")) {
      const 位 = getComputedStyle(e).position;
      if ((位 === "fixed" || 位 === "sticky") && !e.closest("[data-管家藏]")) { e.setAttribute("data-管家藏", e.style.visibility || "-"); e.style.visibility = "hidden"; }
    }
  } else {
    for (const e of document.querySelectorAll("[data-管家藏]")) {
      const 原 = e.getAttribute("data-管家藏");
      e.style.visibility = 原 === "-" ? "" : 原;
      e.removeAttribute("data-管家藏");
    }
  }
}
async function 页内_预滚(最高) {  // 慢慢滚到底再回来，让懒加载的商品图都加载出来
  const 原位 = scrollY, 底 = Math.min(document.documentElement.scrollHeight, 最高);
  for (let y = 0; y < 底; y += Math.max(300, innerHeight * 0.8)) { scrollTo({ top: y, behavior: "instant" }); await new Promise((r) => setTimeout(r, 120)); }
  scrollTo({ top: 原位, behavior: "instant" });
  await new Promise((r) => setTimeout(r, 400));
}
/* 商品卡片 = 同时带商品图和价格的最小块。量的是「这一屏」里的位置（相对视口的 CSS 像素），
   每个卡片元素打上编号，好在一屏一屏截的时候认出是不是同一张 */
function 页内_找卡片(整页 = false) {
  const 价格 = /([$¥￥€£]\s?\d[\d,]*(\.\d+)?)|(\d[\d,]*(\.\d+)?\s?(元|円))/;
  const 角标 = /^(sponsored|ad|广告|推广|new|sale|hot|top gift|cyber deal|best seller|previous|next|上一个|下一个|新品|热卖|包邮)$/i;
  const 图们 = [...document.images].filter((i) => { const r = i.getBoundingClientRect(); return r.width >= 60 && r.height >= 60; });
  const 候选 = new Set();
  for (const 图 of 图们) {
    let e = 图.parentElement;
    for (let 层 = 0; e && 层 < 8; 层++, e = e.parentElement) {
      if (e.getBoundingClientRect().width > innerWidth * 0.7) break;  // 太宽就不是单张卡片了
      if (价格.test(e.innerText || "")) { 候选.add(e); break; }
    }
  }
  const 像名字 = (s) => s && s.length >= 4 && s.length <= 150 && !价格.test(s) && !角标.test(s);
  window.__管家卡号 = window.__管家卡号 || 0;
  return [...候选].filter((c) => ![...候选].some((d) => d !== c && c.contains(d)))  // 只留最小的
    .map((c) => {
      const r = c.getBoundingClientRect();
      if (!c.dataset.管家卡) c.dataset.管家卡 = String(++window.__管家卡号);
      // 名字：优先用链接、标题里的文字（取最长的），再退回到普通文字行
      const 标题们 = [...c.querySelectorAll("h1,h2,h3,h4,a,[class*=title i],[class*=name i]")]
        .map((e) => (e.innerText || "").trim().replace(/\s+/g, " ")).filter(像名字);
      const 行们 = (c.innerText || "").split("\n").map((s) => s.trim()).filter(像名字);
      return { 号: c.dataset.管家卡, x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
        名字: 标题们.sort((a, b) => b.length - a.length)[0] || 行们[0] || "",
        价格: ((c.innerText || "").match(价格) || [""])[0] };
    })
    .filter((k) => k.w >= 80 && k.h >= 80 && (整页 || (k.y + k.h > 0 && k.y < innerHeight)));
}
function 页内_清卡号() { for (const e of document.querySelectorAll("[data-管家卡]")) delete e.dataset.管家卡; }

/* 一屏一屏收集到的卡片：同一张只记一次（完整露出来的那一屏）；最后按大小去掉不像商品的、排好顺序 */
function 整理卡片(卡片们) {
  const 中 = (a) => { const s = [...a].sort((x, y) => x - y); return s[Math.floor(s.length / 2)] || 0; };
  const 中宽 = 中(卡片们.map((k) => k.w)), 中高 = 中(卡片们.map((k) => k.h));
  if (卡片们.length >= 4) 卡片们 = 卡片们.filter((k) => k.w > 中宽 * 0.6 && k.w < 中宽 * 1.7 && k.h > 中高 * 0.5 && k.h < 中高 * 2);
  return 卡片们.sort((a, b) => (Math.abs(a.页y - b.页y) < 20 ? a.x - b.x : a.页y - b.页y));
}
const 页内 = (wc, 函数, ...参数) => wc.executeJavaScript(`(${函数.toString()})(...${JSON.stringify(参数)})`, true);
function 页内_藏滚动条(藏) {
  const 旧 = document.getElementById("管家-无滚动条");
  if (旧) 旧.remove();
  if (藏) {
    const 样式 = document.createElement("style");
    样式.id = "管家-无滚动条";
    样式.textContent = "html{scrollbar-width:none !important} html::-webkit-scrollbar{display:none !important}";
    document.head.appendChild(样式);
  }
}

/* 截整页、切商品时：面板比较窄的话，临时把网页缩小到相当于 1280 宽的电脑屏幕（窄了网页右边会被切掉），
   并藏掉页面滚动条；做完还原 */
const 截图页宽 = 1280;
async function 宽屏做(标, 做) {
  const wc = 标.view.webContents, 原缩放 = wc.getZoomFactor();
  const 缩放 = Math.min(原缩放, 标.view.getBounds().width / 截图页宽);
  if (缩放 < 原缩放 - 0.01) wc.setZoomFactor(缩放);
  await 页内(wc, 页内_藏滚动条, true);
  await new Promise((r) => setTimeout(r, 500));  // 等重新排版
  try { return await 做(wc); } finally {
    await 页内(wc, 页内_藏滚动条, false).catch(() => {});
    wc.setZoomFactor(原缩放);
  }
}

async function 整页图(wc, 收卡片 = false) {
  const 信息 = await 页内(wc, 页内_准备);
  const 高 = Math.min(信息.页高, 整页最高);
  const 段们 = [], 卡片们 = new Map();  // 号 → 卡片
  // 切商品时相邻两屏要重叠：步长 = 屏高 - 卡片高，保证每张卡片至少在某一屏里完整露出来
  let 步长 = 信息.屏高;
  if (收卡片) {
    // 在整页范围里找一遍卡片（去掉大小不像商品的），按偏高的那些卡片的高度算步长
    const 高们 = 整理卡片((await 页内(wc, 页内_找卡片, true)).map((k) => ({ ...k, 页y: k.y })))
      .map((k) => k.h).filter((h) => h < 信息.屏高).sort((a, b) => a - b);
    const 卡高 = 高们[Math.floor(高们.length * 0.9)] || 信息.屏高 * 0.5;
    步长 = Math.max(信息.屏高 * 0.25, 信息.屏高 - 卡高 - 20);
  }
  try {
    for (let y = 0, 第几屏 = 0; y < 高; y += 步长, 第几屏++) {
      if (第几屏 === 1) await 页内(wc, 页内_藏浮层, true);
      const 实际 = await 页内(wc, 页内_滚到, y);
      const 图 = await wc.capturePage();
      段们.push({ 图: "data:image/jpeg;base64," + 图.toJPEG(90).toString("base64"), y: 实际, 高: 信息.屏高 });
      if (收卡片) {  // 截完马上量：位置和这一屏的画面是同一时刻的
        for (const k of await 页内(wc, 页内_找卡片)) {
          const 全在 = k.y >= -1 && k.y + k.h <= 信息.屏高 + 1;
          const 已有 = 卡片们.get(k.号);
          if (实际 + k.y + k.h > 整页最高 || (已有 && (已有.全在 || !全在))) continue;  // 已经有完整的了
          // 段 = 在第几屏截到的；x、y 是在那一屏里的位置（裁小图用），页y 是在整页里的位置（预览用）
          if (全在 || k.h > 信息.屏高 * 0.9) 卡片们.set(k.号, { ...k, 段: 段们.length - 1, 页y: 实际 + k.y, 全在 });
        }
      }
      if (实际 + 信息.屏高 >= 信息.页高) break;  // 到底了
    }
  } finally {
    await 页内(wc, 页内_藏浮层, false);
    if (收卡片) await 页内(wc, 页内_清卡号).catch(() => {});
    await 页内(wc, 页内_滚到, 信息.原位);
  }
  const 结果 = { 段们, 页宽: 信息.页宽, 页高: Math.min(高, 段们.at(-1).y + 信息.屏高) };
  if (收卡片) 结果.卡片们 = 整理卡片([...卡片们.values()]).map(({ 号, 全在, ...k }) => k);
  return 结果;
}

async function 截图(方式) {
  const 标 = 标签们.get(当前标签);
  if (!标) throw new Error("没有打开的网页");
  const wc = 标.view.webContents;
  const 结果 = 方式 === "整页" ? await 宽屏做(标, 整页图) : { 图: (await wc.capturePage()).toDataURL() };
  return { ...结果, 网址: wc.getURL(), 标题: wc.getTitle() };
}

/* ---------- 切商品：先滚一遍让图加载完 → 一屏一屏截，每截一屏当场量这一屏里的商品卡片 ---------- */
async function 找商品() {
  const 标 = 标签们.get(当前标签);
  if (!标) throw new Error("没有打开的网页");
  return 宽屏做(标, async (wc) => {
    await 页内(wc, 页内_预滚, 整页最高);
    return { ...(await 整页图(wc, true)), 网址: wc.getURL(), 标题: wc.getTitle() };
  });
}

function 来自界面(事件) {
  return 窗口 && 事件.sender === 窗口.webContents && 事件.senderFrame === 窗口.webContents.mainFrame;
}

ipcMain.handle("浏览器:位置", (事件, 区) => { if (来自界面(事件)) 摆放(区); });
ipcMain.handle("浏览器:标签们", (事件) => (来自界面(事件) ? 标签信息() : null));
ipcMain.handle("浏览器:新标签", (事件, 网址) => { if (来自界面(事件)) return 新标签(网址); });
ipcMain.handle("浏览器:关标签", (事件, id) => { if (来自界面(事件)) 关标签(Number(id)); });
ipcMain.handle("浏览器:切标签", (事件, id) => { if (来自界面(事件)) 切标签(Number(id)); });
ipcMain.handle("浏览器:设管家", (事件, id) => {
  if (!来自界面(事件) || !标签们.has(Number(id))) return;
  管家标签 = Number(id);
  报标签();
});
ipcMain.handle("浏览器:截图", async (事件, 方式) => { if (来自界面(事件)) return 截图(方式); });
ipcMain.handle("浏览器:找商品", async (事件) => { if (来自界面(事件)) return 找商品(); });
ipcMain.handle("浏览器:动作", (事件, 动作) => {
  const 标 = 标签们.get(当前标签);
  if (!来自界面(事件) || !标) return;
  const wc = 标.view.webContents, 历史 = wc.navigationHistory;
  switch (动作 && 动作.类型) {
    case "后退": if (历史.canGoBack()) 历史.goBack(); break;
    case "前进": if (历史.canGoForward()) 历史.goForward(); break;
    case "刷新": wc.reload(); break;
    case "停止": wc.stop(); break;
    case "聚焦": wc.focus(); break;
    case "打开": {
      const 网址 = 规范网址(动作.网址);
      if (网址) wc.loadURL(网址).catch(() => {});
      wc.focus();
      break;
    }
  }
});

function 建窗口() {
  窗口 = new BrowserWindow({
    width: 1280, height: 820, minWidth: 900, minHeight: 520, title: "小管家",
    backgroundColor: "#F7F6F3", icon: 图标 && 图标.endsWith(".ico") ? 图标 : undefined, show: false,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, sandbox: true },
  });
  窗口.once("ready-to-show", () => 窗口.show());
  // 界面里的外部链接用系统默认浏览器打开
  窗口.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  窗口.webContents.on("will-navigate", (e, url) => {
    if (!url.startsWith(界面网址)) { e.preventDefault(); if (/^https?:/i.test(url)) shell.openExternal(url); }
  });
  // 界面刷新时先把浏览器藏起来，等界面重新告诉位置
  窗口.webContents.on("did-start-navigation", (_e, _url, 页内, 主框架) => { if (主框架 && !页内) 摆放(null); });
  // 点 ✕ 不退出，缩到托盘（Python 那边弹一次提示）
  窗口.on("close", (e) => {
    if (真退出) return;
    e.preventDefault();
    窗口.hide();
    发事件({ 事件: "已隐藏" });
  });
  窗口.on("resize", () => { if (!浏览位置) 摆好(); });
  窗口.loadURL(界面网址);
  新标签();
}

function 显示() {
  if (!窗口) return;
  if (窗口.isMinimized()) 窗口.restore();
  窗口.show();
  窗口.focus();
}

function 退出() {
  真退出 = true;
  app.quit();
}

/* Python 发来的命令。Windows 上 Electron 主进程读不到标准输入，
   所以开一个只听本机的小口子，带随机口令，端口和口令通过标准输出告诉 Python。
   show / quit：显示窗口、退出；butler-tab：管家该用哪个标签（返回 targetId） */
function 开命令口(回调) {
  const 口令 = crypto.randomBytes(16).toString("hex");
  const 服务 = http.createServer((请求, 回应) => {
    const 网址 = new URL(请求.url, "http://127.0.0.1");
    if (请求.method !== "POST" || 网址.searchParams.get("token") !== 口令) { 回应.writeHead(403).end(); return; }
    const 命令 = 网址.pathname.slice(1);
    if (命令 === "butler-tab") {
      管家的标签()
        .then((结果) => 回应.writeHead(200, { "Content-Type": "application/json" }).end(JSON.stringify(结果)))
        .catch((错) => 回应.writeHead(500).end(String(错)));
      return;
    }
    回应.writeHead(200).end("ok");
    if (命令 === "show") 显示();
    else if (命令 === "quit") 退出();
  });
  服务.listen(0, "127.0.0.1", () => 回调(服务.address().port, 口令));
}

// Python 那边没了（崩溃、被结束进程），外壳也跟着退
const 父进程 = Number(参数("parent")) || 0;
if (父进程) setInterval(() => { try { process.kill(父进程, 0); } catch { 退出(); } }, 2000);

app.on("second-instance", 显示);
if (!app.requestSingleInstanceLock()) app.quit();
else app.whenReady().then(() => {
  建窗口();
  开命令口((端口, 口令) => 发事件({ 事件: "就绪", cdp: CDP端口, 命令端口: 端口, 口令 }));
});
app.on("window-all-closed", () => app.quit());
