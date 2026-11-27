"use strict";
/* 作品模块：工作区里所有成品的汇总、预览、打开、交给人格继续处理 */
(() => {
  const 图标 = { Word: "W", Excel: "X", 图片: "图", Markdown: "M", 文本: "T", PDF: "P", 其他: "?" };
  const 色 = { Word: "#2B579A", Excel: "#217346", 图片: "#7F77DD", Markdown: "#5F5E5A", 文本: "#888780", PDF: "#C0392B", 其他: "#888780" };
  let 全部 = [], 分类 = "全部", 选中 = null;

  async function 刷新() {
    if (!人格们.length) await 加载人格();
    全部 = (await 请求("GET", "/api/works")).作品;
    if (选中 && !全部.some((w) => w.路径 === 选中)) 选中 = null;
    画分类(); 画主区();
  }

  function 筛选() {
    const 词 = $("作品搜索").value.trim().toLowerCase();
    return 全部.filter((w) => (分类 === "全部" || w.类型 === 分类 || w.任务 === 分类)
      && (!词 || (w.名字 + w.任务).toLowerCase().includes(词)));
  }

  function 画分类() {
    const 区 = $("作品分类");
    区.innerHTML = "";
    const 加 = (键, 名, 数) => {
      const 行 = document.createElement("div");
      行.className = "条目" + (分类 === 键 ? " 当前" : "");
      行.innerHTML = '<span class="名"></span><span class="弱"></span>';
      行.querySelector(".名").textContent = 名; 行.querySelector(".弱").textContent = 数;
      行.onclick = () => { 分类 = 键; 选中 = null; 画分类(); 画主区(); };
      区.appendChild(行);
    };
    加("全部", "全部作品", 全部.length);
    区.insertAdjacentHTML("beforeend", '<div class="分组">按类型</div>');
    for (const t of ["Word", "Excel", "图片", "Markdown", "文本", "PDF", "其他"]) {
      const 数 = 全部.filter((w) => w.类型 === t).length;
      if (数) 加(t, t, 数);
    }
    区.insertAdjacentHTML("beforeend", '<div class="分组">按任务</div>');
    for (const 任务 of [...new Set(全部.map((w) => w.任务))]) 加(任务, 任务, 全部.filter((w) => w.任务 === 任务).length);
  }
  $("作品搜索").oninput = () => 画主区();

  function 画主区() {
    const 列 = 筛选();
    const 主 = $("作品主区");
    主.innerHTML = `<div class="作品布局"><div class="主区"><h2>${转义(分类 === "全部" ? "全部作品" : 分类)} <span class="弱">${列.length} 个</span></h2><div class="作品网格"></div></div><aside class="作品预览" ${选中 ? "" : "hidden"}></aside></div>`;
    const 网格 = 主.querySelector(".作品网格");
    if (!列.length) { 网格.innerHTML = '<div class="空提示">还没有作品<br>让管家截图、写 Word / Excel，成品会出现在这里</div>'; return; }
    for (const w of 列) {
      const 卡 = document.createElement("div");
      卡.className = "作品卡" + (w.路径 === 选中 ? " 选中" : "");
      卡.title = w.路径;
      卡.innerHTML = `<div class="缩略"></div><div class="作品名"></div><div class="弱 作品信息"></div>`;
      const 缩 = 卡.querySelector(".缩略");
      if (w.类型 === "图片") 缩.innerHTML = `<img loading="lazy" src="/api/works/file?路径=${encodeURIComponent(w.路径)}" alt="">`;
      else { 缩.textContent = 图标[w.类型]; 缩.style.background = 色[w.类型]; }
      卡.querySelector(".作品名").textContent = w.名字;
      卡.querySelector(".作品信息").textContent = `${w.任务.replace(/^\d{4}-\d{2}-\d{2} /, "")} · ${new Date(w.时间 * 1000).toLocaleDateString()}`;
      卡.onclick = () => { 选中 = w.路径; 画主区(); };
      卡.ondblclick = () => 打开文件(w.路径);
      网格.appendChild(卡);
    }
    if (选中) 画预览(主.querySelector(".作品预览"), 全部.find((w) => w.路径 === 选中));
  }

  async function 画预览(区, w) {
    if (!w) return;
    区.innerHTML = `
      <div class="预览头"><b></b><button type="button" class="钮 小 关" title="关闭预览">✕</button></div>
      <div class="弱 预览信息"></div>
      <div class="按钮行">
        <button type="button" class="钮 小 开">打开</button>
        <button type="button" class="钮 小 显">在文件夹中显示</button>
      </div>
      <div class="按钮行 交给"><span class="弱">交给</span><select class="输入">${人格们.map((p) => `<option value="${p.id}">${转义(p.名字)}</option>`).join("")}</select><button type="button" class="钮 小 主 去">接着处理</button></div>
      <div class="预览内容"><div class="弱">加载中…</div></div>`;
    区.querySelector("b").textContent = w.名字;
    区.querySelector(".预览信息").textContent = `${w.类型} · ${大小文字(w.大小)} · ${w.任务}`;
    区.querySelector(".关").onclick = () => { 选中 = null; 画主区(); };
    区.querySelector(".开").onclick = () => 打开文件(w.路径);
    区.querySelector(".显").onclick = () => 请求("POST", "/api/reveal", { 路径: w.路径 });
    区.querySelector(".去").onclick = () => {
      切模块("对话"); 新对话(); 选人格(Number(区.querySelector(".交给 select").value));
      附上作品(w.路径, w.名字);
      文字框.value = w.类型 === "图片" ? "看看这张图，" : "看看这份作品，";
      文字框.focus();
    };
    const 内容 = 区.querySelector(".预览内容");
    try {
      const r = await 请求("GET", `/api/works/preview?路径=${encodeURIComponent(w.路径)}`);
      if (r.类型 === "图片") 内容.innerHTML = `<img src="${r.地址}" alt="" style="max-width:100%;border-radius:8px;border:1px solid var(--线)">`;
      else if (r.表) {
        内容.innerHTML = r.表.map((页) => `<div class="弱" style="margin:6px 0">${转义(页.名字)}</div><div class="表格框"><table>${页.行.map((行, i) => `<tr>${行.map((格) => i === 0 ? `<th>${转义(格)}</th>` : `<td>${转义(格)}</td>`).join("")}</tr>`).join("")}</table></div>`).join("");
      } else if (r.文字 != null) {
        内容.innerHTML = `<div class="气泡 预览文字">${r.类型 === "Markdown" || r.类型 === "Word" ? 渲染(r.文字) : `<pre style="white-space:pre-wrap">${转义(r.文字)}</pre>`}</div>`;
      } else 内容.innerHTML = `<div class="弱">${转义(r.说明 || "这种文件不能预览，点「打开」用电脑上的程序看")}</div>`;
    } catch { 内容.innerHTML = '<div class="错误">预览失败</div>'; }
  }

  模块们.作品 = { 进入: 刷新 };
})();
