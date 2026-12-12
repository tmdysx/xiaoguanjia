"use strict";

const $ = (id) => document.getElementById(id);
const 消息区 = $("消息区"), 文字框 = $("文字"), 发送按钮 = $("发送"), 待发区 = $("待发图片"), 目录区 = $("目录");

let ws = null;
let 当前对话id = null;        // null 表示"新对话"，发第一句话时服务器才真正建档
let 对话们 = [];              // 左栏目录数据
let 正在回答 = false, 回答所属对话 = null;
let 当前气泡 = null, 当前原文 = "", 待发图片 = [];
let 等待重载 = false;         // 回答中途切走又切回：等写完后整段重新载入
let 人格们 = [];              // 所有人格
let 当前人格id = null;        // 对话框上方选中的人格
let 回答人格id = null;        // 正在回答的是哪个人格

/* ---------- 人格（对话里的选择） ---------- */
const 人格 = (id) => 人格们.find((p) => p.id === id);
async function 加载人格() {
  try { 人格们 = (await 请求("GET", "/api/personas")).人格; } catch { return; }
  const 下拉 = $("人格下拉");
  下拉.innerHTML = 人格们.map((p) => `<option value="${p.id}">${转义(p.名字)}</option>`).join("");
  if (!人格(当前人格id)) 当前人格id = 人格们[0]?.id ?? null;
  画人格选择();
}
function 画人格选择() {
  const p = 人格(当前人格id);
  $("人格下拉").value = String(当前人格id ?? "");
  $("人格色点").style.background = p?.颜色 || "";
  $("人格下拉").parentElement.title = p ? `${p.名字}：${p.简介}` : "";
  文字框.placeholder = `跟${p?.名字 || "管家"}说点什么…（Enter 发送，Shift+Enter 换行）`;
}
function 选人格(id, 同步思考 = true) {
  当前人格id = id;
  const p = 人格(id);
  if (p && 同步思考) { 深度思考 = p.深度思考; 画思考开关?.(); }
  画人格选择();
  window.上下文页?.刷新?.();
}
$("人格下拉").onchange = async (e) => {
  选人格(Number(e.target.value));
  存.放("默认人格", String(当前人格id));
  if (当前对话id) { try { await 请求("PATCH", `/api/conversations/${当前对话id}`, { 人格id: 当前人格id }); } catch {} }
  文字框.focus();
};

/* ---------- 小工具 ---------- */
const 存 = {  // 只用于记住界面偏好，读写失败也不影响使用
  取(k) { try { return localStorage.getItem("xgj." + k); } catch { return null; } },
  放(k, v) { try { v == null ? localStorage.removeItem("xgj." + k) : localStorage.setItem("xgj." + k, v); } catch {} },
};
function 转义(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
async function 请求(方法, 路径, 数据) {
  const r = await fetch(路径, { method: 方法, headers: 数据 ? { "Content-Type": "application/json" } : {}, body: 数据 ? JSON.stringify(数据) : undefined });
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}

/* ---------- 简易 Markdown（先转义再排版，防止注入） ---------- */
function 行内(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
}
function 渲染(md) {
  md = md.replace(/<\|?(?:channel|turn|message|start|end|eos|tool_call|tool_response)[a-z_]*\|?>/g, "");
  const 代码块 = [];
  const s = 转义(md).replace(/```[^\n]*\n?([\s\S]*?)(```|$)/g, (_, code) => {
    代码块.push(`<pre><code>${code.replace(/\n$/, "")}</code></pre>`);
    return `\u0000${代码块.length - 1}\u0000`;
  });
  const 输出 = [];
  let 列表 = null;
  const 收列表 = () => { if (列表) { 输出.push(`<${列表.类型}>${列表.项.join("")}</${列表.类型}>`); 列表 = null; } };
  for (const 行 of s.split("\n")) {
    let m;
    if ((m = 行.match(/^\s*[-*•]\s+(.*)/)) || (m = 行.match(/^\s*\d+[.)]\s+(.*)/))) {
      const 类型 = /^\s*\d/.test(行) ? "ol" : "ul";
      if (!列表 || 列表.类型 !== 类型) { 收列表(); 列表 = { 类型, 项: [] }; }
      列表.项.push(`<li>${行内(m[1])}</li>`);
      continue;
    }
    收列表();
    if ((m = 行.match(/^(#{1,4})\s+(.*)/))) 输出.push(`<h${m[1].length}>${行内(m[2])}</h${m[1].length}>`);
    else if (/^\u0000\d+\u0000$/.test(行.trim())) 输出.push(行.trim());
    else if (行.trim()) 输出.push(`<p>${行内(行)}</p>`);
  }
  收列表();
  return 输出.join("").replace(/\u0000(\d+)\u0000/g, (_, i) => 代码块[i]);
}

/* ---------- 对话目录 ---------- */
function 分组名(时间) {
  const 今天零点 = new Date(); 今天零点.setHours(0, 0, 0, 0);
  const t = 时间 * 1000, 天 = 86400000;
  if (t >= 今天零点.getTime()) return "今天";
  if (t >= 今天零点.getTime() - 天) return "昨天";
  if (t >= 今天零点.getTime() - 6 * 天) return "近 7 天";
  return "更早";
}
function 高亮(文字, 关键词) {
  const 安全 = 转义(文字);
  if (!关键词) return 安全;
  const 词 = 转义(关键词).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return 安全.replace(new RegExp(词, "gi"), (m) => `<mark>${m}</mark>`);
}

async function 刷新目录() {
  const 关键词 = $("搜索").value.trim();
  try {
    const r = await 请求("GET", "/api/conversations?q=" + encodeURIComponent(关键词));
    对话们 = r.对话;
    画目录(关键词);
    return r;
  } catch { return null; }
}

function 画目录(关键词 = "") {
  目录区.innerHTML = "";
  if (!对话们.length) {
    目录区.innerHTML = `<div class="目录空">${关键词 ? "没有找到相关对话" : "还没有对话，说句话开始吧"}</div>`;
    return;
  }
  let 上一组 = null;
  for (const 对话 of 对话们) {
    const 组 = 对话.置顶 ? "置顶" : 分组名(对话.更新时间);
    if (组 !== 上一组) {
      const 标签 = document.createElement("div");
      标签.className = "分组"; 标签.textContent = 组;
      目录区.appendChild(标签); 上一组 = 组;
    }
    目录区.appendChild(画条目(对话, 关键词));
  }
}

function 画条目(对话, 关键词) {
  const 行 = document.createElement("div");
  行.className = "条目" + (对话.id === 当前对话id ? " 当前" : "");
  行.dataset.id = 对话.id;
  const 标题 = 对话.标题 || "新对话";
  行.innerHTML = `
    <span class="名" title="${转义(标题)}">${高亮(标题, 关键词)}${对话.片段 ? `<span class="片段">${高亮(对话.片段, 关键词)}</span>` : ""}</span>
    <span class="操作">
      <button type="button" class="置顶" title="${对话.置顶 ? "取消置顶" : "置顶"}">${对话.置顶 ? "取消" : "顶"}</button>
      <button type="button" class="改名" title="重命名">改</button>
      <button type="button" class="删除" title="删除">删</button>
    </span>`;
  行.addEventListener("click", (e) => { if (!e.target.closest("button, input")) 打开对话(对话.id); });
  行.querySelector(".名").addEventListener("dblclick", () => 开始改名(行, 对话));
  行.querySelector(".改名").onclick = () => 开始改名(行, 对话);
  行.querySelector(".置顶").onclick = async () => { await 请求("PATCH", `/api/conversations/${对话.id}`, { 置顶: !对话.置顶 }); 刷新目录(); };
  行.querySelector(".删除").onclick = () => 删除对话(对话);
  return 行;
}

function 开始改名(行, 对话) {
  const 名 = 行.querySelector(".名");
  const 输入 = document.createElement("input");
  输入.value = 对话.标题 || "";
  输入.maxLength = 60;
  名.replaceWith(输入);
  行.querySelector(".操作").style.display = "none";
  输入.focus(); 输入.select();
  let 已完成 = false;
  const 完成 = async (保存) => {
    if (已完成) return; 已完成 = true;
    const 新名 = 输入.value.trim();
    if (保存 && 新名 && 新名 !== 对话.标题) {
      await 请求("PATCH", `/api/conversations/${对话.id}`, { 标题: 新名 });
      if (对话.id === 当前对话id) $("对话标题").textContent = 新名;
    }
    刷新目录();
  };
  输入.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); 完成(true); }
    if (e.key === "Escape") 完成(false);
  });
  输入.addEventListener("blur", () => 完成(true));
}

