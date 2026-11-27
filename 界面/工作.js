"use strict";
/* 工作模块：
   任务页 = 左边任务列表 | 中间对话（和"对话"模块是同一个对话框，借过来用）| 右边任务详情（文件 + 步骤）
   浏览器页 = 管家专用 Edge 的实时画面；流程页 = 阶段 4 */
(() => {
  let 页 = "任务", 任务们 = [], 选中任务 = null, 浏览ws = null, 待建任务 = false;
  const 模块 = document.querySelector('.模块[data-模块="工作"]');
  const 对话中栏 = $("对话中栏");

  function 借来对话() { if (对话中栏.parentElement !== $("工作对话槽")) $("工作对话槽").appendChild(对话中栏); }
  function 还回对话() { if (对话中栏.parentElement !== $("布局")) $("布局").insertBefore(对话中栏, $("右栏")); }

  document.querySelectorAll("#工作分页 button").forEach((b) => {
    b.onclick = () => { 页 = b.dataset.页; document.querySelectorAll("#工作分页 button").forEach((x) => x.classList.toggle("当前", x === b)); 进入(); };
  });

  async function 进入() {
    if (!人格们.length) await 加载人格();
    const 任务页 = 页 === "任务";
    模块.classList.toggle("整页", !任务页);
    $("工作主区").hidden = 任务页;
    if (页 !== "浏览器") 关直播();
    if (任务页) {
      借来对话();
      await 刷新任务();
      画任务列表();
      // 当前对话正好是某个任务的，就直接显示它
      const 对应 = 任务们.find((t) => t.对话id && t.对话id === 当前对话id);
      if (对应) { 选中任务 = 对应.id; 画任务列表(); 画详情(对应.id); }
      else if (选中任务 && 任务们.some((t) => t.id === 选中任务)) 选任务(任务们.find((t) => t.id === 选中任务));
      else 新任务();
    } else {
      还回对话();
      if (页 === "浏览器") { $("任务列表").innerHTML = 浏览说明; 画浏览器(); }
      else { $("任务列表").innerHTML = ""; 画流程(); }
    }
  }

  function 离开() { 关直播(); 还回对话(); }

  /* ---------- 任务列表 ---------- */
  async function 刷新任务() { 任务们 = (await 请求("GET", "/api/tasks")).任务.filter((t) => t.存在); }

  function 画任务列表() {
    const 区 = $("任务列表");
    区.innerHTML = '<button type="button" class="新对话按钮 新任务钮">＋ 新任务</button>';
    区.querySelector(".新任务钮").onclick = 新任务;
    if (!任务们.length) 区.insertAdjacentHTML("beforeend", '<div class="目录空">还没有任务</div>');
    for (const t of 任务们) {
      const p = 人格(t.人格id);
      const 行 = document.createElement("div");
      行.className = "条目" + (t.id === 选中任务 ? " 当前" : "");
      行.innerHTML = `<span class="色点" style="background:${转义(p?.颜色 || "var(--更弱)")}"></span><span class="名"><b></b><span class="片段"></span></span>`;
      行.querySelector("b").textContent = t.名字;
      行.querySelector(".片段").textContent = `${p?.名字 || "外部 agent"} · ${t.文件数} 个文件 · ${new Date(t.更新时间 * 1000).toLocaleDateString()}`;
      行.onclick = () => 选任务(t);
      区.appendChild(行);
    }
  }

  function 选任务(t) {
    选中任务 = t.id; 待建任务 = false;
    画任务列表();
    if (t.对话id) { if (t.对话id !== 当前对话id) 打开对话(t.对话id); }
    else 新对话();
    画详情(t.id);
  }

  function 新任务() {
    选中任务 = null; 待建任务 = true;
    画任务列表();
    新对话();
    // 工作默认交给"全能"的人格（勾了全部积木的，一般是管家）；主人可以在上方改
    const 全能 = 人格们.find((p) => p.积木.includes("*")) || 人格们[0];
    if (全能) 选人格(全能.id);
    const 例子们 = [
      "搜索三款 8GB 显存的游戏本，把型号、价格、显卡整理成 Excel",
      "截一下 https://www.microsoft.com/zh-cn 的首页，识别文字，写一份 Word 小结",
      "把工作区里最新的 Markdown 文件翻译成英文",
      "打开 https://github.com/login ，我要登录",
    ];
    $("工作详情").innerHTML = `
      <div class="题">新任务</div>
      <p class="弱" style="line-height:1.7">直接在中间的对话框说要做什么，管家会自动建一个任务文件夹，产出的文件都放在里面。<br>上方可以选由哪个人格来做；多步骤的活建议打开「深度思考」。</p>
      <h3>试试这些</h3>
      ${例子们.map((e) => `<button type="button" class="例子">${转义(e)}</button>`).join("")}
      <h3>小贴士</h3>
      <p class="弱" style="line-height:1.7">· 浏览器在后台跑，想看它在干嘛，点左上角「浏览器」<br>· 做完的文件也会出现在「作品」里</p>`;
    $("工作详情").querySelectorAll(".例子").forEach((b) => { b.onclick = () => { 文字框.value = b.textContent; 调整高度(); 文字框.focus(); }; });
    文字框.focus();
  }

  /* 第一句话发出、对话建好后，马上给它建任务文件夹（由 app.js 调用） */
  async function 收到消息(对话id, 文字) {
    if (当前模块 !== "工作" || 页 !== "任务" || !待建任务) return;
    待建任务 = false;
    const 名字 = (文字 || "新任务")
      .replace(/https?:\/\/(?:www\.)?([^/\s]+)\S*/g, "$1")   // 网址只留域名
      .split(/[，,。；;！!？?\n]/)[0].replace(/^新任务「(.+?)」.*/, "$1").trim().slice(0, 20) || "新任务";
    const t = await 请求("POST", "/api/tasks", { 名字, 对话id });
    选中任务 = t.id;
    await 刷新任务(); 画任务列表(); 画详情(t.id);
  }

  async function 刷新详情() {
    if (当前模块 !== "工作" || 页 !== "任务") return;
    await 刷新任务(); 画任务列表();
    if (选中任务) 画详情(选中任务);
  }

  /* ---------- 右边：任务详情 ---------- */
  async function 画详情(任务id) {
    let t;
    try { t = await 请求("GET", `/api/tasks/${任务id}`); } catch { return; }
    if (任务id !== 选中任务) return;
    const p = 人格(t.人格id);
    const 区 = $("工作详情");
    区.innerHTML = `
      <div class="题"><span class="色点" style="background:${转义(p?.颜色 || "var(--更弱)")}"></span><span class="名"></span></div>
      <div class="弱 信息" style="margin-top:4px"></div>
      <div class="按钮行"><button type="button" class="钮 小 开夹">打开文件夹</button><button type="button" class="钮 小 看浏览">看浏览器</button></div>
      <h3>产出的文件（${t.文件.length}）</h3><div class="任务文件"></div>
      <h3>步骤（${t.步骤.length}）</h3><div class="时间线"></div>`;
    区.querySelector(".名").textContent = t.名字;
    区.querySelector(".信息").textContent = `负责：${p?.名字 || "外部 agent"}`;
    区.querySelector(".开夹").onclick = () => 打开文件(t.文件夹);
    区.querySelector(".看浏览").onclick = () => document.querySelector('#工作分页 [data-页="浏览器"]').click();
    const 文件区 = 区.querySelector(".任务文件");
    if (!t.文件.length) 文件区.innerHTML = '<div class="弱">还没有文件</div>';
    for (const f of t.文件) {
      const 行 = document.createElement("div");
      行.className = "文件行"; 行.title = f.路径 + "\n点击打开";
      行.innerHTML = `<span class="等级">${转义(f.类型)}</span><span class="名"></span><span class="小">${大小文字(f.大小)}</span>`;
      行.querySelector(".名").textContent = f.名字;
      行.onclick = () => 打开文件(f.路径);
      文件区.appendChild(行);
    }
    const 线 = 区.querySelector(".时间线");
    if (!t.步骤.length) 线.innerHTML = '<div class="弱" style="padding-left:10px">还没有步骤</div>';
    for (const s of t.步骤) {
      const 行 = document.createElement("div");
      行.className = "步骤 " + (s.成功 ? "成" : "败");
      行.innerHTML = '<span class="点"></span><div class="步内容"><div><b></b> <span class="弱"></span></div><div class="弱 参"></div></div>';
      行.querySelector("b").textContent = s.积木;
      行.querySelector(".弱").textContent = s.时间;
      行.querySelector(".参").textContent = s.参数;
      行.title = 结果摘要(s.结果);
      线.appendChild(行);
    }
  }

  /* ---------- 浏览器直播 ---------- */
  const 浏览说明 = `<div class="弱 说明" style="padding:6px 8px;line-height:1.8">
    这是管家专用 Edge 的实时画面（浏览器在后台运行）。<br>· 点画面 = 点网页<br>· 滚轮 = 滚动页面<br>· 点一下画面后可以直接打字（英文、回车、删除）<br>· 中文请用下面的"输入文字"框<br>· 登录账号也在这里操作，登录状态会保存给管家用<br>· 管家用积木截图、读网页时，画面会自动切过去</div>`;

  function 画浏览器() {
    const 主 = $("工作主区");
    主.innerHTML = `
      <div class="浏览器框">
        <div class="浏览工具栏">
          <button type="button" class="钮 小" data-动="后退" title="后退">←</button>
          <button type="button" class="钮 小" data-动="前进" title="前进">→</button>
          <button type="button" class="钮 小" data-动="刷新" title="刷新">↻</button>
          <input class="输入 地址" placeholder="输入网址，回车打开" spellcheck="false">
          <span class="弱 浏览状态">连接中…</span>
        </div>
        <div class="画面框" tabindex="0" title="点击 = 点网页；点一下后可以直接按键"><img class="画面" alt=""></div>
        <div class="浏览工具栏">
          <input class="输入 打字" placeholder="输入文字（支持中文），回车发到网页里当前的输入框">
          <button type="button" class="钮 小 发字">发送文字</button>
          <button type="button" class="钮 小" data-键="Enter">回车</button>
          <button type="button" class="钮 小" data-键="Backspace">退格</button>
          <button type="button" class="钮 小" data-键="Tab">Tab</button>
        </div>
      </div>`;
    const 图 = 主.querySelector(".画面"), 框 = 主.querySelector(".画面框"), 地址 = 主.querySelector(".地址"), 状态 = 主.querySelector(".浏览状态");
    const 发 = (动作) => { if (浏览ws?.readyState === 1) 浏览ws.send(JSON.stringify(动作)); };
    关直播();
    浏览ws = new WebSocket(`ws://${location.host}/ws/browser`);
    浏览ws.onmessage = (e) => {
      const 事 = JSON.parse(e.data);
      if (事.类型 === "帧") { 图.src = "data:image/jpeg;base64," + 事.图; if (document.activeElement !== 地址) 地址.value = 事.网址 || ""; 状态.textContent = ""; }
      else if (事.类型 === "网址") 地址.value = 事.网址;
      else if (事.类型 === "状态") 状态.textContent = 事.文字;
    };
    浏览ws.onclose = () => { 状态.textContent = "已断开"; };
    const 比例 = (e) => { const r = 图.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height }; };
    图.onclick = (e) => { 框.focus(); const p = 比例(e); if (p.x >= 0 && p.x <= 1 && p.y >= 0 && p.y <= 1) 发({ 类型: "点击", ...p }); };
    图.onwheel = (e) => { e.preventDefault(); 发({ 类型: "滚动", ...比例(e), dy: e.deltaY }); };
    框.onkeydown = (e) => {
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      e.preventDefault();
      if (e.key.length === 1) 发({ 类型: "输入", 文字: e.key });
      else if (["Enter", "Backspace", "Tab", "Escape", "Delete", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) 发({ 类型: "按键", 键: e.key });
    };
    地址.onkeydown = (e) => { if (e.key === "Enter") { 发({ 类型: "打开", 网址: 地址.value }); 框.focus(); } };
    主.querySelectorAll("[data-动]").forEach((b) => { b.onclick = () => 发({ 类型: b.dataset.动 }); });
    主.querySelectorAll("[data-键]").forEach((b) => { b.onclick = () => 发({ 类型: "按键", 键: b.dataset.键 }); });
    const 打字 = 主.querySelector(".打字");
    const 发字 = () => { if (打字.value) { 发({ 类型: "输入", 文字: 打字.value }); 打字.value = ""; } };
    主.querySelector(".发字").onclick = 发字;
    打字.onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); 发字(); } };
  }

  function 关直播() { if (浏览ws) { 浏览ws.onclose = null; 浏览ws.close(); 浏览ws = null; } }

  /* ---------- 流程（阶段 4） ---------- */
  function 画流程() {
    $("工作主区").innerHTML = `<div class="主区"><h2>流程</h2><div class="空提示">阶段 4 开放：<br>你在浏览器里亲手操作一遍（点哪里、输入什么），<br>管家把它录下来变成一块积木，以后一句话就能重复执行。</div></div>`;
  }

  window.工作页 = { 收到消息, 刷新详情 };
  模块们.工作 = { 进入, 离开 };
})();
