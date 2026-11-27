"use strict";
/* 大脑模块：左边选人格 / 公共代码 / 历史版本，右边上面是结构图，下面是选中方块的 属性 · 代码 · 说明 · 轨迹 */
(() => {
  let 人格id = null;       // 当前看的人格
  let 目录 = null;         // /api/brain/catalog 的结果
  let 选中 = null;         // 选中的方块 id
  let 分页 = "属性";
  let 视图 = "结构";       // 结构 / 文件 / 历史
  let 文件视图 = null;     // 看公共代码时：{ 文件, 标记 }
  let 文件们 = [];
  let 代码 = null;         // 当前代码面板的数据
  let 编辑中 = false;
  const 类型名 = { 只读: "固定流程", 开关: "开关", 数字: "数值", 文字: "文字", 选择: "选择", 积木: "积木", 规则: "规则", 自定义规则: "自定义规则" };
  const 分组名 = { "记事.py": "记忆", "提醒.py": "提醒", "文件.py": "文件", "网页.py": "网页", "网页操作.py": "网页操作", "看图.py": "看图", "文档.py": "成品" };

  const 主 = () => $("大脑主区");
  async function 带详情(方法, 路径, 数据) {
    const r = await fetch(路径, { method: 方法, headers: 数据 ? { "Content-Type": "application/json; charset=utf-8" } : {}, body: 数据 ? JSON.stringify(数据) : undefined });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `出错了（${r.status}）`);
    return j;
  }
  const 查询 = (o) => Object.entries(o).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");
  function 提示(文字, 错 = false) {
    const 条 = 主().querySelector(".脑提示");
    if (!条) return;
    条.textContent = 文字;
    条.classList.toggle("错", 错);
    clearTimeout(提示.计时);
    提示.计时 = setTimeout(() => { 条.textContent = ""; }, 错 ? 8000 : 3000);
  }
  const 所有方块 = () => (目录?.列 || []).flatMap((列) => 列.方块);
  const 方块 = (id) => 所有方块().find((b) => b.id === id);

  /* ---------- 左栏 ---------- */
  function 画左栏() {
    const 区 = $("大脑人格");
    区.innerHTML = "";
    for (const p of 人格们) {
      const 行 = document.createElement("div");
      行.className = "条目" + (视图 === "结构" && p.id === 人格id ? " 当前" : "");
      行.innerHTML = `<span class="色点" style="background:${转义(p.颜色)}"></span><span class="名"><b></b><span class="片段"></span></span>`;
      行.querySelector("b").textContent = p.名字;
      行.querySelector(".片段").textContent = p.简介;
      行.onclick = () => { 人格id = p.id; 视图 = "结构"; 存.放("大脑人格", p.id); 加载(); };
      区.appendChild(行);
    }
    const 文 = $("大脑文件");
    文.innerHTML = "";
    let 上组 = "";
    for (const f of 文件们) {
      const 组 = f.文件.startsWith("工具/") ? "积木文件（工具/）" : "公共部件（管家/）";
      if (组 !== 上组) { 文.insertAdjacentHTML("beforeend", `<div class="分组">${组}</div>`); 上组 = 组; }
      const 行 = document.createElement("div");
      行.className = "条目" + (视图 === "文件" && 文件视图?.文件 === f.文件 ? " 当前" : "");
      行.title = f.说明 || f.文件;
      行.innerHTML = `<span class="名"><b></b><span class="片段"></span></span>`;
      行.querySelector("b").textContent = f.文件.split("/")[1];
      行.querySelector(".片段").textContent = f.说明 || `${f.行数} 行`;
      行.onclick = () => { 视图 = "文件"; 文件视图 = { 文件: f.文件, 标记: "" }; 编辑中 = false; 画左栏(); 画文件视图(); };
      文.appendChild(行);
    }
    $("大脑历史钮").classList.toggle("当前", 视图 === "历史");
  }

  /* ---------- 结构视图 ---------- */
  async function 加载(保留选中 = true) {
    if (!人格id || !人格们.some((p) => p.id === 人格id)) 人格id = 人格们[0]?.id ?? null;
    画左栏();
    if (!人格id) { 主().innerHTML = '<div class="空提示">还没有人格</div>'; return; }
    try {
      const [c, s] = await Promise.all([
        带详情("GET", `/api/brain/catalog?pid=${人格id}`),
        带详情("GET", `/api/brain/stats?pid=${人格id}`).catch(() => null),
      ]);
      目录 = c; 目录.统计 = s;
    } catch (e) { 主().innerHTML = `<div class="空提示">读不到结构：${转义(e.message)}</div>`; return; }
    if (!保留选中 || !方块(选中)) 选中 = "人设";
    if (视图 === "结构") 画结构();
  }

  function 方块值文字(b) {
    const v = b.值;
    switch (b.类型) {
      case "开关": case "规则": case "自定义规则": return v === false ? "关" : "开";
      case "数字": return v == null ? (b.空值 || "—") : String(b.id === "温度" ? Number(v).toFixed(1) : v);
      case "选择": return v ? v.split(":")[0].split("/").pop() : (b.空值 || "—");
      case "积木": return (v || []).includes("*") ? "全部" : `${(v || []).length} 块`;
      case "文字": return `${(v || "").length} 字`;
      default: return v == null ? "" : String(v);
    }
  }

  function 画结构() {
    const p = 目录.人格, s = 目录.统计;
    主().innerHTML = `
      <div class="脑头">
        <div class="大色" style="background:${转义(p.颜色)}">${转义(p.名字.slice(0, 1))}</div>
        <div class="脑头文"><h2></h2><div class="弱 简"></div></div>
        <div class="脑统计"></div>
        <span class="脑提示"></span>
      </div>
      <div class="结构图"></div>
      <div class="脑详情">
        <div class="脑分页"></div>
        <div class="脑内容"></div>
      </div>`;
    主().querySelector("h2").textContent = `${p.名字} 的大脑`;
    主().querySelector(".简").textContent = "从左到右是一句话的旅程：从哪进来 → 塞给模型什么 → 模型怎么想 → 怎么动手 → 留下什么。点方块看它的设置和代码。";
    主().querySelector(".脑统计").innerHTML = s && s.回答次数
      ? `<span title="最近记录的回答次数">${s.回答次数} 次回答</span><span title="平均用时">⏱ ${s.平均用时}s</span><span title="平均步数">${s.平均步数} 步</span><span title="积木全部成功的比例">✓ ${Math.round(s.成功率 * 100)}%</span>${s.被催促 ? `<span title="说一半停下、被催促的次数">催 ${s.被催促}</span>` : ""}`
      : '<span class="弱">还没有轨迹记录</span>';
    const 图 = 主().querySelector(".结构图");
    目录.列.forEach((列, i) => {
      if (i) 图.insertAdjacentHTML("beforeend", '<div class="列箭头">→</div>');
      const 栏 = document.createElement("div");
      栏.className = "结构列";
      栏.innerHTML = `<div class="列名">${转义(列.名称)}</div>`;
      for (const b of 列.方块) 栏.appendChild(画方块(b));
      if (列.名称 === "上下文组装") {
        const 加 = document.createElement("button");
        加.type = "button"; 加.className = "加方块"; 加.textContent = "＋ 自定义规则";
        加.onclick = 加自定义规则;
        栏.appendChild(加);
      }
      图.appendChild(栏);
    });
    画详情();
  }

  function 画方块(b) {
    const 块 = document.createElement("div");
    const 关 = ["开关", "规则", "自定义规则"].includes(b.类型) && b.值 === false;
    块.className = `方块 型-${b.类型}` + (b.id === 选中 ? " 选中" : "") + (关 ? " 关" : "");
    块.title = b.说明 || "";
    const 值 = 方块值文字(b);
    块.innerHTML = `<span class="块名"></span>${值 ? `<span class="块值"></span>` : ""}`;
    块.querySelector(".块名").textContent = b.名称;
    if (值) 块.querySelector(".块值").textContent = 值;
    if (["开关", "规则", "自定义规则"].includes(b.类型)) {  // 开关直接在图上点
      const 拨 = document.createElement("button");
      拨.type = "button"; 拨.className = "小拨" + (b.值 === false ? "" : " 开"); 拨.title = b.值 === false ? "点一下打开" : "点一下关掉";
      拨.onclick = (e) => { e.stopPropagation(); 切开关(b, b.值 === false); };
      块.appendChild(拨);
      块.querySelector(".块值")?.remove();
    }
    块.onclick = () => { 选中 = b.id; 编辑中 = false; 代码 = null; 画结构(); };
    return 块;
  }

  async function 改(绑定, 值, 成功话 = "已保存，下一句话就生效") {
    try {
      await 带详情("PATCH", `/api/brain/persona/${人格id}`, { 绑定, 值 });
      await 加载();
      if (绑定.startsWith("人格.")) 加载人格();  // 人格模块、对话下拉同步
      提示(成功话);
    } catch (e) { 提示(e.message, true); }
  }
  async function 切开关(b, 开) {
    if (b.类型 === "自定义规则") {
      const 新 = 目录.结构.自定义规则.map((r, i) => (i === b.序号 ? { ...r, 开 } : r));
      return 改("结构.自定义规则", 新);
    }
    return 改(b.绑定, 开);
  }
  async function 加自定义规则() {
    const 新 = [...目录.结构.自定义规则, { 名字: "新规则", 内容: "", 开: true }];
    await 改("结构.自定义规则", 新, "加好了，写上内容再保存");
    选中 = `自定义${新.length - 1}`; 分页 = "属性"; 画结构();
  }

  /* ---------- 下面的详情 ---------- */
  function 画详情() {
    const b = 方块(选中);
    const 页们 = ["属性", "代码", "说明", "轨迹"];
    const 签 = 主().querySelector(".脑分页");
    签.innerHTML = `<span class="脑选中名"></span>` + 页们.map((n) => `<button type="button" data-页="${n}" class="${n === 分页 ? "当前" : ""}">${n}</button>`).join("");
    签.querySelector(".脑选中名").textContent = b ? `${b.名称} · ${类型名[b.类型] || b.类型}` : "";
    签.querySelectorAll("button").forEach((x) => { x.onclick = () => { 分页 = x.dataset.页; 编辑中 = false; 画详情(); }; });
    const 区 = 主().querySelector(".脑内容");
    区.innerHTML = "";
    if (!b) return;
    ({ 属性: 画属性, 代码: () => 画代码(区, b.代码, b.类型 === "积木" ? 选中积木 : ""), 说明: 画说明, 轨迹: 画轨迹 })[分页](区, b);
  }

  let 选中积木 = "";
  function 画属性(区, b) {
    const 说明 = `<p class="弱 属性说明"></p>`;
    const v = b.值;
    switch (b.类型) {
      case "只读":
        区.innerHTML = `${说明}<div class="卡片">这是固定流程，没有可调的开关${v != null ? `；当前值：<b>${转义(v)}</b>` : ""}。想改它的做法，看「代码」页。</div>`;
        if (b.id === "上下文长度") 区.querySelector(".卡片").insertAdjacentHTML("beforeend", "<br><span class='弱'>上下文长度是全局设置（设置.yaml），所有人格共用。</span>");
        break;
      case "开关":
        区.innerHTML = `${说明}<label class="开关行"><input type="checkbox" ${v === false ? "" : "checked"}> 打开</label>`;
        区.querySelector("input").onchange = (e) => 改(b.绑定, e.target.checked);
        if (b.附加) {
          区.insertAdjacentHTML("beforeend", `<label class="字段 窄"><span>${转义(b.附加.名称)}</span><input type="number" min="0" max="100" class="输入" value="${b.附加值 ?? ""}"></label>`);
          区.querySelector("input[type=number]").onchange = (e) => 改(b.附加.绑定, Math.max(0, Math.min(100, Number(e.target.value) || 0)));
        }
        break;
      case "数字": {
        const [最小, 最大, 步] = b.范围 || [1, 200, 1];
        区.innerHTML = `${说明}
          ${b.空值 ? `<label class="开关行"><input type="checkbox" class="用全局" ${v == null ? "checked" : ""}> ${转义(b.空值)}${b.id === "历史" ? `（${目录.全局历史条数} 条）` : ""}</label>` : ""}
          <div class="数行"><input type="range" min="${最小}" max="${b.范围 ? 最大 : 200}" step="${步}" value="${v ?? (b.id === "历史" ? 目录.全局历史条数 : 最小)}"><b class="数值"></b>
          <button type="button" class="钮 小 主 存">保存</button></div>`;
        const 滑 = 区.querySelector("input[type=range]"), 显 = 区.querySelector(".数值"), 全 = 区.querySelector(".用全局");
        const 刷 = () => { 显.textContent = 步 < 1 ? Number(滑.value).toFixed(1) : 滑.value; 滑.disabled = !!全?.checked; };
        滑.oninput = 刷; if (全) 全.onchange = () => { 刷(); if (全.checked) 改(b.绑定, null); }; 刷();
        区.querySelector(".存").onclick = () => 改(b.绑定, 全?.checked ? null : Number(滑.value));
        break;
      }
      case "选择": {
        const 选项 = [...new Set([...(目录.模型们 || []), ...(v ? [v] : [])])];
        区.innerHTML = `${说明}<label class="字段 窄"><span>用哪个模型</span><select class="输入">
          <option value="">${转义(b.空值 || "默认")}（${转义(目录.全局模型)}）</option>
          ${选项.map((m) => `<option value="${转义(m)}" ${m === v ? "selected" : ""}>${转义(m)}</option>`).join("")}</select></label>
          <div class="弱">只列出 Ollama 里已经下载好的模型。换成不支持工具调用的模型，积木就用不了了。</div>`;
        区.querySelector("select").onchange = (e) => 改(b.绑定, e.target.value);
        break;
      }
      case "文字":
        区.innerHTML = `${说明}<textarea class="脑长文"></textarea><div class="按钮行"><button type="button" class="钮 主 存">保存</button><span class="弱 字数"></span></div>`;
        { const t = 区.querySelector("textarea"); t.value = v || "";
          const 数 = () => { 区.querySelector(".字数").textContent = `${t.value.length} 字`; }; t.oninput = 数; 数();
          区.querySelector(".存").onclick = () => 改(b.绑定, t.value); }
        break;
      case "规则":
        区.innerHTML = `${说明}<label class="开关行"><input type="checkbox" ${v === false ? "" : "checked"}> 这个人格用这段规则</label>
          <div class="字段"><span>规则文字（⚠ 所有人格共用这一份，改了大家一起变）</span><textarea class="脑长文"></textarea></div>
          <div class="按钮行"><button type="button" class="钮 主 存">保存规则文字</button><button type="button" class="钮 恢复">恢复默认文字</button></div>`;
        区.querySelector("input").onchange = (e) => 改(b.绑定, e.target.checked);
        区.querySelector("textarea").value = b.规则文字 || "";
        区.querySelector(".存").onclick = () => 改(`规则库.${b.规则键}`, 区.querySelector("textarea").value, "规则已保存，所有人格下一句话生效");
        区.querySelector(".恢复").onclick = () => { if (confirm("把这段规则恢复成默认文字？")) 改(`规则库恢复.${b.规则键}`, null, "已恢复默认"); };
        break;
      case "自定义规则":
        区.innerHTML = `${说明}<label class="开关行"><input type="checkbox" class="开" ${v === false ? "" : "checked"}> 打开</label>
          <label class="字段 窄"><span>名字</span><input type="text" class="名" maxlength="20"></label>
          <div class="字段"><span>规则内容（会原样放进这个人格的上下文，写成「## 标题」+ 要点最清楚）</span><textarea class="脑长文" placeholder="## 我的规则&#10;- 回答前先复述一遍主人的要求&#10;- …"></textarea></div>
          <div class="按钮行"><button type="button" class="钮 主 存">保存</button><button type="button" class="钮 危 删">删除这条规则</button></div>`;
        区.querySelector(".名").value = b.名称;
        区.querySelector("textarea").value = b.内容 || "";
        区.querySelector(".开").onchange = (e) => 切开关(b, e.target.checked);
        区.querySelector(".存").onclick = () => 改("结构.自定义规则", 目录.结构.自定义规则.map((r, i) => (i === b.序号
          ? { 名字: 区.querySelector(".名").value.trim() || "自定义规则", 内容: 区.querySelector("textarea").value, 开: 区.querySelector(".开").checked } : r)));
        区.querySelector(".删").onclick = () => { if (confirm(`删除规则「${b.名称}」？`)) { 选中 = "人设"; 改("结构.自定义规则", 目录.结构.自定义规则.filter((_, i) => i !== b.序号), "已删除"); } };
        break;
      case "积木": 画积木属性(区, b); break;
    }
    区.querySelector(".属性说明").textContent = b.说明 || "";
  }

  function 画积木属性(区, b) {
    const 已选 = b.值 || [], 全部 = 已选.includes("*");
    const 分组 = {};
    for (const k of 目录.积木) (分组[分组名[k.来源] || k.来源.replace(".py", "")] ||= []).push(k);
    区.innerHTML = `<p class="弱 属性说明"></p>
      <label class="开关行"><input type="checkbox" class="全部" ${全部 ? "checked" : ""}> 全部积木（包括以后新加的）</label>
      <div class="积木勾选 脑积木"></div>
      <div class="按钮行"><button type="button" class="钮 主 存">保存积木</button><span class="弱">点积木名旁边的「码」可以看那块积木的代码</span></div>`;
    const 格 = 区.querySelector(".脑积木");
    for (const [组, 列] of Object.entries(分组)) {
      格.insertAdjacentHTML("beforeend", `<div class="组名">${转义(组)}</div>`);
      for (const k of 列) {
        const 标 = document.createElement("label");
        标.innerHTML = `<input type="checkbox" value="${转义(k.名字)}"><span></span><a class="看码" title="看这块积木的代码">码</a>`;
        标.querySelector("span").textContent = k.名字;
        标.title = k.说明 || "";
        const 勾 = 标.querySelector("input");
        勾.checked = 全部 || 已选.includes(k.名字); 勾.disabled = 全部;
        标.querySelector(".看码").onclick = (e) => { e.preventDefault(); 选中积木 = k.名字; 分页 = "代码"; 画详情(); };
        格.appendChild(标);
      }
    }
    const 全 = 区.querySelector(".全部");
    全.onchange = () => 格.querySelectorAll("input").forEach((x) => { x.disabled = 全.checked; if (全.checked) x.checked = true; });
    区.querySelector(".存").onclick = () => 改(b.绑定, 全.checked ? ["*"] : [...格.querySelectorAll("input:checked")].map((x) => x.value));
  }

  function 画说明(区, b) {
    const 位置 = b.代码 ? `<code>${转义(b.代码.文件)}</code> 里的 <code># 【${转义(b.代码.标记)}】</code> 那一段` : "（没有对应代码）";
    const 怎么改 = {
      只读: "这一步是固定流程，没有开关。想改它的做法只能改代码：去「代码」页，解锁后修改，或者点「交给 Claude Code 改」。",
      开关: "在「属性」里打开或关掉（结构图上方块右边的小开关也可以），只对这个人格生效，下一句话就生效。",
      数字: "在「属性」里拖动数值后保存，只对这个人格生效。",
      文字: "在「属性」里直接改文字后保存，下一句话就生效。",
      选择: "在「属性」里选，只对这个人格生效。",
      积木: "在「属性」里勾选这个人格能用哪些积木。积木越少，小模型越专注、越不容易用错。每块积木的代码在 工具/ 文件夹里。",
      规则: "开关只管这个人格用不用；规则文字是所有人格共用的一份，改了大家一起变。",
      自定义规则: "这是你给这个人格单独加的规则，只对它有效。",
    }[b.类型] || "";
    区.innerHTML = `<div class="说明块">
      <h4>它是做什么的</h4><p></p>
      <h4>怎么调</h4><p>${转义(怎么改)}</p>
      <h4>代码在哪</h4><p>${位置}。代码里的标记注释请不要删，结构图靠它找到代码。</p>
      <h4>改坏了怎么办</h4><p>每次在这里保存代码都会自动存一个版本，可以在左下「历史版本」里看改了什么、一键撤销。万一管家起不来，双击项目文件夹里的「恢复上一版.bat」。</p></div>`;
    区.querySelector("p").textContent = b.说明 || "";
  }

  async function 画轨迹(区, b) {
    区.innerHTML = '<div class="弱">读取中…</div>';
    const 部件 = b.类型 === "积木" && 选中积木 ? `积木:${选中积木}` : b.id;
    let r;
    try { r = await 带详情("GET", `/api/brain/traces?${查询({ pid: 人格id, 部件 })}`); } catch (e) { 区.innerHTML = `<div class="弱">${转义(e.message)}</div>`; return; }
    const 筛 = { 半途催促: "只列出被催促过的回答", 失败提示: "只列出有积木失败的回答" }[b.id] || (部件.startsWith("积木:") ? `只列出用过「${部件.slice(3)}」的回答` : "最近的回答");
    if (!r.轨迹.length) { 区.innerHTML = `<div class="弱">${转义(筛)}：还没有记录。${目录.结构.记录轨迹 ? "跟这个人格聊几句就会有。" : "（「思考轨迹」开关是关着的）"}</div>`; return; }
    区.innerHTML = `<div class="弱" style="margin-bottom:6px">${转义(筛)}（${r.轨迹.length} 条）。点开看每一步想了什么、用了哪些积木。</div><div class="轨迹表"></div>`;
    const 表 = 区.querySelector(".轨迹表");
    for (const t of r.轨迹) {
      const 时 = new Date(t.时间 * 1000);
      const 积木数 = t.步骤.reduce((n, s) => n + s.积木.length, 0);
      const 行 = document.createElement("details");
      行.className = "轨迹行";
      行.innerHTML = `<summary><span class="时">${时.getMonth() + 1}-${时.getDate()} ${String(时.getHours()).padStart(2, "0")}:${String(时.getMinutes()).padStart(2, "0")}</span>
        <span class="问"></span><span class="弱">${t.步骤.length} 步 · ${积木数} 积木 · ${t.用时}s</span>${t.催促 ? '<span class="签 黄">催</span>' : ""}${t.成功 ? "" : '<span class="签 红">有失败</span>'}</summary><div class="步们"></div>`;
      行.querySelector(".问").textContent = t.问题 || "（无文字）";
      const 步们 = 行.querySelector(".步们");
      for (const s of t.步骤) {
        const 步 = document.createElement("div");
        步.className = "一步";
        步.innerHTML = `<div class="步号">第 ${s.步} 步 <span class="弱">${s.用时 ?? ""}s</span>${s.催促 ? ' <span class="签 黄">这一步后被催促</span>' : ""}</div>`;
        if (s.想) 步.insertAdjacentHTML("beforeend", `<div class="想"><b>想：</b><span></span></div>`), 步.querySelector(".想 span").textContent = s.想.slice(0, 1200);
        if (s.说) 步.insertAdjacentHTML("beforeend", `<div class="说"><b>说：</b><span></span></div>`), 步.querySelector(".说 span").textContent = s.说.slice(0, 1200);
        for (const j of s.积木) {
          const 用 = document.createElement("div");
          用.className = "用积木 " + (j.成功 ? "成" : "败");
          用.innerHTML = `<b></b> <code></code> → <span></span>`;
          用.querySelector("b").textContent = `${j.成功 ? "✓" : "✗"} ${j.名字}${j.原名 ? `（模型写的是「${j.原名}」，已纠正）` : ""}`;
          用.querySelector("code").textContent = JSON.stringify(j.参数);
          用.querySelector("span").textContent = String(j.结果 || "").slice(0, 300);
          步.appendChild(用);
        }
        步们.appendChild(步);
      }
      表.appendChild(行);
    }
  }

  /* ---------- 代码面板（结构视图下面 / 公共代码视图都用它） ---------- */
  async function 画代码(区, 位置, 积木名 = "") {
    if (!位置 && !积木名) { 区.innerHTML = '<div class="弱">这个方块没有对应的代码</div>'; return; }
    区.innerHTML = '<div class="弱">读取中…</div>';
    try {
      代码 = await 带详情("GET", `/api/brain/code?${查询(积木名 ? { 积木: 积木名 } : { 文件: 位置.文件, 标记: 位置.标记 || "" })}`);
    } catch (e) { 区.innerHTML = `<div class="弱">${转义(e.message)}</div>`; return; }
    代码.标记 = 积木名 ? `积木「${积木名}」` : (位置.标记 || "");
    编辑中 ? 画编辑器(区) : 画只读代码(区);
  }

  function 画只读代码(区) {
    const c = 代码, 有段 = c.起 > 0;
    区.innerHTML = `<div class="码头">
        <code class="码文件"></code>${有段 ? `<span class="弱">第 ${c.起}–${c.止} 行（${转义(c.标记)}）</span>` : ""}
        <span class="码按钮">
          ${有段 ? '<button type="button" class="钮 小 跳">回到这段</button>' : ""}
          <button type="button" class="钮 小 交" title="把文件位置和要求整理成一段话，复制后粘贴给 Claude Code / Codex">交给 Claude Code 改</button>
          ${c.可改 ? `<button type="button" class="钮 小 解">🔒 解锁修改${有段 ? "这段" : ""}</button>` : '<span class="弱">只读</span>'}
        </span></div>
      <div class="码区"></div>`;
    区.querySelector(".码文件").textContent = c.文件;
    const 码区 = 区.querySelector(".码区");
    const 片 = document.createDocumentFragment();
    c.行.forEach((html, i) => {
      const 行 = document.createElement("div");
      const 号 = i + 1;
      行.className = "码行" + (有段 && 号 >= c.起 && 号 <= c.止 ? " 段" : "") + (/【\/?[^】]+】/.test(c.原文.split("\n")[i] || "") && /^\s*#/.test(c.原文.split("\n")[i] || "") ? " 标" : "");
      行.innerHTML = `<span class="号">${号}</span><span class="文">${html || " "}</span>`;
      片.appendChild(行);
    });
    码区.appendChild(片);
    const 跳 = () => { const 目标 = 码区.children[Math.max(0, c.起 - 3)]; if (目标) 码区.scrollTop = 目标.offsetTop; };
    if (有段) { requestAnimationFrame(跳); 区.querySelector(".跳").onclick = 跳; }
    区.querySelector(".交").onclick = () => 交给大模型();
    const 解 = 区.querySelector(".解");
    if (解) 解.onclick = () => { 编辑中 = true; 画编辑器(区); };
  }

  function 画编辑器(区) {
    const c = 代码, 行们 = c.原文.split("\n"), 有段 = c.起 > 0;
    const 段 = 有段 ? 行们.slice(c.起 - 1, c.止).join("\n") : c.原文;
    区.innerHTML = `<div class="码头">
        <code class="码文件"></code><span class="弱">${有段 ? `正在改第 ${c.起}–${c.止} 行` : "正在改整个文件"}</span>
        <span class="码按钮"><button type="button" class="钮 小 取消">取消</button></span></div>
      <div class="改码提醒">⚠ 改代码会影响${c.文件.startsWith("工具/") ? "这个积木文件里的所有积木（保存后马上生效）" : "所有人格（保存后要重启管家才生效）"}。保存前会检查语法，并自动存一个版本，可以随时撤销。标记注释 <code># 【…】</code> 请保留。</div>
      <textarea class="码编辑" spellcheck="false"></textarea>
      <div class="按钮行"><input type="text" class="输入 改说明" placeholder="这次改了什么（会记进历史版本，可不填）" style="flex:1;min-width:200px">
        <button type="button" class="钮 主 存">检查语法并保存</button></div>`;
    区.querySelector(".码文件").textContent = c.文件;
    const t = 区.querySelector(".码编辑");
    t.value = 段;
    t.style.height = Math.min(560, Math.max(220, (段.split("\n").length + 2) * 19)) + "px";
    t.onkeydown = (e) => {  // Tab 缩进 4 个空格
      if (e.key === "Tab") { e.preventDefault(); const s = t.selectionStart; t.setRangeText("    ", s, t.selectionEnd, "end"); }
    };
    区.querySelector(".取消").onclick = () => { 编辑中 = false; 画只读代码(区); };
    区.querySelector(".存").onclick = async () => {
      const 新全文 = 有段 ? [...行们.slice(0, c.起 - 1), ...t.value.split("\n"), ...行们.slice(c.止)].join("\n") : t.value;
      if (新全文 === c.原文) { 提示("没有改动"); return; }
      try {
        const r = await 带详情("PUT", "/api/brain/code", { 文件: c.文件, 内容: 新全文, 哈希: c.哈希, 说明: 区.querySelector(".改说明").value });
        编辑中 = false;
        if (r.积木错误?.length) 提示(`已保存，但积木加载出错：${r.积木错误.map((x) => x.文件 + " " + x.错误).join("；")}`, true);
        else 提示(r.改完要重启 ? "已保存（存了一个版本）。重启管家后生效" : "已保存，积木已重新加载");
        if (r.改完要重启) 显示重启条();
        刷新文件();
        const 区父 = 区;
        await 画代码(区父, c.标记.startsWith("积木「") ? null : { 文件: c.文件, 标记: c.标记 }, c.标记.startsWith("积木「") ? c.标记.slice(3, -1) : "");
      } catch (e) { 提示(e.message, true); }
    };
  }

  function 交给大模型() {
    const c = 代码;
    const 段 = c.起 > 0 ? `第 ${c.起}–${c.止} 行（标记 # 【${c.标记}】 那一段）` : "整个文件";
    const 话 = `请帮我修改小管家（项目在 D:\\本地小模型）的代码。\n\n文件：${c.文件}\n位置：${段}\n` +
      (目录 ? `相关人格：${目录.人格.名字}；结构图方块：${方块(选中)?.名称 || ""}\n` : "") +
      `\n我想要的效果：\n（在这里写你想怎么改）\n\n要求：\n- 保留代码里的 # 【…】 标记注释（大脑模块靠它们定位代码）\n- 改 管家/ 下的文件后需要重启管家；改 工具/ 下的积木会自动重新加载\n- 改完提交一个 git 版本，说明写清楚改了什么`;
    const 成 = () => 提示("已复制，粘贴给 Claude Code / Codex，再补上你想要的效果");
    (navigator.clipboard?.writeText(话) || Promise.reject()).then(成).catch(() => { prompt("复制下面这段话：", 话); });
  }

  function 显示重启条() {
    if (主().querySelector(".重启条")) return;
    const 条 = document.createElement("div");
    条.className = "重启条";
    条.innerHTML = '管家的代码改过了，<b>重启管家</b>后才生效。<button type="button" class="钮 小 主">现在重启</button>';
    条.querySelector("button").onclick = 重启;
    主().prepend(条);
  }
  async function 重启() {
    if (!confirm("重启小管家？窗口会关掉，几秒后自动重新打开。正在回答的话会中断。")) return;
    try { await 带详情("POST", "/api/brain/restart"); } catch {}
    document.body.innerHTML = '<div class="空提示" style="margin-top:30vh">小管家正在重启…<br>几秒后会自动打开新窗口。<br><span class="弱">万一起不来，双击项目文件夹里的「恢复上一版.bat」</span></div>';
  }

  /* ---------- 公共代码视图 ---------- */
  function 画文件视图() {
    const f = 文件们.find((x) => x.文件 === 文件视图.文件);
    主().innerHTML = `<div class="脑头"><div class="脑头文"><h2></h2><div class="弱 简"></div></div><span class="脑提示"></span></div>
      <div class="标记签"></div><div class="脑详情 满"><div class="脑内容"></div></div>`;
    主().querySelector("h2").textContent = 文件视图.文件;
    主().querySelector(".简").textContent = (f?.说明 || "") + (文件视图.文件.startsWith("管家/") ? "　（公共部件：所有人格共用，改了要重启）" : "　（积木文件：保存后马上重新加载）");
    const 签区 = 主().querySelector(".标记签");
    const 标们 = f?.标记 || [];
    签区.innerHTML = 标们.length ? '<span class="弱">跳到：</span>' : "";
    for (const 标 of 标们) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "签钮" + (文件视图.标记 === 标 ? " 当前" : ""); b.textContent = 标.split(":").pop();
      b.title = 标;
      b.onclick = () => { 文件视图.标记 = 标; 编辑中 = false; 画文件视图(); };
      签区.appendChild(b);
    }
    画代码(主().querySelector(".脑内容"), 文件视图);
  }

  /* ---------- 历史版本 ---------- */
  async function 画历史() {
    视图 = "历史"; 画左栏();
    主().innerHTML = `<div class="脑头"><div class="脑头文"><h2>历史版本</h2><div class="弱">每次保存代码都是一个版本。点一个版本看改了什么；「撤销」会新建一个版本把那次改动反过来（不会丢东西）。</div></div><span class="脑提示"></span></div>
      <div class="历史布局"><div class="版本表">读取中…</div><div class="改动区"><div class="空提示">← 选一个版本</div></div></div>`;
    let r;
    try { r = await 带详情("GET", "/api/brain/history"); } catch (e) { 主().querySelector(".版本表").textContent = e.message; return; }
    const 表 = 主().querySelector(".版本表");
    表.innerHTML = "";
    for (const v of r.版本) {
      const 行 = document.createElement("div");
      行.className = "条目 版本行";
      行.innerHTML = `<span class="名"><b></b><span class="片段"></span></span>${v.版本 === r.能用的版本 ? '<span class="签 绿" title="最近一次成功启动时的版本，恢复上一版.bat 会回到这里">能用</span>' : ""}`;
      行.querySelector("b").textContent = v.说明;
      行.querySelector(".片段").textContent = `${v.时间} · ${v.短} · ${v.文件.join("、")}`;
      行.onclick = () => { 表.querySelectorAll(".当前").forEach((x) => x.classList.remove("当前")); 行.classList.add("当前"); 看改动(v); };
      表.appendChild(行);
    }
  }
  async function 看改动(v) {
    const 区 = 主().querySelector(".改动区");
    区.innerHTML = '<div class="弱">读取中…</div>';
    let r;
    try { r = await 带详情("GET", `/api/brain/diff?版本=${v.版本}`); } catch (e) { 区.textContent = e.message; return; }
    区.innerHTML = `<div class="按钮行" style="margin:0 0 8px"><b class="题"></b><span style="flex:1"></span><button type="button" class="钮 小 危 撤">撤销这次改动</button></div><pre class="差异"></pre>`;
    区.querySelector(".题").textContent = v.说明;
    const 前 = 区.querySelector(".差异");
    for (const 行 of r.改动.split("\n")) {
      const s = document.createElement("div");
      s.className = 行.startsWith("+++") || 行.startsWith("---") ? "差头" : 行.startsWith("+") ? "加" : 行.startsWith("-") ? "减" : 行.startsWith("@@") ? "位" : 行.startsWith("diff ") ? "差头 文" : "";
      s.textContent = 行 || " ";
      前.appendChild(s);
    }
    区.querySelector(".撤").onclick = async () => {
      if (!confirm(`撤销「${v.说明}」？会新建一个版本把这次改动反过来。`)) return;
      try {
        const x = await 带详情("POST", "/api/brain/revert", { 版本: v.版本 });
        await 画历史();
        提示(x.改完要重启 ? "已撤销。重启管家后生效" : "已撤销");
        if (x.改完要重启) 显示重启条();
        刷新文件();
      } catch (e) { 提示(e.message, true); }
    };
  }

  async function 刷新文件() {
    try { 文件们 = (await 带详情("GET", "/api/brain/files")).文件.filter((f) => !f.文件.endsWith("__init__.py")); } catch { 文件们 = []; }
    画左栏();
  }

  $("大脑历史钮").onclick = 画历史;
  $("大脑重启钮").onclick = 重启;

  模块们["大脑"] = {
    async 进入() {
      if (!人格们.length) await 加载人格();
      if (!人格id) 人格id = Number(存.取("大脑人格")) || null;
      await 刷新文件();
      if (视图 === "结构") await 加载();
      else if (视图 === "文件") 画文件视图();
      else 画历史();
    },
  };
  window.大脑页 = { 看人格(id) { 人格id = id; 视图 = "结构"; 切模块("大脑"); } };
})();