async function 删除对话(对话) {
  if (正在回答 && 回答所属对话 === 对话.id) { alert("管家正在回答这个对话，先点停止再删除"); return; }
  if (!confirm(`删除对话「${对话.标题 || "新对话"}」？`)) return;
  await 请求("DELETE", `/api/conversations/${对话.id}`);
  if (对话.id === 当前对话id) 新对话();
  刷新目录();
}

/* ---------- 打开 / 新建对话 ---------- */
function 显示空状态() {
  消息区.innerHTML = `
    <div class="空状态">
      <img class="大头像" src="/ui/icon-256.png" alt="">
      <div>主人好，我是小管家。</div>
      <div class="弱">可以直接聊天，也可以把图片拖进来让我看。</div>
    </div>`;
}

function 新对话() {
  当前对话id = null;
  const 默认 = Number(存.取("默认人格"));
  if (人格(默认)) 选人格(默认);
  存.放("当前对话", null);
  $("对话标题").textContent = "新对话";
  显示空状态();
  画目录($("搜索").value.trim());
  刷新工作区();
  window.上下文页?.刷新?.();
  文字框.focus();
}

async function 打开对话(对话id) {
  try {
    const r = await 请求("GET", `/api/conversations/${对话id}`);
    当前对话id = 对话id;
    当前气泡 = null; 当前原文 = ""; 等待重载 = false;
    if (r.对话.人格id && 人格(r.对话.人格id)) 选人格(r.对话.人格id, false);
    存.放("当前对话", String(对话id));
    $("对话标题").textContent = r.对话.标题 || "新对话";
    消息区.innerHTML = "";
    if (!r.消息.length) 显示空状态();
    for (const m of r.消息) {
      // 被停止的回答，正文末尾已经写了"（已停止）"，就不再重复显示统计
      const 统计 = m.角色 === "assistant" && !m.统计.已停止 ? m.统计 : null;
      加消息(m.角色, m.内容, { 图片: m.图片, 统计, 工具: m.工具 || [], 思考: m.思考 || "", 人格id: m.人格id });
    }
    // 如果切回的正是正在回答的对话，补一个"正在写"的提示
    if (正在回答 && 回答所属对话 === 对话id) {
      加消息("assistant", "").innerHTML = '<p class="弱">（管家还在写，写完会自动显示）</p>';
      等待重载 = true;
    }
    画目录($("搜索").value.trim());
    刷新工作区();
    window.上下文页?.刷新?.();
    文字框.focus();
  } catch {
    新对话();
  }
}

