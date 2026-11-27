"use strict";
/* 圆桌会议：在"人格"模块里。几个人格轮流讨论，主人可以插话，主持人总结。 */
(() => {
  let 会议们 = [], 当前会议 = null, 会ws = null, 忙 = false, 当前发言 = null;

  async function 刷新列表() {
    会议们 = (await 请求("GET", "/api/meetings")).会议;
    const 区 = $("会议列表");
    区.innerHTML = 会议们.length ? "" : '<div class="目录空">还没开过会</div>';
    for (const m of 会议们) {
      const 行 = document.createElement("div");
      行.className = "条目" + (m.id === 当前会议?.id && document.querySelector("#人格主区 .会议") ? " 当前" : "");
      行.innerHTML = '<span class="名"><span class="题"></span><span class="片段"></span></span><span class="操作"><button type="button" class="删除" title="删除">删</button></span>';
      行.querySelector(".题").textContent = m.议题;
      行.querySelector(".片段").textContent = `${m.发言数} 次发言 · ${new Date(m.创建时间 * 1000).toLocaleDateString()}`;
      行.onclick = (e) => { if (!e.target.closest("button")) 打开会议(m.id); };
      行.querySelector(".删除").onclick = async () => {
        if (!confirm(`删除会议「${m.议题}」？`)) return;
        await 请求("DELETE", `/api/meetings/${m.id}`);
        if (当前会议?.id === m.id) { 关会议(); window.人格页?.选中(人格们[0]?.id); }
        刷新列表();
      };
      区.appendChild(行);
    }
  }

  function 关会议() { if (会ws) { 会ws.onclose = null; 会ws.close(); 会ws = null; } 当前会议 = null; 忙 = false; }

  $("新会议").onclick = () => {
    关会议();
    const 主 = $("人格主区");
    主.innerHTML = `
      <div class="主区 会议">
        <h2>开一场圆桌会议</h2>
        <div class="卡片" style="max-width:640px">
          <label class="字段"><span>议题（说清楚要讨论什么、有什么限制）</span><textarea class="题" placeholder="例如：周末两天去哪儿玩？预算 2000，不想太累" style="min-height:70px"></textarea></label>
          <div class="字段"><span>参会人格（2～5 个，按发言顺序勾选）</span><div class="积木勾选 参会"></div></div>
          <label class="字段"><span>主持人（负责最后总结）</span><select class="主持">${人格们.map((p) => `<option value="${p.id}">${转义(p.名字)}</option>`).join("")}</select></label>
          <label class="字段"><span>先讨论几轮（每轮每人说一次）：<b class="轮值">2</b></span><input type="range" class="轮" min="1" max="4" value="2"></label>
          <div class="按钮行"><button type="button" class="钮 主 开">开会</button><span class="提示条"></span></div>
          <p class="弱">显卡一次只能让一个人格说话，每人每次约 5～10 秒。3 个人格讨论 2 轮大约 1 分钟。</p>
        </div>
      </div>`;
    const 参会 = 主.querySelector(".参会");
    for (const p of 人格们) {
      const 默认勾 = ["研究员", "文书", "参谋"].includes(p.名字);
      参会.insertAdjacentHTML("beforeend", `<label><input type="checkbox" value="${p.id}" ${默认勾 ? "checked" : ""}><span class="色点" style="background:${转义(p.颜色)}"></span>${转义(p.名字)}</label>`);
    }
    主.querySelector(".轮").oninput = (e) => { 主.querySelector(".轮值").textContent = e.target.value; };
    主.querySelector(".开").onclick = async () => {
      const 议题 = 主.querySelector(".题").value.trim();
      const 参与 = [...参会.querySelectorAll("input:checked")].map((i) => Number(i.value));
      if (!议题 || 参与.length < 2) { 主.querySelector(".提示条").textContent = "要写议题，并且至少选两个人格"; return; }
      const m = await 请求("POST", "/api/meetings", { 议题, 参与, 主持: Number(主.querySelector(".主持").value) });
      await 刷新列表();
      打开会议(m.id, Number(主.querySelector(".轮").value));
    };
    刷新列表();
    主.querySelector(".题").focus();
  };

  async function 打开会议(会议id, 自动开轮 = 0) {
    关会议();
    当前会议 = await 请求("GET", `/api/meetings/${会议id}`);
    const 主 = $("人格主区");
    const 参会名 = 当前会议.参与.map((i) => 人格(i)).filter(Boolean);
    主.innerHTML = `
      <div class="会议 会议室">
        <header class="顶栏"><span class="对话标题 题"></span><span class="弱 进度"></span></header>
        <div class="参会条">${参会名.map((p) => `<span class="签"><span class="色点" style="background:${转义(p.颜色)}"></span>${转义(p.名字)}</span>`).join("")}<span class="弱">主持：${转义(人格(当前会议.主持)?.名字 || "管家")}</span></div>
        <div class="消息区 会议记录"></div>
        <div class="会议控制">
          <input class="输入 插话框" placeholder="插话（会议进行中也可以，下一个人发言前生效）">
          <button type="button" class="钮 插">插话</button>
          <button type="button" class="钮 主 一轮">再讨论一轮</button>
          <button type="button" class="钮 停" hidden>停止</button>
          <button type="button" class="钮 结">让主持人总结</button>
          <button type="button" class="钮 存">存为作品</button>
        </div>
      </div>`;
    主.querySelector(".题").textContent = "圆桌：" + 当前会议.议题;
    const 记录 = 主.querySelector(".会议记录");
    for (const f of 当前会议.发言) 画发言(记录, f.人格id, f.内容, f.轮);
    if (当前会议.总结) 画总结(记录, 当前会议.总结);
    if (!当前会议.发言.length && !自动开轮) 记录.innerHTML = '<div class="空提示">点「再讨论一轮」开始会议</div>';
    记录.scrollTop = 记录.scrollHeight;
    刷新列表();

    会ws = new WebSocket(`ws://${location.host}/ws/meeting/${会议id}`);
    const 发 = (x) => 会ws?.readyState === 1 && 会ws.send(JSON.stringify(x));
    const 设忙 = (是) => {
      忙 = 是;
      主.querySelector(".停").hidden = !是;
      主.querySelectorAll(".一轮, .结, .存").forEach((b) => { b.disabled = 是; });
      if (!是) 主.querySelector(".进度").textContent = "";
    };
    会ws.onopen = () => { if (自动开轮) { 设忙(true); 记录.innerHTML = ""; 发({ 类型: "开会", 轮数: 自动开轮 }); } };
    会ws.onmessage = (e) => {
      const 事 = JSON.parse(e.data);
      const 滚 = () => { 记录.scrollTop = 记录.scrollHeight; };
      switch (事.类型) {
        case "轮次": 主.querySelector(".进度").textContent = `第 ${事.轮} 轮进行中…`; 记录.querySelector(".空提示")?.remove();
          记录.insertAdjacentHTML("beforeend", `<div class="轮分隔">第 ${事.轮} 轮</div>`); 滚(); break;
        case "开始发言": 当前发言 = 画发言(记录, 事.人格id, "", 事.轮, true); 滚(); break;
        case "片段": if (当前发言) { 当前发言.dataset.原文 = (当前发言.dataset.原文 || "") + 事.文字; 当前发言.querySelector(".气泡").innerHTML = 渲染(当前发言.dataset.原文); 滚(); } break;
        case "发言结束": if (当前发言) { 当前发言.querySelector(".气泡").innerHTML = 渲染(事.内容); 当前发言.querySelector(".气泡").classList.remove("光标"); } 当前发言 = null; break;
        case "插话": 画发言(记录, null, 事.内容, 事.轮); 滚(); break;
        case "已收到插话": 主.querySelector(".进度").textContent = "插话已收到，下一位发言前生效"; break;
        case "开始总结": 主.querySelector(".进度").textContent = "主持人正在总结…"; 当前发言 = 画总结(记录, "", true); 滚(); break;
        case "总结片段": if (当前发言) { 当前发言.dataset.原文 = (当前发言.dataset.原文 || "") + 事.文字; 当前发言.querySelector(".气泡").innerHTML = 渲染(当前发言.dataset.原文); 滚(); } break;
        case "总结完成": if (当前发言) 当前发言.querySelector(".气泡").innerHTML = 渲染(事.总结); 当前发言 = null; 当前会议.总结 = 事.总结; break;
        case "错误": 记录.insertAdjacentHTML("beforeend", `<p class="错误">出错了：${转义(事.文字)}</p>`); break;
        case "空闲": 设忙(false); 当前发言?.querySelector(".气泡")?.classList.remove("光标"); 当前发言 = null; 刷新列表(); break;
      }
    };
    const 插 = () => { const v = 主.querySelector(".插话框").value.trim(); if (!v) return; 发({ 类型: "插话", 文字: v }); 主.querySelector(".插话框").value = ""; };
    主.querySelector(".插").onclick = 插;
    主.querySelector(".插话框").onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) 插(); };
    主.querySelector(".一轮").onclick = () => { 设忙(true); 发({ 类型: "开会", 轮数: 1 }); };
    主.querySelector(".停").onclick = () => 发({ 类型: "停止" });
    主.querySelector(".结").onclick = () => { 设忙(true); 发({ 类型: "总结" }); };
    主.querySelector(".存").onclick = async () => {
      const r = await 请求("POST", `/api/meetings/${会议id}/save`);
      主.querySelector(".进度").textContent = "已存为作品：" + r.文件.split("\\").pop();
      if (当前会议.总结 && confirm("把会议结论也记进共享记忆吗？以后所有人格都会记得。")) {
        const 结论 = (当前会议.总结.split(/##\s*主要分歧/)[0] || 当前会议.总结).replace(/##\s*结论/, "").trim().slice(0, 400);
        await 请求("POST", "/api/memories", { 内容: `圆桌会议「${当前会议.议题}」的结论：${结论}`, 标签: "会议结论", 归属: "共享" });
      }
    };
  }

  function 画发言(记录, 人格id, 内容, 轮, 进行中 = false) {
    const p = 人格id ? 人格(人格id) : null;
    const 行 = document.createElement("div");
    行.className = "消息 " + (人格id ? "管家" : "用户");
    if (人格id) {
      行.innerHTML = `<span class="消息头像 会议头像" style="background:${转义(p?.颜色 || "#888")}">${转义((p?.名字 || "?").slice(0, 1))}</span><div class="正文"><div class="人格名签"><span class="色点" style="background:${转义(p?.颜色 || "#888")}"></span></div><div class="气泡${进行中 ? " 光标" : ""}"></div></div>`;
      行.querySelector(".人格名签").append(p?.名字 || "已删除的人格");
      行.querySelector(".气泡").innerHTML = 渲染(内容);
    } else {
      行.innerHTML = '<div class="气泡"></div>';
      行.querySelector(".气泡").textContent = "主人插话：" + 内容;
    }
    记录.appendChild(行);
    return 行;
  }

  function 画总结(记录, 内容, 进行中 = false) {
    const 块 = document.createElement("div");
    块.className = "会议总结";
    块.innerHTML = `<div class="人格名签">会议总结 · ${转义(人格(当前会议.主持)?.名字 || "管家")}</div><div class="气泡${进行中 ? " 光标" : ""}"></div>`;
    块.querySelector(".气泡").innerHTML = 渲染(内容);
    记录.appendChild(块);
    return 块;
  }

  window.圆桌 = { 刷新列表, 关: 关会议 };
  // 切出"人格"模块时断开会议连接（会议在后台不会继续）
  const 原人格 = 模块们.人格;
  模块们.人格 = {
    进入: async () => { await 原人格.进入(); 刷新列表(); },
    离开: () => { if (!忙) 关会议(); },
  };
})();
