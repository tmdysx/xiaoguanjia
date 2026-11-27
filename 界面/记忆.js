"use strict";
/* 记忆模块：按人格查看、修改、新增、删除记忆 */
(() => {
  let 范围 = "全部";
  let 关键词 = "";

  const 归属名 = (人格id) => (人格id == null ? "共享" : 人格(人格id)?.名字 || "已删除的人格");
  const 归属选项 = (选中) => [`<option value="共享"${选中 == null ? " selected" : ""}>共享（所有人格都能看到）</option>`,
    ...人格们.map((p) => `<option value="${p.id}"${选中 === p.id ? " selected" : ""}>只给「${转义(p.名字)}」</option>`)].join("");

  async function 刷新() {
    if (!人格们.length) await 加载人格();
    const r = await 请求("GET", `/api/memories?范围=${encodeURIComponent(范围)}&q=${encodeURIComponent(关键词)}`);
    画分类(r.数量);
    画主区(r.记忆);
  }

  function 画分类(数量) {
    const 区 = $("记忆分类");
    区.innerHTML = "";
    const 项 = [["全部", "全部记忆", null], ["共享", "共享记忆", null], ...人格们.map((p) => [String(p.id), p.名字, p.颜色])];
    for (const [键, 名, 色] of 项) {
      const 行 = document.createElement("div");
      行.className = "条目" + (范围 === 键 ? " 当前" : "");
      行.innerHTML = `<span class="色点" style="${色 ? "background:" + 转义(色) : "visibility:hidden"}"></span><span class="名"></span><span class="弱">${数量[键] || 0}</span>`;
      行.querySelector(".名").textContent = 名;
      行.onclick = () => { 范围 = 键; 刷新(); };
      区.appendChild(行);
    }
    区.insertAdjacentHTML("beforeend", '<div class="弱 说明" style="padding:10px 8px">共享记忆是关于主人的事实，所有人格都看得到；人格自己的记忆是它的工作经验和习惯，只有它自己看得到。</div>');
  }

  function 画主区(条目) {
    const 主 = $("记忆主区");
    const 标题 = 范围 === "全部" ? "全部记忆" : 范围 === "共享" ? "共享记忆" : `「${人格(Number(范围))?.名字}」自己的记忆`;
    主.innerHTML = `
      <div class="主区">
        <h2>${转义(标题)} <span class="弱">${条目.length} 条</span></h2>
        <div class="卡片" style="margin-bottom:14px">
          <div class="字段" style="margin-bottom:8px"><textarea class="新内容" placeholder="新增一条记忆，例如：主人对花生过敏" style="min-height:56px"></textarea></div>
          <div class="按钮行" style="margin-top:0">
            <input class="输入 新标签" placeholder="标签（可选）" style="width:130px">
            <select class="输入 新归属">${归属选项(范围.match(/^\d+$/) ? Number(范围) : null)}</select>
            <button type="button" class="钮 主 加">添加</button>
            <input class="输入 搜" type="search" placeholder="搜索记忆…" style="margin-left:auto;width:180px">
          </div>
        </div>
        <div class="记忆列表"></div>
      </div>`;
    主.querySelector(".搜").value = 关键词;
    let 计时;
    主.querySelector(".搜").oninput = (e) => { clearTimeout(计时); 计时 = setTimeout(() => { 关键词 = e.target.value.trim(); 刷新(); }, 300); };
    主.querySelector(".加").onclick = async () => {
      const 内容 = 主.querySelector(".新内容").value.trim();
      if (!内容) { 主.querySelector(".新内容").focus(); return; }
      await 请求("POST", "/api/memories", { 内容, 标签: 主.querySelector(".新标签").value.trim(), 归属: 主.querySelector(".新归属").value });
      刷新();
    };
    const 列表 = 主.querySelector(".记忆列表");
    if (!条目.length) { 列表.innerHTML = `<div class="空提示">${关键词 ? "没有找到" : "这里还没有记忆"}</div>`; return; }
    for (const m of 条目) 列表.appendChild(画一条(m));
  }

  function 画一条(m) {
    const 卡 = document.createElement("div");
    卡.className = "卡片 记忆卡";
    const p = 人格(m.人格id);
    卡.innerHTML = `
      <div class="记忆头"><span class="色点" style="background:${转义(p?.颜色 || "var(--更弱)")}"></span>
        <span class="归属"></span><span class="弱">#${m.id} · ${new Date(m.时间 * 1000).toLocaleString()}</span>
        <span class="弱 标"></span><span style="margin-left:auto"></span>
        <button type="button" class="钮 小 改">修改</button><button type="button" class="钮 小 危 删">删除</button></div>
      <div class="记忆文"></div>`;
    卡.querySelector(".归属").textContent = 归属名(m.人格id);
    卡.querySelector(".标").textContent = m.标签 ? "· " + m.标签 : "";
    卡.querySelector(".记忆文").textContent = m.内容;
    卡.querySelector(".删").onclick = async () => {
      if (!confirm(`删除这条记忆？\n\n${m.内容}`)) return;
      await 请求("DELETE", `/api/notes/${m.id}`); 刷新();
    };
    卡.querySelector(".改").onclick = () => {
      const 文 = 卡.querySelector(".记忆文");
      文.innerHTML = `<textarea class="输入" style="width:100%;min-height:70px"></textarea>
        <div class="按钮行"><input class="输入 标签" placeholder="标签" style="width:130px"><select class="输入 归">${归属选项(m.人格id)}</select>
        <button type="button" class="钮 主 存">保存</button><button type="button" class="钮 消">取消</button></div>`;
      文.querySelector("textarea").value = m.内容;
      文.querySelector(".标签").value = m.标签 || "";
      文.querySelector("textarea").focus();
      文.querySelector(".消").onclick = 刷新;
      文.querySelector(".存").onclick = async () => {
        const 内容 = 文.querySelector("textarea").value.trim();
        if (!内容) return;
        await 请求("PATCH", `/api/memories/${m.id}`, { 内容, 标签: 文.querySelector(".标签").value.trim(), 归属: 文.querySelector(".归").value });
        刷新();
      };
    };
    return 卡;
  }

  模块们.记忆 = { 进入: 刷新 };
})();