/* ---------- 消息显示 ---------- */
function 滚到底() { 消息区.scrollTop = 消息区.scrollHeight; }
function 清空状态() { const e = 消息区.querySelector(".空状态"); if (e) e.remove(); }

/* ---------- 积木卡片 ---------- */
function 参数摘要(参数) {
  return Object.values(参数 || {}).filter((v) => v !== "" && v != null).map((v) => typeof v === "object" ? JSON.stringify(v) : String(v)).join(" · ");
}
function 结果摘要(结果) {
  try {
    const j = JSON.parse(结果);
    if (j && typeof j === "object" && !Array.isArray(j)) {
      return Object.entries(j).map(([k, v]) => `${k}：${typeof v === "object" ? JSON.stringify(v) : v}`).join("，");
    }
  } catch {}
  return String(结果 ?? "");
}
function 画工具卡(名字, 参数, 状态 = "进行中", 结果 = "") {
  const 卡 = document.createElement("div");
  卡.className = "工具卡 " + 状态;
  卡.innerHTML = `<div class="头"><span class="状态"></span><span class="名">${转义(名字)}</span><span class="参"></span></div><div class="果"></div>`;
  卡.querySelector(".参").textContent = 参数摘要(参数);
  更新工具卡(卡, 状态, 结果);
  return 卡;
}
function 更新工具卡(卡, 状态, 结果 = "") {
  卡.className = "工具卡 " + 状态;
  卡.querySelector(".状态").textContent = { 进行中: "…", 成功: "✓", 失败: "✗", 待确认: "?" }[状态] || "";
  const 果 = 卡.querySelector(".果");
  const 文字 = 结果摘要(结果);
  果.textContent = 文字.length > 160 ? 文字.slice(0, 160) + "…" : 文字;
  果.title = 文字;
  果.style.display = 文字 ? "" : "none";
  // 产出了文件的积木，卡片上加一个"打开"按钮
  卡.querySelector(".开")?.remove();
  let 文件 = null;
  try { const j = JSON.parse(结果); 文件 = j.文件 || j.全文文件 || j.文字文件 || j.文件夹 || null; } catch {}
  if (状态 === "成功" && 文件) {
    const 钮 = document.createElement("button");
    钮.type = "button"; 钮.className = "开"; 钮.textContent = "打开"; 钮.title = 文件;
    钮.onclick = () => 打开文件(文件);
    卡.querySelector(".头").appendChild(钮);
  }
}
async function 打开文件(路径) {
  try { await 请求("POST", "/api/open", { 路径 }); }
  catch { alert("打不开：文件可能已经被移走或删除了"); }
}
let 工具卡们 = [];   // 当前这条回答里的卡片，按序号排

function 当前工具区() {
  if (!当前气泡) 当前气泡 = 加消息("assistant", "");
  return 当前气泡.parentElement.querySelector(".工具区");
}

/* ---------- 附上作品（从"作品"模块交过来的） ---------- */
let 附带作品 = [];
let 最后发送 = "";
/* 额外：{ 缩略: 图片网址, 识别中: true, 说明: "318 字" }（工作里截图用）。返回这一项，之后可以改它再 画附带作品() */
function 附上作品(路径, 名字, 额外 = {}) {
  let 项 = 路径 && 附带作品.find((w) => w.路径 === 路径);
  if (!项) { 项 = { 路径, 名字, ...额外 }; 附带作品.push(项); }
  画附带作品();
  return 项;
}
function 画附带作品() {
  const 区 = $("附带作品");
  区.innerHTML = "";
  附带作品.forEach((w, i) => {
    const 签 = document.createElement("span");
    签.className = "签" + (w.识别中 ? " 识别中" : ""); 签.title = w.路径 || "";
    签.innerHTML = (w.缩略 ? '<img class="缩" alt="">' : "<span>📎</span>")
      + '<span class="名"></span><span class="弱 说明"></span><button type="button" title="不附了">×</button>';
    if (w.缩略) 签.querySelector("img").src = w.缩略;
    签.querySelector(".名").textContent = w.名字;
    签.querySelector(".说明").textContent = w.识别中 ? "识别文字…" : (w.说明 || "");
    签.querySelector("button").onclick = () => { 附带作品.splice(附带作品.indexOf(w), 1); 画附带作品(); };
    区.appendChild(签);
  });
}

/* ---------- 深度思考 ---------- */
let 深度思考 = 存.取("思考") === "1";
let 思考开始 = 0;
function 画思考开关() { $("思考开关").classList.toggle("开", 深度思考); }
$("思考开关").onclick = () => { 深度思考 = !深度思考; 存.放("思考", 深度思考 ? "1" : "0"); 画思考开关(); 文字框.focus(); };
画思考开关();

function 画思考区(文字, 用时, 进行中 = false) {
  const 区 = document.createElement("details");
  区.className = "思考区" + (进行中 ? " 进行中" : "");
  区.open = 进行中;
  区.innerHTML = '<summary></summary><div class="思考文字"></div>';
  区.querySelector(".思考文字").textContent = 文字 || "";
  区.querySelector("summary").textContent = 进行中 ? "正在思考…" : `已思考${用时 ? ` ${用时} 秒` : ""}（${(文字 || "").length} 字，点开查看）`;
  return 区;
}
function 当前思考区() {
  if (!当前气泡) 当前气泡 = 加消息("assistant", "");
  const 正文 = 当前气泡.parentElement;
  let 区 = 正文.querySelector(".思考区");
  if (!区) { 区 = 画思考区("", 0, true); 正文.prepend(区); 思考开始 = Date.now(); }
  else if (!区.classList.contains("进行中")) {  // 用完积木后又想了一轮：接着写在同一个区里
    区.classList.add("进行中"); 区.open = true; 区.querySelector("summary").textContent = "正在思考…";
  }
  return 区;
}
function 收起思考区(用时) {
  // 回答完成时用后端算的准确时间（不含执行积木的时间）覆盖一次
  const 区 = 当前气泡?.parentElement.querySelector(用时 != null ? ".思考区" : ".思考区.进行中");
  if (!区) return;
  const 文字 = 区.querySelector(".思考文字").textContent;
  区.classList.remove("进行中");
  区.open = false;
  区.querySelector("summary").textContent = `已思考 ${用时 ?? Math.round((Date.now() - 思考开始) / 100) / 10} 秒（${文字.length} 字，点开查看）`;
}

