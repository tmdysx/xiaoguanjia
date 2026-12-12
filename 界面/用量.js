"use strict";
/* 用量模块：一整年的 token 热力图（像 GitHub 的贡献图）+ 按月汇总 + 日 / 月 / 年 明细 */
(() => {
  let 范围 = "过去一年";   // 热力图显示的范围：过去一年 或 某一年
  let 选中日 = null;       // 明细看的是哪天（月、年 明细就看这天所在的月、年）
  let 粒度 = "日";         // 日 / 月 / 年
  let 总览 = null;
  let 显示全部调用 = false;

  const 主 = () => $("用量主区");
  const 补零 = (n) => String(n).padStart(2, "0");
  const 键 = (d) => `${d.getFullYear()}-${补零(d.getMonth() + 1)}-${补零(d.getDate())}`;
  const 解析 = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d || 1); };
  const 加天 = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const 周 = "日一二三四五六";
  const 数 = (n) => (n >= 1e4 ? `${(n / 1e4).toFixed(1).replace(/\.0$/, "")} 万` : Math.round(n || 0).toLocaleString());
  const 合 = (v) => (v ? v.输入 + v.输出 : 0);
  const 空 = { 输入: 0, 输出: 0, 次数: 0 };

  async function 刷新() {
    总览 = await 请求("GET", `/api/usage?范围=${encodeURIComponent(范围)}`);
    选中日 = 选中日 || 总览.今天;
    画左栏();
    画主区();
    await 画明细();
  }

  function 看(日, 新粒度) {
    选中日 = 日; 粒度 = 新粒度; 显示全部调用 = false;
    // 看某一年的明细时，热力图也切到那一年（今年除外，保留"过去一年"）
    if (新粒度 === "年" && 日.slice(0, 4) !== 总览.今天.slice(0, 4) && 范围 !== 日.slice(0, 4)) { 范围 = 日.slice(0, 4); 刷新(); return; }
    画主区();
    画明细();
  }

  /* ---------- 左栏：合计 + 按年 ---------- */
  function 画左栏() {
    const 区 = $("用量概览");
    const 今 = 总览.今天;
    const 行 = (名, v, 点) => `<div class="用量概览行${点 ? " 可点" : ""}"${点 ? ` data-看="${点}"` : ""}>
      <div class="名">${名}</div><div class="大">${数(合(v))}</div>
      <div class="弱">输入 ${数(v.输入)} · 输出 ${数(v.输出)} · ${v.次数} 次</div></div>`;
    const 年们 = Object.keys(总览.每年).sort().reverse();
    区.innerHTML = 行("今天", 总览.概览.今天, `日|${今}`) + 行("近 7 天", 总览.概览.近7天)
      + 行("本月", 总览.概览.本月, `月|${今}`) + 行("今年", 总览.概览.今年, `年|${今}`) + 行("全部", 总览.概览.全部)
      + (年们.length ? `<div class="分组">按年</div>` + 年们.map((y) => `<div class="条目 用量年行" data-看="年|${y}-01-01">
          <span class="名">${y} 年</span><span class="弱">${数(合(总览.每年[y]))}</span></div>`).join("") : "");
    区.onclick = (e) => {
      const t = e.target.closest("[data-看]");
      if (!t) return;
      const [g, d] = t.dataset.看.split("|");
      看(g === "年" && d.slice(0, 4) === 今.slice(0, 4) ? 今 : d, g);
    };
  }

  /* ---------- 主区：热力图 + 按月 ---------- */
  function 画主区() {
    const 开始 = 解析(总览.开始), 结束 = 解析(总览.结束), 今天 = 解析(总览.今天);
    const 有数 = Object.values(总览.每天).map(合).filter(Boolean).sort((a, b) => a - b);
    const 分位 = (p) => 有数[Math.min(有数.length - 1, Math.floor(有数.length * p))];
    const 档 = [分位(0.25), 分位(0.5), 分位(0.75)];
    const 级 = (t) => (!t ? 0 : t <= 档[0] ? 1 : t <= 档[1] ? 2 : t <= 档[2] ? 3 : 4);
    const 选中月 = 选中日.slice(0, 7);

    let 格子 = "", 月份 = "", 列 = 0, 上个月 = -1;
    for (let d = 加天(开始, -开始.getDay()); d <= 结束 || d.getDay() !== 0; d = 加天(d, 1)) {
      if (d.getDay() === 0) {
        const 本列首日 = d < 开始 ? 开始 : d;
        if (本列首日.getMonth() !== 上个月 && (本列首日.getDate() <= 7 || 列 === 0)) {
          月份 += `<span style="grid-column:${列 + 1}">${本列首日.getMonth() + 1}月</span>`;
          上个月 = 本列首日.getMonth();
        }
        列++;
      }
      const k = 键(d), v = 总览.每天[k];
      if (d < 开始 || d > 结束 || d > 今天) { 格子 += '<i class="空"></i>'; continue; }
      const 提示 = `${d.getMonth() + 1}月${d.getDate()}日 周${周[d.getDay()]}：` + (v ? `${数(合(v))} token（输入 ${数(v.输入)}，输出 ${数(v.输出)}），调用 ${v.次数} 次` : "没有用量");
      const 选 = 粒度 === "日" ? k === 选中日 : 粒度 === "月" && k.startsWith(选中月);
      格子 += `<i data-k="${k}" class="级${级(合(v))}${选 ? (粒度 === "日" ? " 选中" : " 同月") : ""}" title="${提示}"></i>`;
    }

    // 按月：范围里的每个月一根柱子
    const 月们 = [];
    for (let d = new Date(开始.getFullYear(), 开始.getMonth(), 1); d <= 结束 && d <= 今天; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) {
      月们.push(`${d.getFullYear()}-${补零(d.getMonth() + 1)}`);
    }
    const 月最大 = Math.max(1, ...月们.map((m) => 合(总览.每月[m])));
    const 月柱 = 月们.map((m) => {
      const v = 总览.每月[m] || 空;
      const 选 = 粒度 === "月" && m === 选中月;
      return `<button type="button" class="月柱${选 ? " 选中" : ""}" data-月="${m}" title="${m.slice(0, 4)}年${Number(m.slice(5))}月：${数(合(v))} token（输入 ${数(v.输入)}，输出 ${数(v.输出)}），调用 ${v.次数} 次">
        <span class="值">${合(v) ? 数(合(v)) : ""}</span>
        <span class="柱身"><i class="出" style="height:${v.输出 / 月最大 * 100}%"></i><i class="入" style="height:${v.输入 / 月最大 * 100}%"></i></span>
        <span class="月名">${Number(m.slice(5))}月</span><span class="年名">${Number(m.slice(5)) === 1 || m === 月们[0] ? `${m.slice(0, 4)}` : ""}</span></button>`;
    }).join("");

    const 天数 = Object.keys(总览.每天).length;
    const 年份钮 = [["过去一年", "过去一年"], ...总览.年份.map((y) => [String(y), String(y)])]
      .map(([k, 名]) => `<button type="button" class="年份钮${k === 范围 ? " 当前" : ""}" data-范围="${k}">${名}</button>`).join("");

    主().innerHTML = `
      <div class="主区 用量页">
        <div class="用量上">
          <div class="用量图区">
            <h2>${数(合(总览.合计))} token <span class="弱">${范围 === "过去一年" ? "在过去一年里" : `在 ${范围} 年`} · 用了 ${天数} 天 · 调用模型 ${总览.合计.次数} 次</span></h2>
            <div class="热力卡">
              <div class="热力滚动"><div class="热力" style="--列:${列}">
                <div class="月份">${月份}</div>
                <div class="星期"><span></span><span>一</span><span></span><span>三</span><span></span><span>五</span><span></span></div>
                <div class="格子">${格子}</div>
              </div></div>
              <div class="热力底"><span class="弱">按 输入 + 输出 着色，点一天看明细</span>
                <span class="图例">更少 <i class="级0"></i><i class="级1"></i><i class="级2"></i><i class="级3"></i><i class="级4"></i> 更多</span></div>
            </div>
            <div class="用量小标题">按月 <span class="弱">点一个月看明细</span>
              ${范围 !== "过去一年" ? `<a class="弱 链接" data-看全年>看 ${范围} 全年</a>` : ""}
              <span class="图例"><i class="入"></i> 输入 <i class="出"></i> 输出</span></div>
            <div class="月柱组">${月柱}</div>
          </div>
          <div class="年份列">${年份钮}</div>
        </div>
        <div id="用量明细"></div>
      </div>`;
    const 页 = 主().querySelector(".用量页");
    页.querySelector(".格子").onclick = (e) => { const k = e.target.dataset?.k; if (k) 看(k, "日"); };
    页.querySelector(".月柱组").onclick = (e) => {
      const m = e.target.closest("[data-月]")?.dataset.月;
      if (!m) return;
      // 当月就停在今天，别的月份从 1 号看起
      看(m === 总览.今天.slice(0, 7) ? 总览.今天 : `${m}-01`, "月");
    };
    页.querySelector(".年份列").onclick = (e) => {
      const r = e.target.dataset?.范围;
      if (r && r !== 范围) { 范围 = r; 刷新(); }
    };
    页.querySelector("[data-看全年]")?.addEventListener("click", () => 看(范围 === 总览.今天.slice(0, 4) ? 总览.今天 : `${范围}-01-01`, "年"));
    调格子大小();
  }

  // 格子跟着窗口变大变小（8～16 像素；窗口太窄时热力图可以左右滑）
  function 调格子大小() {
    const 图 = 主()?.querySelector(".热力");
    if (!图) return;
    const 列 = Number(图.style.getPropertyValue("--列")) || 53;
    const 宽 = 图.parentElement.clientWidth - 28 - 30;
    图.style.setProperty("--格", `${Math.max(8, Math.min(16, Math.floor(宽 / 列) - 3))}px`);
    图.parentElement.scrollLeft = 图.parentElement.scrollWidth;  // 先看到最近的日子
  }
  window.addEventListener("resize", () => { if (当前模块 === "用量") 调格子大小(); });

  function 横条(列表) {
    const 最大 = Math.max(1, ...列表.map(合));
    return 列表.map((r) => `<div class="用量横条"><span class="名" title="${转义(r.名)}">${r.色 ? `<span class="色点" style="background:${转义(r.色)}"></span>` : ""}${转义(r.名)}</span>
      <div class="横轨"><i class="入" style="width:${r.输入 / 最大 * 100}%"></i><i class="出" style="width:${r.输出 / 最大 * 100}%"></i></div>
      <span class="数">${数(合(r))}<small> · ${r.次数} 次</small></span></div>`).join("") || '<div class="弱">—</div>';
  }

  /* ---------- 明细：日（按小时）/ 月（按天）/ 年（按月） ---------- */
  async function 画明细() {
    const 区 = $("用量明细");
    if (!区) return;
    const 日 = 选中日, 当前粒度 = 粒度;
    const r = await 请求("GET", `/api/usage/detail?日=${日}&粒度=${当前粒度}`);
    if (日 !== 选中日 || 当前粒度 !== 粒度) return;  // 点得太快，只画最后一次
    const d = 解析(日);
    const 年 = d.getFullYear(), 月 = d.getMonth() + 1;
    const 名称 = 当前粒度 === "日" ? `${年}年${月}月${d.getDate()}日 周${周[d.getDay()]}` : 当前粒度 === "月" ? `${年}年${月}月` : `${年}年`;
    const 是今 = 当前粒度 === "日" ? 日 === 总览.今天 : 当前粒度 === "月" ? 日.slice(0, 7) === 总览.今天.slice(0, 7) : 日.slice(0, 4) === 总览.今天.slice(0, 4);
    const 头 = `<div class="用量日头"><h3>${名称}</h3>
      <div class="粒度钮">${["日", "月", "年"].map((g) => `<button type="button" data-粒度="${g}" class="${g === 当前粒度 ? "当前" : ""}">${g}</button>`).join("")}</div>
      ${是今 ? `<span class="弱">${{ 日: "今天", 月: "本月", 年: "今年" }[当前粒度]}</span>` : '<a class="弱 链接" data-去今天>回到今天</a>'}</div>`;

    if (!r.合计.次数) {
      区.innerHTML = 头 + `<div class="空提示">这${{ 日: "天", 月: "个月", 年: "年" }[当前粒度]}没有调用过模型。</div>`;
    } else {
      // 分段：日 → 0～23 点；月 → 1 号到月底；年 → 1～12 月
      let 段们;
      if (当前粒度 === "日") 段们 = Array.from({ length: 24 }, (_, h) => ({ 键: 补零(h), 名: `${h} 点`, 轴: h }));
      else if (当前粒度 === "月") 段们 = Array.from({ length: new Date(年, 月, 0).getDate() }, (_, i) => ({ 键: `${年}-${补零(月)}-${补零(i + 1)}`, 名: `${月}月${i + 1}日`, 轴: i + 1, 可点: "日" }));
      else 段们 = Array.from({ length: 12 }, (_, i) => ({ 键: `${年}-${补零(i + 1)}`, 名: `${i + 1}月`, 轴: `${i + 1}月`, 可点: "月" }));
      const 段最大 = Math.max(1, ...段们.map((s) => 合(r.分段[s.键])));
      const 轴 = 当前粒度 === "日" ? [0, 6, 12, 18, 23] : 当前粒度 === "月" ? [1, 8, 15, 22, 段们.length] : null;
      const 天数 = r.合计.天数 || 1;

      const 卡 = [["输入", 数(r.合计.输入)], ["输出", 数(r.合计.输出)], ["调用模型", `${r.合计.次数} 次`],
        ["平均速度", `${r.合计.速度 ?? "—"}<small> token/秒</small>`]];
      if (当前粒度 !== "日") 卡.push(["用了", `${r.合计.天数} 天<small> · 日均 ${数(合(r.合计) / 天数)}</small>`]);

      let 底部 = "";
      if (当前粒度 === "日") {
        const 调用们 = 显示全部调用 ? r.调用 : r.调用.slice(0, 30);
        const 时分 = (t) => { const x = new Date(t * 1000); return `${补零(x.getHours())}:${补零(x.getMinutes())}`; };
        底部 = `<div class="用量小标题">每次调用 <span class="弱">${调用们.length} / ${r.调用.length} 条</span></div>
          <div class="调用表">
            <div class="调用行 表头"><span>时间</span><span>来源</span><span>人格</span><span>对话</span><span class="数">输入</span><span class="数">输出</span></div>
            ${调用们.map((c) => `<div class="调用行"><span>${时分(c.时间)}</span><span>${转义(c.来源)}</span><span>${转义(c.人格 || "—")}</span>
              <span class="对话名">${c.对话id ? `<a class="链接" data-对话="${c.对话id}" title="打开这个对话">${转义(c.对话标题 || "对话")}</a>` : "—"}</span>
              <span class="数">${c.输入.toLocaleString()}</span><span class="数">${c.输出.toLocaleString()}</span></div>`).join("")}
          </div>
          ${r.调用.length > 调用们.length ? '<button type="button" class="钮 小" data-全部>显示全部</button>' : ""}`;
      } else {
        // 用得最多的几天 / 几个月
        const 排行 = 段们.filter((s) => 合(r.分段[s.键])).sort((a, b) => 合(r.分段[b.键]) - 合(r.分段[a.键])).slice(0, 10);
        底部 = `<div class="用量小标题">用得最多的${当前粒度 === "月" ? "几天" : "几个月"}</div>
          <div class="调用表">${排行.map((s, i) => { const v = r.分段[s.键]; return `<div class="排行行" data-段="${s.键}" data-可点="${s.可点}">
            <span class="弱">${i + 1}</span><span class="链接">${s.名}${s.可点 === "日" ? ` 周${周[解析(s.键).getDay()]}` : ""}</span>
            <span class="数">输入 ${数(v.输入)}</span><span class="数">输出 ${数(v.输出)}</span><span class="数">${v.次数} 次</span><span class="数"><b>${数(合(v))}</b></span></div>`; }).join("")}</div>`;
      }

      区.innerHTML = 头 + `
        <div class="用量卡组">${卡.map(([名, 值]) => `<div class="用量卡"><span>${名}</span><b>${值}</b></div>`).join("")}</div>
        <div class="用量小标题"><span>${{ 日: "按小时", 月: "按天", 年: "按月" }[当前粒度]}</span>${当前粒度 !== "日" ? '<span class="弱">点柱子看明细</span>' : ""}
          <span class="图例"><i class="入"></i> 输入 <i class="出"></i> 输出</span></div>
        <div class="小时图${当前粒度 !== "日" ? " 可点" : ""}">${段们.map((s) => { const v = r.分段[s.键] || 空; return `<div class="柱" data-段="${s.键}" data-可点="${s.可点 || ""}" title="${s.名}：${数(合(v))} token（输入 ${数(v.输入)}，输出 ${数(v.输出)}），${v.次数} 次">
          <i class="出" style="height:${v.输出 / 段最大 * 100}%"></i><i class="入" style="height:${v.输入 / 段最大 * 100}%"></i></div>`; }).join("")}</div>
        <div class="小时轴${轴 ? "" : " 满"}">${(轴 || 段们.map((s) => s.轴)).map((x) => `<span>${x}</span>`).join("")}</div>
        <div class="用量两列">
          <div><div class="用量小标题">按来源</div>${横条(r.按来源.map((x) => ({ ...x, 名: x.键 })))}</div>
          <div><div class="用量小标题">按人格</div>${横条(r.按人格.map((x) => ({ ...x, 名: x.名字, 色: x.颜色 })))}</div>
        </div>
        ${底部}`;
    }
    区.onclick = (e) => {
      const g = e.target.closest("[data-粒度]")?.dataset.粒度;
      if (g && g !== 粒度) { 看(选中日, g); return; }
      if (e.target.closest("[data-去今天]")) { 看(总览.今天, 粒度); return; }
      if (e.target.closest("[data-全部]")) { 显示全部调用 = true; 画明细(); return; }
      const 段 = e.target.closest("[data-段]");
      if (段 && 段.dataset.可点) {
        const k = 段.dataset.段;
        看(段.dataset.可点 === "日" ? k : (k === 总览.今天.slice(0, 7) ? 总览.今天 : `${k}-01`), 段.dataset.可点);
        return;
      }
      const 对话 = e.target.closest("[data-对话]");
      if (对话) { 切模块("对话"); 打开对话(Number(对话.dataset.对话)); }
    };
  }

  模块们.用量 = { 进入: () => 刷新().catch((e) => { 主().innerHTML = `<div class="空提示">读不到用量：${转义(e.message || String(e))}</div>`; }) };
})();
