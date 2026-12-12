"use strict";
/* 工作模块：
   左边 = 对话（和"对话"模块是同一个对话框，借过来用）/ 任务（列表 + 详情）/ 流程
   右边 = 浏览器：Electron 外壳里是真浏览器（多标签 + 截图，截图识别成文字后附进左边对话）；
          网页版 / 旧外壳里是后台 Edge 的实时画面 */
(() => {
  let 左页 = "对话", 任务们 = [], 选中任务 = null, 待建任务 = false;
  let 浏览ws = null, 停浏览器 = null;
  const 模块 = document.querySelector('.模块[data-模块="工作"]');
  const 对话中栏 = $("对话中栏");
  const 壳 = window.管家壳?.浏览器;

  function 借来对话() { if (对话中栏.parentElement !== $("工作对话槽")) $("工作对话槽").appendChild(对话中栏); }
  function 还回对话() { if (对话中栏.parentElement !== $("布局")) $("布局").insertBefore(对话中栏, $("右栏")); }

  document.querySelectorAll("#工作分页 button").forEach((b) => { b.onclick = () => 切左页(b.dataset.页); });

  function 切左页(名) {
    左页 = 名;
    document.querySelectorAll("#工作分页 button").forEach((x) => x.classList.toggle("当前", x.dataset.页 === 名));
    $("工作对话槽").hidden = 名 !== "对话";
    $("工作任务页").hidden = 名 !== "任务";
    $("工作流程页").hidden = 名 !== "流程";
    if (名 === "任务") 刷新任务().then(() => { 画任务列表(); if (选中任务) 画详情(选中任务); else 画新任务提示(); });
    if (名 === "流程") 画流程();
    if (名 === "对话") 文字框.focus();
  }

  async function 进入() {
    if (!人格们.length) await 加载人格();
    借来对话();
    await 刷新任务();
    // 当前对话正好是某个任务的，就接着做；否则开一个新任务
    const 对应 = 任务们.find((t) => t.对话id && t.对话id === 当前对话id);
    if (对应) 选中任务 = 对应.id;
    else 新任务(false);
    切左页(左页);
    画浏览器();
  }

  function 离开() { 关浏览器(); 还回对话(); }

  /* ---------- 左栏宽度：拖动中间那条竖线 ---------- */
  {
    const 宽 = Number(存.取("工作左宽"));
    if (宽 >= 300 && 宽 <= 900) 模块.style.setProperty("--工作左宽", 宽 + "px");
    $("工作拖把").onmousedown = (e) => {
      e.preventDefault();
      const 左 = 模块.getBoundingClientRect().left;
      $("工作拖把").classList.add("拖中");
      const 移 = (ev) => { const w = Math.min(900, Math.max(300, ev.clientX - 左)); 模块.style.setProperty("--工作左宽", w + "px"); 存.放("工作左宽", String(w)); };
      const 放 = () => { $("工作拖把").classList.remove("拖中"); removeEventListener("mousemove", 移); removeEventListener("mouseup", 放); };
      addEventListener("mousemove", 移); addEventListener("mouseup", 放);
    };
  }

  /* ---------- 任务 ---------- */
  async function 刷新任务() { 任务们 = (await 请求("GET", "/api/tasks")).任务.filter((t) => t.存在); }

  function 画任务列表() {
    const 区 = $("任务列表");
    区.innerHTML = '<button type="button" class="新对话按钮 新任务钮">＋ 新任务</button><div class="分组">最近的任务</div>';
    区.querySelector(".新任务钮").onclick = () => 新任务();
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

  /* 新任务：开一个新对话，第一句话发出后自动建任务文件夹 */
  function 新任务(切到对话 = true) {
    选中任务 = null; 待建任务 = true;
    新对话();
    // 工作默认交给"全能"的人格（勾了全部积木的，一般是管家）；主人可以在上方改
    const 全能 = 人格们.find((p) => p.积木.includes("*")) || 人格们[0];
    if (全能) 选人格(全能.id);
    if (切到对话) 切左页("对话");
  }

  function 画新任务提示() {
    const 例子们 = [
      "把右边这页的商品价格整理成表格",
      "搜索三款 8GB 显存的游戏本，把型号、价格、显卡整理成 Excel",
      "把工作区里最新的 Markdown 文件翻译成英文",
      "打开 https://github.com/login ，我要登录",
    ];
    $("工作详情").innerHTML = `
      <div class="题">新任务</div>
      <p class="弱" style="line-height:1.7">在「对话」里说要做什么，管家会自动建一个任务文件夹，截图和产出的文件都放在里面。</p>
      <h3>试试这些</h3>
      ${例子们.map((e) => `<button type="button" class="例子">${转义(e)}</button>`).join("")}
      <h3>小贴士</h3>
      <p class="弱" style="line-height:1.7">· 在右边浏览器里翻到想要的地方，点「📷 截图」（Ctrl+Alt+S），截图会识别成文字附到对话里<br>
      · 标着「管家」的标签是管家在用的；右键别的标签可以让管家改用它<br>· 做完的文件也会出现在「作品」里</p>`;
    $("工作详情").querySelectorAll(".例子").forEach((b) => {
      b.onclick = () => { 切左页("对话"); 文字框.value = b.textContent; 调整高度(); 文字框.focus(); };
    });
  }

  /* 第一句话发出、对话建好后，马上给它建任务文件夹（由 app.js 调用） */
  async function 收到消息(对话id, 文字) {
    if (当前模块 !== "工作" || !待建任务) return;
    待建任务 = false;
    const 名字 = (文字 || "新任务")
      .replace(/https?:\/\/(?:www\.)?([^/\s]+)\S*/g, "$1")   // 网址只留域名
      .split(/[，,。；;！!？?\n]/)[0].replace(/^新任务「(.+?)」.*/, "$1").trim().slice(0, 20) || "新任务";
    const t = await 请求("POST", "/api/tasks", { 名字, 对话id });
    选中任务 = t.id;
    await 刷新任务();
    if (左页 === "任务") { 画任务列表(); 画详情(t.id); }
  }

  async function 刷新详情() {
    if (当前模块 !== "工作" || 左页 !== "任务") return;
    await 刷新任务(); 画任务列表();
    if (选中任务) 画详情(选中任务);
  }

  async function 画详情(任务id) {
    let t;
    try { t = await 请求("GET", `/api/tasks/${任务id}`); } catch { return; }
    if (任务id !== 选中任务) return;
    const p = 人格(t.人格id);
    const 区 = $("工作详情");
    区.innerHTML = `
      <div class="题"><span class="色点" style="background:${转义(p?.颜色 || "var(--更弱)")}"></span><span class="名"></span></div>
      <div class="弱 信息" style="margin-top:4px"></div>
      <div class="按钮行"><button type="button" class="钮 小 回对话">回到对话</button><button type="button" class="钮 小 开夹">打开文件夹</button></div>
      <h3>产出的文件（${t.文件.length}）</h3><div class="任务文件"></div>
      <h3>步骤（${t.步骤.length}）</h3><div class="时间线"></div>`;
    区.querySelector(".名").textContent = t.名字;
    区.querySelector(".信息").textContent = `负责：${p?.名字 || "外部 agent"}`;
    区.querySelector(".开夹").onclick = () => 打开文件(t.文件夹);
    区.querySelector(".回对话").onclick = () => 切左页("对话");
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

  /* ---------- 流程（下一步做） ---------- */
  function 画流程() {
    $("工作流程页").innerHTML = `<div class="题" style="font-weight:600;margin-bottom:8px">流程</div>
      <div class="流程占位">下一步做：把积木排成一串变成流程，比如<br>「截这一屏 → 识别文字 → 整理成表格」。<br>
      勾上「快捷按钮」的流程会出现在对话框下面，点一下按顺序跑完。</div>`;
  }

  /* ---------- 右边：浏览器 ---------- */
  function 画浏览器() { if (壳) 画真浏览器(); else 画直播(); }

  function 关浏览器() {
    if (停浏览器) { 停浏览器(); 停浏览器 = null; }
    if (浏览ws) { 浏览ws.onclose = null; 浏览ws.close(); 浏览ws = null; }
  }

  function 画真浏览器() {
    关浏览器();
    const 主 = $("工作主区");
    主.innerHTML = `
      <div class="真浏览器">
        <div class="标签栏"></div>
        <div class="浏览器工具">
          <button type="button" class="圆钮" data-动="后退" title="后退">←</button>
          <button type="button" class="圆钮" data-动="前进" title="前进">→</button>
          <button type="button" class="圆钮" data-动="刷新" title="刷新">↻</button>
          <input class="地址" placeholder="输入网址或搜索词，回车打开" spellcheck="false">
          <div class="截图组">
            <button type="button" class="截图钮" title="截当前这一屏，识别成文字附到左边对话（Ctrl+Alt+S）">📷 截图</button>
            <button type="button" class="截图箭" title="更多截图方式">▾</button>
            <div class="截图菜单" hidden>
              <button type="button" data-截="这一屏">▭ 截这一屏<span class="键">Ctrl+Alt+S</span></button>
              <button type="button" data-截="整页">⇣ 截整页（长网页一次截完）</button>
              <button type="button" data-截="框选">⌗ 框选一块区域<span class="键">Ctrl+Alt+A</span></button>
              <button type="button" data-截="切商品">✂ 切商品（按商品切成小图 + 汇总表）</button>
            </div>
          </div>
        </div>
        <div class="浏览器区"><div class="闪"></div></div>
      </div>`;
    const 栏 = 主.querySelector(".标签栏"), 地址 = 主.querySelector(".地址"), 区 = 主.querySelector(".浏览器区");
    const 菜单 = 主.querySelector(".截图菜单"), 截图钮 = 主.querySelector(".截图钮");
    let 信息 = { 标签: [], 当前: 0, 管家: 0 }, 框选中 = false;

    /* 标签栏 */
    const 画标签 = (新) => {
      信息 = 新 || 信息;
      栏.innerHTML = "";
      for (const t of 信息.标签) {
        const 签 = document.createElement("div");
        签.className = "标签" + (t.id === 信息.当前 ? " 当前" : "");
        const 名 = t.标题 && t.标题 !== t.网址 ? t.标题 : (t.网址 === "about:blank" || !t.网址 ? "新标签页" : t.网址.replace(/^https?:\/\//, ""));
        签.title = `${名}\n${t.网址}` + (t.id === 信息.管家 ? "\n（管家在用这个标签）" : "\n右键：让管家用这个标签");
        签.innerHTML = (t.加载中 ? '<span class="转圈 图标"></span>' : t.图标 ? '<img class="图标" alt="">' : '<span class="图标"></span>')
          + '<span class="名"></span>' + (t.id === 信息.管家 ? '<span class="管家标">管家</span>' : "")
          + '<button type="button" class="关" title="关闭标签">×</button>';
        if (t.图标 && !t.加载中) { const 图 = 签.querySelector("img"); 图.src = t.图标; 图.onerror = () => 图.replaceWith(Object.assign(document.createElement("span"), { className: "图标" })); }
        签.querySelector(".名").textContent = 名;
        签.onclick = (e) => { if (e.target.closest(".关")) 壳.关标签(t.id); else 壳.切标签(t.id); };
        签.onauxclick = (e) => { if (e.button === 1) 壳.关标签(t.id); };  // 中键关闭
        签.oncontextmenu = (e) => { e.preventDefault(); if (t.id !== 信息.管家 && confirm(`让管家改用这个标签？\n\n${名}`)) 壳.设管家(t.id); };
        栏.appendChild(签);
      }
      栏.insertAdjacentHTML("beforeend", '<button type="button" class="栏钮 新" title="新标签页">＋</button>');
      栏.querySelector(".新").onclick = () => { 壳.新标签(); setTimeout(() => 地址.focus(), 100); };
      const 当前 = 信息.标签.find((t) => t.id === 信息.当前);
      if (当前 && document.activeElement !== 地址) 地址.value = 当前.网址 === "about:blank" ? "" : 当前.网址;
      主.querySelector('[data-动="后退"]').disabled = !当前?.能后退;
      主.querySelector('[data-动="前进"]').disabled = !当前?.能前进;
    };

    /* 把当前标签摆到 .浏览器区 上：大小变了马上摆，位置变了（拖左栏、窗口变化）靠定时检查 */
    let 上次 = "";
    const 摆 = () => {
      if (框选中) return;
      const r = 区.getBoundingClientRect();
      const 位 = r.width > 2 && r.height > 2 ? { x: r.left, y: r.top, width: r.width, height: r.height } : null;
      const 键 = JSON.stringify(位);
      if (键 !== 上次) { 上次 = 键; 壳.位置(位); }
    };
    const 观察 = new ResizeObserver(摆);
    观察.observe(区);
    addEventListener("resize", 摆);
    const 定时 = setInterval(摆, 300);
    const 退标签 = 壳.收标签(画标签);
    const 退快捷 = 壳.收快捷键((方式) => 截(方式));
    const 关菜单 = () => { 菜单.hidden = true; };
    document.addEventListener("click", 关菜单);
    const 按键 = (e) => {
      if (!e.ctrlKey || !e.altKey) return;
      const 键 = e.key.toLowerCase();
      if (键 === "s") { e.preventDefault(); 截("这一屏"); }
      if (键 === "a") { e.preventDefault(); 截("框选"); }
    };
    document.addEventListener("keydown", 按键);
    停浏览器 = () => {
      观察.disconnect(); removeEventListener("resize", 摆); clearInterval(定时); 退标签(); 退快捷();
      document.removeEventListener("click", 关菜单); document.removeEventListener("keydown", 按键);
      壳.位置(null);
    };
    requestAnimationFrame(摆);
    壳.标签们().then(画标签);

    地址.onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) { 壳.动作({ 类型: "打开", 网址: 地址.value }); 地址.blur(); } };
    主.querySelectorAll("[data-动]").forEach((b) => { b.onclick = () => 壳.动作({ 类型: b.dataset.动 }); });

    /* 截图 */
    截图钮.onclick = () => 截("这一屏");
    主.querySelector(".截图箭").onclick = (e) => { e.stopPropagation(); 菜单.hidden = !菜单.hidden; };
    菜单.querySelectorAll("[data-截]").forEach((b) => { b.onclick = (e) => { e.stopPropagation(); 菜单.hidden = true; 截(b.dataset.截); }; });

    async function 截(方式) {
      if (截图钮.disabled || 框选中) return;
      if (方式 === "切商品") return 切商品();
      截图钮.disabled = true;
      try {
        const 结果 = await 壳.截图(方式 === "框选" ? "这一屏" : 方式);
        if (结果.段们) 结果.图 = await 拼整页(结果);
        if (方式 === "框选") {
          结果.图 = await 框选(结果.图);
          if (!结果.图) return;
        }
        const 闪 = 区.querySelector(".闪"); 闪.classList.remove("动"); void 闪.offsetWidth; 闪.classList.add("动");
        await 交给对话(结果, 方式);
      } catch (错误) {
        alert("截图失败：" + (错误.message || 错误));
      } finally {
        截图钮.disabled = false;
      }
    }

    /* 切商品：外壳从网页结构里找出商品卡片 + 截整页 → 预览里确认（点框可以去掉）→ 后台切成小图、写汇总表 → 汇总表附进对话 */
    async function 切商品() {
      截图钮.disabled = true;
      const 原字 = 截图钮.textContent;
      截图钮.textContent = "找商品中…";
      try {
        const 结果 = await 壳.找商品();
        结果.图 = await 拼整页(结果);
        if (!结果.卡片们.length) {
          alert("这一页没找到商品卡片（要同时有商品图和价格）。\n如果是普通图片，可以截下来后跟管家说「切商品图」。");
          return;
        }
        截图钮.textContent = 原字;
        const 选中 = await 预览商品(结果);
        if (!选中?.length) return;
        截图钮.textContent = "切图中…";
        if (左页 !== "对话") 切左页("对话");
        const 项 = 附上作品(null, `切商品 · ${选中.length} 个`, { 缩略: await 缩略图(结果.图), 识别中: true });
        try {
          const 回 = await 请求("POST", "/api/products", { 段们: 结果.段们.map((段) => 段.图), 页宽: 结果.页宽, 卡片们: 选中, 网址: 结果.网址, 标题: 结果.标题, 对话id: 当前对话id });
          Object.assign(项, { 路径: 回.汇总, 名字: 回.名字, 识别中: false, 说明: `${回.个数} 个商品` });
        } catch (错误) {
          附带作品.splice(附带作品.indexOf(项), 1);
          alert("切商品失败：" + 错误.message);
        }
        画附带作品();
        文字框.focus();
      } catch (错误) {
        alert("切商品失败：" + (错误.message || 错误));
      } finally {
        截图钮.textContent = 原字;
        截图钮.disabled = false;
      }
    }

    /* 预览：整页截图铺在浏览器位置上（真浏览器暂时藏起来），每个找到的商品画一个框，点框去掉 / 选回 */
    function 预览商品(结果) {
      return new Promise((完成) => {
        框选中 = true; 上次 = ""; 壳.位置(null);
        const 层 = document.createElement("div");
        层.className = "商品预览";
        层.innerHTML = `<div class="预览头"><span class="数"></span><span class="弱">点框可以去掉 / 选回</span>
          <button type="button" class="钮 小 取消">取消</button><button type="button" class="钮 小 主 好">切成小图</button></div>
          <div class="预览滚"><div class="预览纸"><img alt=""></div></div>`;
        区.appendChild(层);
        const 纸 = 层.querySelector(".预览纸"), 图 = 层.querySelector("img"), 数 = 层.querySelector(".数"), 好 = 层.querySelector(".好");
        const 去掉 = new Set();
        const 更新 = () => { const n = 结果.卡片们.length - 去掉.size; 数.textContent = `找到 ${结果.卡片们.length} 个商品，选中 ${n} 个`; 好.disabled = !n; };
        图.onload = () => {
          const 比 = 图.clientWidth / 结果.页宽;
          结果.卡片们.forEach((k, i) => {
            const 框 = document.createElement("div");
            框.className = "商品框";
            Object.assign(框.style, { left: k.x * 比 + "px", top: k.页y * 比 + "px", width: k.w * 比 + "px", height: k.h * 比 + "px" });
            框.innerHTML = `<span class="号"></span>`;
            框.querySelector(".号").textContent = `${i + 1} ${k.价格 || ""}`;
            框.title = `${k.名字}\n${k.价格 || ""}`;
            框.onclick = () => { 去掉.has(i) ? 去掉.delete(i) : 去掉.add(i); 框.classList.toggle("去掉", 去掉.has(i)); 更新(); };
            纸.appendChild(框);
          });
          // 滚到第一个商品附近
          层.querySelector(".预览滚").scrollTop = Math.max(0, 结果.卡片们[0].页y * 比 - 40);
        };
        图.src = 结果.图;
        更新();
        const 结束 = (选中) => { 层.remove(); document.removeEventListener("keydown", 退出键); 框选中 = false; 摆(); 完成(选中); };
        const 退出键 = (e) => { if (e.key === "Escape") 结束(null); };
        document.addEventListener("keydown", 退出键);
        层.querySelector(".取消").onclick = () => 结束(null);
        好.onclick = () => 结束(结果.卡片们.filter((_, i) => !去掉.has(i)));
      });
    }

    /* 框选：先把这一屏的截图铺在浏览器位置上（真浏览器暂时藏起来），拖出一个框，裁下来 */
    function 框选(图网址) {
      return new Promise((完成) => {
        框选中 = true; 上次 = ""; 壳.位置(null);
        const 层 = document.createElement("div");
        层.className = "框选层";
        层.innerHTML = `<img alt=""><div class="提示">拖动鼠标框出要截的区域，Esc 取消</div>`;
        const 图 = 层.querySelector("img"); 图.src = 图网址;
        区.appendChild(层);
        let 起 = null, 框 = null;
        const 结束 = (结果) => { 层.remove(); document.removeEventListener("keydown", 退出键); 框选中 = false; 摆(); 完成(结果); };
        const 退出键 = (e) => { if (e.key === "Escape") 结束(null); };
        document.addEventListener("keydown", 退出键);
        层.onmousedown = (e) => {
          const r = 层.getBoundingClientRect(); 起 = { x: e.clientX - r.left, y: e.clientY - r.top };
          框 = document.createElement("div"); 框.className = "框"; 层.appendChild(框);
        };
        层.onmousemove = (e) => {
          if (!起) return;
          const r = 层.getBoundingClientRect(), x = Math.max(0, Math.min(r.width, e.clientX - r.left)), y = Math.max(0, Math.min(r.height, e.clientY - r.top));
          Object.assign(框.style, { left: Math.min(x, 起.x) + "px", top: Math.min(y, 起.y) + "px", width: Math.abs(x - 起.x) + "px", height: Math.abs(y - 起.y) + "px" });
        };
        层.onmouseup = () => {
          if (!框 || 框.offsetWidth < 8 || 框.offsetHeight < 8) return 结束(null);
          const 比 = 图.naturalWidth / 层.clientWidth, 比高 = 图.naturalHeight / 层.clientHeight;
          const 画布 = document.createElement("canvas");
          画布.width = Math.round(框.offsetWidth * 比); 画布.height = Math.round(框.offsetHeight * 比高);
          画布.getContext("2d").drawImage(图, 框.offsetLeft * 比, 框.offsetTop * 比高, 画布.width, 画布.height, 0, 0, 画布.width, 画布.height);
          结束(画布.toDataURL("image/png"));
        };
      });
    }
  }

  /* 截图 → 附进左边对话：先放一个「识别文字…」的附件，后台存图、识别、写成文字文档，回来后换成文档 */
  async function 交给对话(结果, 方式) {
    if (左页 !== "对话") 切左页("对话");
    const 项 = 附上作品(null, `截图 · ${方式}`, { 缩略: await 缩略图(结果.图), 识别中: true });
    try {
      const 回 = await 请求("POST", "/api/screenshot", { 图: 结果.图, 网址: 结果.网址, 标题: 结果.标题, 方式, 对话id: 当前对话id });
      Object.assign(项, { 路径: 回.文档, 名字: 回.名字, 识别中: false, 说明: 回.字数 ? `${回.字数} 字` : "没识别到字" });
    } catch (错误) {
      附带作品.splice(附带作品.indexOf(项), 1);
      alert("截图保存或识别失败：" + 错误.message);
    }
    画附带作品();
    文字框.focus();
  }

  /* 外壳把整页截图分段截回来（{段们:[{图, y, 高}], 页宽, 页高}），这里拼成一张 JPEG */
  async function 拼整页({ 段们, 页宽, 页高 }) {
    if (段们.length === 1) return 段们[0].图;
    const 图们 = await Promise.all(段们.map((段) => new Promise((好, 坏) => {
      const 图 = new Image(); 图.onload = () => 好(图); 图.onerror = 坏; 图.src = 段.图;
    })));
    const 比 = 图们[0].naturalWidth / 页宽;
    const 画布 = Object.assign(document.createElement("canvas"), { width: 图们[0].naturalWidth, height: Math.round(页高 * 比) });
    const 笔 = 画布.getContext("2d");
    图们.forEach((图, i) => 笔.drawImage(图, 0, Math.round(段们[i].y * 比)));
    return 画布.toDataURL("image/jpeg", 0.9);
  }

  function 缩略图(图网址) {
    return new Promise((完成) => {
      const 图 = new Image();
      图.onload = () => {
        const 宽 = 120, 高 = Math.min(80, Math.round(图.naturalHeight * 宽 / 图.naturalWidth));
        const 画布 = Object.assign(document.createElement("canvas"), { width: 宽, height: 高 });
        画布.getContext("2d").drawImage(图, 0, 0, 图.naturalWidth, 高 * 图.naturalWidth / 宽, 0, 0, 宽, 高);
        完成(画布.toDataURL("image/jpeg", 0.8));
      };
      图.onerror = () => 完成("");
      图.src = 图网址;
    });
  }

  /* ---------- 网页版 / 旧外壳：后台 Edge 的实时画面 ---------- */
  function 画直播() {
    关浏览器();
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
        <div class="弱">这是管家专用 Edge 的实时画面。用桌面版（Electron 外壳）可以直接在真浏览器里操作、开多个标签、截图。</div>
      </div>`;
    const 图 = 主.querySelector(".画面"), 框 = 主.querySelector(".画面框"), 地址 = 主.querySelector(".地址"), 状态 = 主.querySelector(".浏览状态");
    const 发 = (动作) => { if (浏览ws?.readyState === 1) 浏览ws.send(JSON.stringify(动作)); };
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

  window.工作页 = { 收到消息, 刷新详情 };
  模块们.工作 = { 进入, 离开 };
})();