function 加消息(角色, 内容, { 图片 = [], 统计 = null, 工具 = [], 思考 = "", 人格id = null } = {}) {
  清空状态();
  const 是用户 = 角色 === "user";
  const 行 = document.createElement("div");
  行.className = `消息 ${是用户 ? "用户" : "管家"}`;
  const 气泡 = document.createElement("div");
  气泡.className = "气泡";
  if (是用户) {
    if (图片.length) {
      const 图区 = document.createElement("div");
      图区.className = "消息图片";
      for (const src of 图片) {
        const img = document.createElement("img");
        img.src = src.startsWith("data:") ? src : `/img/${src}`;
        img.onclick = () => window.open(img.src, "_blank");
        图区.appendChild(img);
      }
      行.appendChild(图区);
    }
    // 附上的作品内容很长，只显示一行"📎 文件名"
    // 没打字只发附件时，内容直接以【附上的作品】开头（前面没有空行）
    const [正文字, ...附件们] = 内容.split(/(?:^|\n\n)【附上的作品】/);
    气泡.textContent = 正文字 || (附件们.length ? "请看附上的内容" : "");
    for (const 附 of 附件们) {
      const 签 = document.createElement("div");
      签.className = "弱"; 签.style.marginTop = "4px";
      签.textContent = "📎 " + 附.split("\n")[0].replace(/^(文件|图片)：/, "").replace(/（.*$/, "").split(/[\\/]/).pop();
      气泡.appendChild(签);
    }
    行.appendChild(气泡);
  } else {
    行.innerHTML = '<img class="消息头像" src="/ui/icon-256.png" alt="">';
    const 正文 = document.createElement("div");
    正文.className = "正文";
    const 说话人 = 人格(人格id ?? 回答人格id ?? 当前人格id);
    if (说话人) {
      const 签 = document.createElement("div");
      签.className = "人格名签";
      签.innerHTML = `<span class="色点" style="background:${转义(说话人.颜色)}"></span>`;
      签.append(说话人.名字);
      正文.appendChild(签);
      行.querySelector(".消息头像").style.boxShadow = `0 0 0 2px ${说话人.颜色}`;
    }
    const 工具区 = document.createElement("div");
    工具区.className = "工具区";
    for (const t of 工具) 工具区.appendChild(画工具卡(t.名字, t.参数, t.成功 ? "成功" : "失败", t.结果));
    if (思考) 正文.appendChild(画思考区(思考, 统计?.思考用时));
    正文.appendChild(工具区);
    气泡.innerHTML = 渲染(内容);
    正文.appendChild(气泡);
    if (统计) 正文.appendChild(统计元素(统计));
    行.appendChild(正文);
  }
  消息区.appendChild(行);
  滚到底();
  return 气泡;
}

function 统计元素(统计) {
  const d = document.createElement("div");
  d.className = "统计";
  d.textContent = 统计.已停止 ? "已停止"
    : [统计.输入token && `输入 ${统计.输入token.toLocaleString()}`, 统计.token && `输出 ${统计.token.toLocaleString()}`,
      统计.步数 > 1 && `${统计.步数} 步`,
      统计.速度 && `${统计.速度} token/秒`, 统计.用时 && `${统计.用时} 秒`, 统计.思考用时 && `其中思考 ${统计.思考用时} 秒`].filter(Boolean).join(" · ");
  if (统计.输入token) d.title = "输入：这次读进去的 token（用了积木会读好几遍，都算上）\n输出：这次生成的 token";
  return d;
}

/* ---------- 连接 ---------- */
function 连接() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = (e) => 处理(JSON.parse(e.data));
  ws.onclose = () => { 结束回答(); setTimeout(连接, 2000); };
}

