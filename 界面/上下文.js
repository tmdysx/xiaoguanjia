"use strict";
/* 上下文：对话顶栏的用量条 + 右侧抽屉（组成明细、消息的固定/移除、摘要、压缩、看原文、改长度） */
(() => {
  const 色 = { 人设: "#1D9E75", 规则: "#5DCAA5", 工具: "#888780", 记忆: "#378ADD", 摘要: "#7F77DD", 历史: "#BA7517", 图片: "#D4537E" };
  const 千 = (n) => (n >= 1000 ? (n / 1000).toFixed(1) + "K" : String(n));
  let 明细 = null, 抽屉开 = false, 上次实际 = null;

  async function 刷新() {
    const 参 = new URLSearchParams();
    if (当前对话id) 参.set("cid", 当前对话id);
    if (当前人格id) 参.set("pid", 当前人格id);
    try { 明细 = await 请求("GET", "/api/context?" + 参); } catch { return; }
    画条();
    if (抽屉开) 画抽屉();
  }

  function 画条(实际 = null) {
    if (!明细) return;
    const 条 = $("上下文条");
    const 用 = 实际 ?? 明细.合计;
    const 比例 = 用 / 明细.上限;
    条.querySelector(".条").innerHTML = 明细.部分.map((p) => `<i style="width:${(p.token / 明细.上限 * 100).toFixed(1)}%;background:${色[p.类别] || "#888"}"></i>`).join("");
    条.querySelector(".数").textContent = `${千(用)} / ${千(明细.上限)}`;
    条.classList.toggle("黄", 比例 >= 0.6 && 比例 < 0.85);
    条.classList.toggle("红", 比例 >= 0.85);
    条.title = `上下文用量 ${Math.round(比例 * 100)}%：下一句话会塞给模型约 ${千(用)} token（上限 ${千(明细.上限)}，其中 ${千(明细.预留)} 留给回答）。点开查看和管理`;
  }

  function 画抽屉() {
    const 区 = $("上下文抽屉");
    if (!明细) { 区.innerHTML = "加载中…"; return; }
    const 比例 = 明细.合计 / 明细.上限, 剩 = 明细.上限 - 明细.合计;
    const h = 明细.历史;
    区.innerHTML = `
      <div class="抽屉头"><b>上下文</b><button type="button" class="钮 小 原">看原文</button><button type="button" class="钮 小 关" title="关闭">✕</button></div>
      <div class="弱" style="margin-top:6px">下一句话会塞给模型约 <b style="color:var(--字)">${千(明细.合计)}</b> token，上限 ${千(明细.上限)}（${Math.round(比例 * 100)}%）${上次实际 ? `；上一次实际 ${千(上次实际)}` : ""}</div>
      <div class="总条">${明细.部分.map((p) => `<i style="width:${(p.token / 明细.上限 * 100).toFixed(1)}%;background:${色[p.类别] || "#888"}"></i>`).join("")}</div>
      <div class="部分列表">${明细.部分.map((p) => `<div class="部分行"><span class="色点" style="background:${色[p.类别] || "#888"}"></span><span class="名">${转义(p.名称)}</span><span class="数">${千(p.token)}</span></div>`).join("")}
        <div class="部分行"><span class="色点" style="background:transparent;border:1px solid var(--更弱)"></span><span class="名 弱">留给回答</span><span class="数">${千(明细.预留)}</span></div>
        <div class="部分行"><span></span><span class="名 弱">还空着</span><span class="数">${千(Math.max(0, 剩 - 明细.预留))}</span></div></div>
      ${h.省略工具结果 || h.挤出 || h.超出条数 ? `<div class="弱" style="margin-top:6px;color:var(--警告)">装不下了：${[h.省略工具结果 && `省略了 ${h.省略工具结果} 段旧工具结果`, h.挤出 && `挤出了 ${h.挤出} 条最早的消息`, h.超出条数 && `${h.超出条数} 条超出了"历史条数"`].filter(Boolean).join("，")}。回答完会自动压缩成摘要。</div>` : ""}
      <h3>长度</h3>
      <div class="按钮行" style="margin-top:0"><select class="输入 长度">${明细.可选长度.map((n) => `<option value="${n}" ${n === 明细.上限 ? "selected" : ""}>${n / 1024}K${n === 16384 ? "（最快，记得少）" : n === 32768 ? "（推荐）" : "（慢 40% 左右，多占显存）"}</option>`).join("")}</select></div>
      <h3>摘要 ${明细.摘要 ? `<span class="弱">（已压缩 ${h.已压缩} 条）</span>` : ""}</h3>
      ${明细.摘要 ? `<div class="摘要框"></div><div class="按钮行"><button type="button" class="钮 小 撤">撤销压缩（原文放回上下文）</button></div>` : '<div class="弱">还没有压缩过</div>'}
      <div class="按钮行"><button type="button" class="钮 小 压">把前面的对话压缩成摘要</button><span class="提示条"></span></div>
      <h3>消息 <span class="弱">📌 固定 = 永远留在上下文里；移除 = 不再塞给模型（聊天记录还在）</span></h3>
      <div class="消息列表"></div>`;
    if (明细.摘要) 区.querySelector(".摘要框").textContent = 明细.摘要.内容;
    区.querySelector(".关").onclick = () => 开关(false);
    区.querySelector(".原").onclick = 看原文;
    区.querySelector(".长度").onchange = async (e) => {
      await 请求("POST", "/api/settings/context", { 上下文: Number(e.target.value) });
      区.querySelector(".提示条").textContent = "已改，下一句话生效（第一次会重新加载模型，慢几秒）";
      刷新();
    };
    区.querySelector(".撤")?.addEventListener("click", async () => {
      if (!当前对话id || !confirm("撤销压缩？原文会重新放回上下文（可能又会装不下）")) return;
      await 请求("DELETE", `/api/context/${当前对话id}/summary`); 刷新();
    });
    区.querySelector(".压").onclick = async () => {
      if (!当前对话id) return;
      const 钮 = 区.querySelector(".压"), 提 = 区.querySelector(".提示条");
      钮.disabled = true; 提.textContent = "正在让管家写摘要…";
      try { const r = await 请求("POST", `/api/context/${当前对话id}/compress`); 提.textContent = r.压缩条数 ? `已把 ${r.压缩条数} 条压缩成摘要` : (r.说明 || ""); 刷新(); }
      catch { 提.textContent = "压缩失败"; }
      finally { 钮.disabled = false; }
    };
    const 列表 = 区.querySelector(".消息列表");
    const 消息们 = 明细.消息.slice(-80);
    if (!消息们.length) 列表.innerHTML = '<div class="弱">还没有消息</div>';
    for (const m of 消息们) {
      const 行 = document.createElement("div");
      行.className = "消息行" + (m.排除 ? " 淡" : "");
      const 谁 = m.角色 === "user" ? "主人" : (人格(m.人格id)?.名字 || "管家");
      const 附 = [m.工具.length && `🔧${m.工具.length}`, m.图片 && `🖼${m.图片}`].filter(Boolean).join(" ");
      行.innerHTML = `<button type="button" class="钉${m.固定 ? " 开" : ""}" title="${m.固定 ? "取消固定" : "固定在上下文里"}">📌</button><span class="摘"></span><span class="弱">${千(m.token)}</span><span class="态 ${m.状态}">${m.状态}</span><button type="button" class="除" title="${m.排除 ? "放回上下文" : "从上下文里移除"}">${m.排除 ? "恢复" : "移除"}</button>`;
      行.querySelector(".摘").textContent = `${谁}：${附 ? 附 + " " : ""}${m.摘录 || "（空）"}`;
      行.querySelector(".摘").title = m.摘录;
      行.querySelector(".钉").onclick = async () => { await 请求("PATCH", `/api/messages/${m.id}`, { 固定: !m.固定 }); 刷新(); };
      行.querySelector(".除").onclick = async () => { await 请求("PATCH", `/api/messages/${m.id}`, { 排除: !m.排除 }); 刷新(); };
      列表.appendChild(行);
    }
  }

  async function 看原文() {
    const 参 = new URLSearchParams();
    if (当前对话id) 参.set("cid", 当前对话id);
    if (当前人格id) 参.set("pid", 当前人格id);
    const r = await 请求("GET", "/api/context/raw?" + 参);
    const 框 = document.createElement("div");
    框.className = "原文框";
    框.innerHTML = `<div class="抽屉头"><b>下一句话会发给模型的原文（约 ${千(r.合计)} token）</b><button type="button" class="钮 小 复">复制</button><button type="button" class="钮 小 关">✕</button></div><pre></pre>`;
    框.querySelector("pre").textContent = r.原文 + (r.工具说明 ? `\n\n【工具说明（另外附带）】\n${r.工具说明}` : "");
    框.querySelector(".关").onclick = () => 框.remove();
    框.querySelector(".复").onclick = () => navigator.clipboard?.writeText(框.querySelector("pre").textContent);
    $("对话中栏").appendChild(框);
  }

  function 开关(开 = !抽屉开) {
    抽屉开 = 开;
    $("上下文抽屉").hidden = !开;
    if (开) { 画抽屉(); 刷新(); }
  }
  $("上下文条").onclick = () => 开关();

  window.上下文页 = {
    刷新,
    开始回答(新明细) { if (新明细) { 明细 = { ...明细, ...新明细 }; 画条(); } },
    完成(信息) { if (!信息) return; 上次实际 = 信息.实际; 画条(信息.实际); setTimeout(刷新, 300); },
    已压缩(事件) {
      const 注 = document.createElement("div");
      注.className = "系统小注";
      注.textContent = `↑ 上下文快满了，已把前面 ${事件.压缩条数} 条对话压缩成摘要（点开查看）`;
      注.onclick = () => 开关(true);
      if (事件.对话id === 当前对话id) { $("消息区").appendChild(注); 滚到底(); }
      刷新();
    },
  };
})();