function 处理(事件) {
  const 是当前 = 事件.对话id === undefined || 事件.对话id === 当前对话id;
  switch (事件.类型) {
    case "已收到":
      回答所属对话 = 事件.对话id;
      if (当前对话id === null) {  // 新对话第一次发言：服务器刚建好档
        当前对话id = 事件.对话id;
        存.放("当前对话", String(当前对话id));
      }
      window.工作页?.收到消息?.(事件.对话id, 最后发送);
      刷新目录();
      break;
    case "人格":
      回答人格id = 事件.人格id;
      break;
    case "上下文":
      if (是当前) window.上下文页?.开始回答?.(事件.明细);
      break;
    case "已压缩":
      window.上下文页?.已压缩?.(事件);
      break;
    case "思考": {
      if (!是当前 || 等待重载) break;
      const 字区 = 当前思考区().querySelector(".思考文字");
      字区.textContent += 事件.文字;
      字区.scrollTop = 字区.scrollHeight;
      滚到底();
      break;
    }
    case "片段":
      if (!是当前 || 等待重载) break;
      if (!当前气泡) 当前气泡 = 加消息("assistant", "");
      收起思考区();
      当前原文 += 事件.文字;
      当前气泡.innerHTML = 渲染(当前原文);
      当前气泡.classList.add("光标");
      滚到底();
      break;
    case "完成":
      if (是当前) {
        if (等待重载 || !当前气泡 || !当前原文) { 结束回答(); 打开对话(当前对话id); 刷新目录(); break; }
        else { 收起思考区(事件.统计.思考用时); 当前气泡.classList.remove("光标"); 当前气泡.parentElement.appendChild(统计元素(事件.统计)); }
      }
      结束回答();
      刷新目录();
      刷新状态();
      if (是当前) window.上下文页?.完成?.(事件.上下文);
      break;
    case "已停止":
      if (是当前) {
        if (!当前气泡) 当前气泡 = 加消息("assistant", "");
        当前气泡.classList.remove("光标");
        当前气泡.parentElement.appendChild(统计元素({ 已停止: true }));
      }
      结束回答();
      break;
    case "错误":
      if (是当前) {
        if (当前气泡) 当前气泡.classList.remove("光标");
        加消息("assistant", "").innerHTML = `<p class="错误">出错了：${转义(事件.文字)}</p>`;
      }
      结束回答();
      break;
    case "标题":
      if (事件.对话id === 当前对话id) $("对话标题").textContent = 事件.标题;
      刷新目录();
      break;
    case "工具开始":
      if (!是当前 || 等待重载) break;
      收起思考区();
      工具卡们[事件.序号] = 画工具卡(事件.名字, 事件.参数);
      当前工具区().appendChild(工具卡们[事件.序号]);
      滚到底();
      break;
    case "工具结束": {
      const 卡 = 工具卡们[事件.序号];
      if (卡) { 卡.querySelector(".确认区")?.remove(); 更新工具卡(卡, 事件.成功 ? "成功" : "失败", 事件.结果); }
      break;
    }
    case "确认请求":
      if (事件.来源) 显示外部确认(事件); else 显示确认(事件);
      break;
    case "确认结束":
      document.querySelector(`.提醒弹窗[data-请求="${事件.请求id}"]`)?.remove();
      break;
    case "刷新面板":
      刷新面板();
      break;
    case "提醒":
      显示提醒弹窗(事件);
      break;
  }
}

function 显示确认(事件) {
  // 找到刚开始的那张卡；如果主人切到了别的对话，就单独弹一张
  let 卡 = [...工具卡们].reverse().find((c) => c && c.classList.contains("进行中"));
  if (!卡 || !document.body.contains(卡)) {
    卡 = 画工具卡(事件.名字, 事件.参数);
    消息区.appendChild(卡);
  }
  更新工具卡(卡, "待确认", "");
  const 区 = document.createElement("div");
  区.className = "确认区";
  区.innerHTML = `<span class="弱">管家想执行这个操作，要允许吗？</span><button type="button" class="是">确认</button><button type="button">取消</button>`;
  const 答 = (同意) => {
    ws.send(JSON.stringify({ 类型: "确认答复", 请求id: 事件.请求id, 同意 }));
    区.innerHTML = `<span class="弱">${同意 ? "已确认，执行中…" : "已取消"}</span>`;
    更新工具卡(卡, "进行中", "");
  };
  区.querySelector(".是").onclick = () => 答(true);
  区.querySelectorAll("button")[1].onclick = () => 答(false);
  卡.appendChild(区);
  滚到底();
}

function 显示外部确认(事件) {
  // 外部 agent 通过 MCP 想执行"确认"级积木
  const 窗 = document.createElement("div");
  窗.className = "提醒弹窗 外部确认";
  窗.dataset.请求 = 事件.请求id;
  窗.innerHTML = `<div class="题"></div><div class="内容"></div><div class="弱 参"></div>
    <div class="确认区" style="margin-left:0"><button type="button" class="是">确认</button><button type="button">取消</button></div>`;
  窗.querySelector(".题").textContent = `${事件.来源} 想让管家执行`;
  窗.querySelector(".内容").textContent = 事件.名字;
  窗.querySelector(".参").textContent = 参数摘要(事件.参数);
  const 答 = (同意) => { ws.send(JSON.stringify({ 类型: "确认答复", 请求id: 事件.请求id, 同意 })); 窗.remove(); };
  窗.querySelector(".是").onclick = () => 答(true);
  窗.querySelectorAll(".确认区 button")[1].onclick = () => 答(false);
  $("提醒弹窗区").appendChild(窗);
  叮();
}

function 结束回答() { 当前气泡 = null; 当前原文 = ""; 回答所属对话 = null; 回答人格id = null; 等待重载 = false; 工具卡们 = []; 设回答中(false); }
function 设回答中(是) {
  正在回答 = 是;
  发送按钮.textContent = 是 ? "停止" : "发送";
  发送按钮.classList.toggle("停止", 是);
}

/* ---------- 发送 ---------- */
function 发送() {
  if (正在回答) { ws.send(JSON.stringify({ 类型: "停止" })); return; }
  const 文字 = 文字框.value.trim();
  if (!文字 && !待发图片.length && !附带作品.length) return;
  if (!ws || ws.readyState !== WebSocket.OPEN) { alert("还没连上管家，请稍等几秒"); return; }
  if (附带作品.some((w) => w.识别中)) { alert("截图还在识别文字，稍等一下再发"); return; }
  最后发送 = 文字;
  const 附 = 附带作品.map((w) => `\n\n【附上的作品】${w.名字}`).join("");
  加消息("user", (文字 || (待发图片.length ? "请看这张图" : "")) + 附, { 图片: 待发图片 });
  ws.send(JSON.stringify({ 类型: "发送", 对话id: 当前对话id, 文字, 图片: 待发图片, 思考: 深度思考, 人格id: 当前人格id,
    作品: 附带作品.map((w) => w.路径) }));
  文字框.value = ""; 调整高度();
  待发图片 = []; 画待发();
  附带作品 = []; 画附带作品();
  设回答中(true);
}

$("输入框").addEventListener("submit", (e) => { e.preventDefault(); 发送(); });
文字框.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); 发送(); }
});
function 调整高度() { 文字框.style.height = "auto"; 文字框.style.height = Math.min(文字框.scrollHeight, 200) + "px"; }
文字框.addEventListener("input", 调整高度);

/* ---------- 语音输入 ---------- */
let 录音中 = false, 转写中 = false, 录音轮询 = null;
function 语音提示(html, 是错误 = false) {
  const 区 = $("语音状态");
  区.hidden = !html;
  区.classList.toggle("错", 是错误);
  区.innerHTML = html || "";
}
async function 带详情请求(方法, 路径, 数据) {
  const r = await fetch(路径, { method: 方法, headers: 数据 ? { "Content-Type": "application/json" } : {}, body: 数据 ? JSON.stringify(数据) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || `出错了（${r.status}）`);
  return j;
}
function 插入文字(文字) {
  if (!文字) return;
  const 原 = 文字框.value;
  文字框.value = 原 + (原 && !/\s$/.test(原) ? " " : "") + 文字;
  调整高度();
  文字框.focus();
  文字框.setSelectionRange(文字框.value.length, 文字框.value.length);
}
async function 切录音() {
  if (转写中) return;
  const 钮 = $("话筒");
  if (!录音中) {
    try { await 带详情请求("POST", "/api/voice/start"); }
    catch (e) { 语音提示(转义(e.message), true); return; }
    录音中 = true;
    钮.classList.add("录音中"); 钮.textContent = "■"; 钮.title = "点一下结束录音（Ctrl+M）";
    语音提示('<span>🔴 正在听… <b class="秒">0:00</b></span><span class="音量条"><i></i></span><span>说完再点一下 ■ 结束</span>');
    录音轮询 = setInterval(async () => {
      try {
        const s = await 带详情请求("GET", "/api/voice/status");
        const 秒 = Math.floor(s.秒数);
        const 秒区 = $("语音状态").querySelector(".秒"), 条 = $("语音状态").querySelector(".音量条 i");
        if (秒区) 秒区.textContent = `${Math.floor(秒 / 60)}:${String(秒 % 60).padStart(2, "0")}`;
        if (条) 条.style.width = `${Math.round(s.音量 * 100)}%`;
        if (!s.录音中 && 录音中) 切录音();  // 到 5 分钟自动停了
      } catch {}
    }, 300);
    return;
  }
  录音中 = false; clearInterval(录音轮询);
  钮.classList.remove("录音中"); 钮.textContent = "🎤"; 钮.title = "语音输入：点一下开始说，再点一下结束（Ctrl+M）";
  转写中 = true;
  语音提示("正在把语音转成文字…（每 25 秒的话大约要 5～8 秒）");
  try {
    const r = await 带详情请求("POST", "/api/voice/stop");
    if (r.文字) { 插入文字(r.文字); 语音提示(""); }
    else 语音提示(转义(r.说明 || "没听清"), true);
  } catch (e) { 语音提示("转文字失败：" + 转义(e.message), true); }
  finally { 转写中 = false; }
}
$("话筒").onclick = 切录音;
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === "m" && (当前模块 === "对话" || 当前模块 === "工作")) { e.preventDefault(); 切录音(); }
});

const 音频后缀 = /\.(mp3|wav|flac|ogg|oga|m4a|aac|wma)$/i;
async function 转写音频文件(f) {
  if (f.size > 100 * 1024 * 1024) { 语音提示("音频太大了（超过 100MB）", true); return; }
  转写中 = true;
  语音提示(`正在转写音频《${转义(f.name)}》…长音频会分段转写，请稍等`);
  try {
    const 数据 = await new Promise((好, 坏) => { const r = new FileReader(); r.onload = () => 好(r.result); r.onerror = 坏; r.readAsDataURL(f); });
    const r = await 带详情请求("POST", "/api/voice/file", { 名字: f.name, 数据 });
    if (r.文字) {
      const 分 = Math.floor(r.秒数 / 60), 秒 = Math.round(r.秒数 % 60);
      插入文字(`\n【音频《${f.name}》转写（${分}分${秒}秒）】\n${r.文字}\n`);
      语音提示("");
    } else 语音提示(转义(r.说明 || "没听到有人说话"), true);
  } catch (e) { 语音提示("转写失败：" + 转义(e.message), true); }
  finally { 转写中 = false; }
}

/* ---------- 图片：按钮 / 拖放 / 粘贴 ---------- */
const 允许类型 = ["image/png", "image/jpeg", "image/webp", "image/gif"];
function 加图片(文件们) {
  for (const f of 文件们) {
    if (f.type.startsWith("audio/") || 音频后缀.test(f.name)) { 转写音频文件(f); continue; }
    if (!允许类型.includes(f.type)) continue;
    if (待发图片.length >= 4) { alert("一次最多 4 张图片"); break; }
    if (f.size > 20 * 1024 * 1024) { alert("图片太大了（超过 20MB）"); continue; }
    const r = new FileReader();
    r.onload = () => { 待发图片.push(r.result); 画待发(); };
    r.readAsDataURL(f);
  }
}
function 画待发() {
  待发区.innerHTML = "";
  待发图片.forEach((src, i) => {
    const d = document.createElement("div");
    d.className = "缩略图";
    d.innerHTML = `<img src="${src}" alt=""><button type="button" title="移除">×</button>`;
    d.querySelector("button").onclick = () => { 待发图片.splice(i, 1); 画待发(); };
    待发区.appendChild(d);
  });
}
$("选图").onclick = () => $("文件").click();
$("文件").onchange = (e) => { 加图片(e.target.files); e.target.value = ""; };
文字框.addEventListener("paste", (e) => {
  const 图 = [...e.clipboardData.files].filter((f) => 允许类型.includes(f.type));
  if (图.length) { e.preventDefault(); 加图片(图); }
});
const 中栏 = document.querySelector(".中栏");
let 拖入计数 = 0;
中栏.addEventListener("dragenter", (e) => { if (e.dataTransfer.types.includes("Files")) { 拖入计数++; 中栏.classList.add("拖放中"); } });
中栏.addEventListener("dragleave", () => { if (--拖入计数 <= 0) { 拖入计数 = 0; 中栏.classList.remove("拖放中"); } });
中栏.addEventListener("dragover", (e) => e.preventDefault());
中栏.addEventListener("drop", (e) => { e.preventDefault(); 拖入计数 = 0; 中栏.classList.remove("拖放中"); 加图片(e.dataTransfer.files); });

/* ---------- 按钮、快捷键、面板 ---------- */
$("新对话").onclick = 新对话;
let 搜索计时 = null;
$("搜索").addEventListener("input", () => { clearTimeout(搜索计时); 搜索计时 = setTimeout(刷新目录, 250); });
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.key.toLowerCase() === "n") { e.preventDefault(); 新对话(); }
  if (e.ctrlKey && e.key.toLowerCase() === "k") { e.preventDefault(); $("搜索").focus(); }
});
function 设面板(显示) {
  $("布局").classList.toggle("显示面板", 显示);
  存.放("面板", 显示 ? "1" : "0");
}
$("面板开关").onclick = () => 设面板(!$("布局").classList.contains("显示面板"));

/* ---------- 右栏面板：工作区 ---------- */
function 大小文字(字节) {
  if (字节 == null) return "";
  return 字节 < 1024 ? `${字节} B` : 字节 < 1048576 ? `${Math.round(字节 / 1024)} KB` : `${(字节 / 1048576).toFixed(1)} MB`;
}
async function 刷新工作区() {
  let 数据;
  try { 数据 = await 请求("GET", "/api/workspace" + (当前对话id ? `?cid=${当前对话id}` : "")); } catch { return; }
  const 区 = $("工作区内容");
  区.innerHTML = "";
  $("开工作区").onclick = () => 打开文件(数据.根目录);
  if (数据.当前任务) {
    const t = 数据.当前任务;
    const 名 = document.createElement("div");
    名.className = "任务名"; 名.textContent = "本对话的任务：" + t.名字;
    区.appendChild(名);
    const 文件们 = [{ 名字: "打开任务文件夹", 类型: "文件夹", 路径: t.文件夹 }, ...t.文件];
    for (const f of 文件们) {
      const 行 = document.createElement("div");
      行.className = "文件行"; 行.title = f.路径;
      行.innerHTML = `<span>${f.类型 === "文件夹" ? "▸" : "·"}</span><span class="名"></span><span class="小">${大小文字(f.大小)}</span>`;
      行.querySelector(".名").textContent = f.名字;
      行.onclick = () => 打开文件(f.路径.includes(":") ? f.路径 : 数据.根目录 + "\\" + f.路径);
      区.appendChild(行);
    }
  } else {
    区.innerHTML = '<div class="占位">这个对话还没有任务文件夹<br>让管家截图、写文件时会自动建</div>';
  }
  const 其他 = 数据.最近任务.filter((t) => t.存在 && (!数据.当前任务 || t.id !== 数据.当前任务.id)).slice(0, 5);
  if (其他.length) {
    const 标 = document.createElement("div");
    标.className = "弱"; 标.style.margin = "10px 0 4px"; 标.textContent = "最近的任务";
    区.appendChild(标);
    for (const t of 其他) {
      const 行 = document.createElement("div");
      行.className = "文件行"; 行.title = t.文件夹;
      行.innerHTML = '<span>▸</span><span class="名"></span>';
      行.querySelector(".名").textContent = t.文件夹.split("\\").pop();
      行.onclick = () => 打开文件(t.文件夹);
      区.appendChild(行);
    }
  }
}

/* ---------- 右栏面板：提醒、记事、积木 ---------- */
async function 刷新面板() {
  刷新工作区();
  window.工作页?.刷新详情?.();
  let 数据;
  try { 数据 = await 请求("GET", "/api/panel"); } catch { return; }
  const 提醒区 = $("提醒列表"), 记事区 = $("记事列表"), 积木区 = $("积木列表");
  $("提醒数").textContent = 数据.提醒.length ? `(${数据.提醒.length})` : "";
  $("记事数").textContent = 数据.记事.length ? `(${数据.记事.length})` : "";
  $("积木数").textContent = `(${数据.积木.积木.length})`;

  提醒区.innerHTML = 数据.提醒.length ? "" : '<div class="占位">没有待提醒的事<br>跟管家说"半小时后提醒我喝水"试试</div>';
  for (const r of 数据.提醒) {
    const 条 = document.createElement("div");
    条.className = "条";
    条.innerHTML = `<div class="文"><div>${转义(r.内容)}</div><div class="时">${转义(r.显示时间)}${r.重复 ? " · " + 转义(r.重复) : ""}</div></div><button type="button" title="取消这个提醒">✕</button>`;
    条.querySelector("button").onclick = async () => { if (confirm(`取消提醒「${r.内容}」？`)) { await 请求("DELETE", `/api/reminders/${r.id}`); 刷新面板(); } };
    提醒区.appendChild(条);
  }

  记事区.innerHTML = 数据.记事.length ? "" : '<div class="占位">还没有记事<br>跟管家说"记住……"试试</div>';
  for (const m of 数据.记事) {
    const 条 = document.createElement("div");
    条.className = "条";
    const 日期 = new Date(m.时间 * 1000).toLocaleDateString();
    条.innerHTML = `<div class="文"><div>${转义(m.内容)}</div><div class="时">#${m.id} · ${日期}${m.标签 ? " · " + 转义(m.标签) : ""}</div></div><button type="button" title="删除这条记事">✕</button>`;
    条.querySelector("button").onclick = async () => { if (confirm(`删除记事「${m.内容}」？`)) { await 请求("DELETE", `/api/notes/${m.id}`); 刷新面板(); } };
    记事区.appendChild(条);
  }

  积木区.innerHTML = "";
  for (const b of 数据.积木.积木) {
    const 行 = document.createElement("div");
    行.className = "积木行";
    行.title = b.说明 + "\n来自 " + b.来源;
    行.innerHTML = `<span>${转义(b.名字)}</span><span class="等级 ${b.等级}">${b.等级}</span>`;
    积木区.appendChild(行);
  }
  for (const 错 of 数据.积木.错误) {
    const d = document.createElement("div");
    d.className = "占位 错误"; d.style.textAlign = "left"; d.textContent = "加载失败：" + 错.split("\n")[0];
    d.title = 错;
    积木区.appendChild(d);
  }
}

document.querySelectorAll(".导航[data-去]").forEach((a) => {
  a.onclick = () => {
    设面板(true);
    const 目标 = $(a.dataset.去);
    目标.scrollIntoView({ behavior: "smooth", block: "start" });
    目标.classList.remove("高亮闪"); void 目标.offsetWidth; 目标.classList.add("高亮闪");
  };
});

/* ---------- 到点提醒 ---------- */
function 叮() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [880, 1175].forEach((频率, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = 频率; o.connect(g); g.connect(ctx.destination);
      const t = ctx.currentTime + i * 0.18;
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.5);
      o.start(t); o.stop(t + 0.55);
    });
  } catch {}
}
function 显示提醒弹窗(事件) {
  const 窗 = document.createElement("div");
  窗.className = "提醒弹窗";
  窗.innerHTML = `<div class="题">小管家提醒您${转义(事件.说明 || "")}</div><div class="内容"></div><button type="button">知道了</button>`;
  窗.querySelector(".内容").textContent = 事件.内容;
  窗.querySelector("button").onclick = () => 窗.remove();
  $("提醒弹窗区").appendChild(窗);
  叮();
}

/* ---------- 状态 ---------- */
async function 刷新状态() {
  try {
    const s = await 请求("GET", "/api/status");
    const 在线 = s.ollama.在线;
    const 已加载 = s.ollama.已加载.some((m) => m.名字 === s.模型);
    $("状态灯").className = "灯 " + (在线 ? "在线" : "离线");
    $("状态模型").textContent = s.模型.split("/").pop();
    $("状态文字").textContent = !在线 ? "Ollama 未启动"
      : (已加载 ? "已加载" : "待命") + (s.显存 ? ` · 显存 ${s.显存.已用}/${s.显存.总共}G` : "");
    $("状态灯").parentElement.title = `${s.模型}\n${$("状态文字").textContent}`;
  } catch {
    $("状态灯").className = "灯 离线";
    $("状态文字").textContent = "管家未响应";
  }
}

/* ---------- 模块切换（对话 / 工作 / 人格 / 大脑 / 记忆 / 作品 / 用量） ---------- */
const 模块们 = {};  // 其他模块的 js 在这里登记 { 进入() }
let 当前模块 = "对话";
function 切模块(名) {
  if (!document.querySelector(`.模块[data-模块="${名}"]`)) 名 = "对话";
  if (当前模块 !== 名) { try { 模块们[当前模块]?.离开?.(); } catch (e) { console.error(e); } }
  当前模块 = 名;
  document.querySelectorAll(".模块").forEach((m) => { m.hidden = m.dataset.模块 !== 名; });
  document.querySelectorAll(".模块钮").forEach((b) => b.classList.toggle("当前", b.dataset.模块 === 名));
  存.放("模块", 名);
  try { 模块们[名]?.进入?.(); } catch (e) { console.error(e); }
  if (名 === "对话") 文字框.focus();
}
document.querySelectorAll(".模块钮").forEach((b) => { b.onclick = () => 切模块(b.dataset.模块); });
document.addEventListener("keydown", (e) => {
  const 序 = ["对话", "工作", "人格", "大脑", "记忆", "作品", "用量"][Number(e.key) - 1];
  if (e.ctrlKey && 序) { e.preventDefault(); 切模块(序); }
});
window.addEventListener("load", () => 切模块(存.取("模块") || "对话"));

/* ---------- 启动 ---------- */
(async () => {
  设面板(存.取("面板") === "1");
  await 加载人格();
  const r = await 刷新目录();
  const 记住的 = Number(存.取("当前对话")) || null;
  const 目标 = 记住的 && 对话们.some((c) => c.id === 记住的) ? 记住的 : r?.最近;
  if (目标) await 打开对话(目标); else 新对话();
  连接();
  刷新状态();
  刷新面板();
  setInterval(刷新状态, 10000);
  setInterval(刷新面板, 60000);  // 提醒的"今天/明天"显示会随时间变
})();
