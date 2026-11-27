"use strict";
/* 人格模块：人格列表 + 编辑。圆桌会议在 圆桌.js */
(() => {
  const 色板 = ["#1D9E75", "#378ADD", "#BA7517", "#D85A30", "#7F77DD", "#D4537E", "#639922", "#5F5E5A"];
  const 分组名 = { "记事.py": "记忆", "提醒.py": "提醒", "文件.py": "文件", "网页.py": "网页", "网页操作.py": "网页操作（点击、输入）", "看图.py": "看图", "文档.py": "成品" };
  let 选中id = null;
  let 积木清单 = [];
  window.人格页 = { 选中: (id) => { 选中id = id; 画列表(); 画编辑(); } };

  async function 刷新() {
    const r = await 请求("GET", "/api/personas");
    人格们 = r.人格;
    积木清单 = r.积木;
    if (!人格(选中id)) 选中id = 人格们[0]?.id ?? null;
    画列表();
    if (!document.querySelector("#人格主区 .会议")) 画编辑();
    加载人格();  // 同步对话里的下拉框
    window.圆桌?.刷新列表?.();
  }

  function 画列表() {
    const 区 = $("人格列表");
    区.innerHTML = "";
    for (const p of 人格们) {
      const 行 = document.createElement("div");
      行.className = "条目" + (p.id === 选中id && !document.querySelector("#人格主区 .会议") ? " 当前" : "");
      行.innerHTML = `<span class="色点" style="background:${转义(p.颜色)}"></span><span class="名"><b></b><span class="片段"></span></span>`;
      行.querySelector("b").textContent = p.名字;
      行.querySelector(".片段").textContent = p.简介;
      行.onclick = () => { window.圆桌?.关?.(); 选中id = p.id; 画编辑(); 画列表(); window.圆桌?.刷新列表?.(); };
      区.appendChild(行);
    }
  }

  function 画编辑() {
    const p = 人格(选中id);
    const 主 = $("人格主区");
    if (!p) { 主.innerHTML = '<div class="空提示">还没有人格</div>'; return; }
    const 全部 = p.积木.includes("*");
    const 分组 = {};
    for (const b of 积木清单) (分组[分组名[b.来源] || b.来源.replace(".py", "")] ||= []).push(b);
    主.innerHTML = `
      <div class="主区">
        <div class="人格头"><div class="大色"></div><div><h2 style="margin:0"></h2><div class="弱 简"></div></div></div>
        <label class="字段"><span>名字</span><input type="text" name="名字" maxlength="20"></label>
        <label class="字段"><span>一句话简介（会告诉其他人格和外部 agent 它擅长什么）</span><input type="text" name="简介" maxlength="60"></label>
        <div class="字段"><span>颜色</span><div class="色板"></div></div>
        <label class="字段"><span>人设（性格、工作方式、说话方式。改完点保存，下一句话就生效）</span><textarea name="人设" style="min-height:220px"></textarea></label>
        <div class="字段"><span>能用的积木（越少越专注，小模型越不容易出错）</span>
          <label style="font-size:12px;display:flex;gap:4px;align-items:center"><input type="checkbox" name="全部积木"> 全部积木（包括以后新加的）</label>
          <div class="积木勾选"></div>
        </div>
        <div class="字段"><span>活泼程度（温度）：<b class="温度值"></b>　0 = 严谨稳定，1 = 发散有创意</span>
          <input type="range" name="温度" min="0" max="1" step="0.1"></div>
        <label class="字段" style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" name="深度思考"><span style="color:var(--字)">默认开启深度思考</span></label>
        <div class="按钮行">
          <button type="button" class="钮 主 保存">保存</button>
          <button type="button" class="钮 去聊">用它聊天</button>
          <button type="button" class="钮 看脑" title="在「大脑」模块里看它的结构图、调开关、看代码">看它的大脑 →</button>
          ${p.内置 ? '<button type="button" class="钮 恢复">恢复默认</button>' : '<button type="button" class="钮 危 删除">删除这个人格</button>'}
          <span class="提示条"></span>
        </div>
      </div>`;
    const 取 = (n) => 主.querySelector(`[name="${n}"]`);
    主.querySelector(".大色").style.background = p.颜色;
    主.querySelector(".大色").textContent = p.名字.slice(0, 1);
    主.querySelector("h2").textContent = p.名字;
    主.querySelector(".简").textContent = p.内置 ? "内置人格" : "自定义人格";
    取("名字").value = p.名字;
    取("简介").value = p.简介;
    取("人设").value = p.人设;
    取("温度").value = p.温度;
    取("深度思考").checked = p.深度思考;
    取("全部积木").checked = 全部;
    const 温度值 = () => { 主.querySelector(".温度值").textContent = Number(取("温度").value).toFixed(1); };
    取("温度").oninput = 温度值; 温度值();

    let 颜色 = p.颜色;
    const 板 = 主.querySelector(".色板");
    for (const c of 色板) {
      const b = document.createElement("button");
      b.type = "button"; b.style.background = c; b.className = c === 颜色 ? "选中" : "";
      b.onclick = () => { 颜色 = c; 板.querySelectorAll("button").forEach((x) => x.classList.toggle("选中", x === b)); 主.querySelector(".大色").style.background = c; };
      板.appendChild(b);
    }

    const 勾区 = 主.querySelector(".积木勾选");
    for (const [组, 列] of Object.entries(分组)) {
      勾区.insertAdjacentHTML("beforeend", `<div class="组名">${转义(组)}</div>`);
      for (const b of 列) {
        const l = document.createElement("label");
        l.title = b.说明 + (b.等级 === "确认" ? "（需要主人确认）" : "");
        l.innerHTML = `<input type="checkbox" value="${转义(b.名字)}"> ${转义(b.名字)}`;
        l.querySelector("input").checked = 全部 || p.积木.includes(b.名字);
        勾区.appendChild(l);
      }
    }
    const 同步勾选 = () => { 勾区.querySelectorAll("input").forEach((i) => { i.disabled = 取("全部积木").checked; }); 勾区.style.opacity = 取("全部积木").checked ? 0.5 : 1; };
    取("全部积木").onchange = 同步勾选; 同步勾选();

    const 提示 = (t) => { 主.querySelector(".提示条").textContent = t; setTimeout(() => { 主.querySelector(".提示条").textContent = ""; }, 2500); };
    主.querySelector(".保存").onclick = async () => {
      const 名字 = 取("名字").value.trim();
      if (!名字) { 提示("名字不能为空"); return; }
      const 积木 = 取("全部积木").checked ? ["*"] : [...勾区.querySelectorAll("input:checked")].map((i) => i.value);
      await 请求("PATCH", `/api/personas/${p.id}`, {
        名字, 简介: 取("简介").value.trim(), 人设: 取("人设").value, 颜色, 积木,
        温度: Number(取("温度").value), 深度思考: 取("深度思考").checked,
      });
      await 刷新(); 画编辑(); 提示("已保存");
    };
    主.querySelector(".看脑").onclick = () => window.大脑页?.看人格(p.id);
    主.querySelector(".去聊").onclick = () => { 切模块("对话"); 新对话(); 选人格(p.id); 存.放("默认人格", String(p.id)); };
    主.querySelector(".恢复")?.addEventListener("click", async () => {
      if (!confirm(`把「${p.名字}」恢复成最初的样子？你改过的人设和积木设置会丢掉。`)) return;
      await 请求("POST", `/api/personas/${p.id}/reset`); await 刷新(); 画编辑(); 提示("已恢复默认");
    });
    主.querySelector(".删除")?.addEventListener("click", async () => {
      if (!confirm(`删除人格「${p.名字}」？它的对话会交给默认人格。`)) return;
      await 请求("DELETE", `/api/personas/${p.id}`); 选中id = null; await 刷新();
    });
  }

  $("新人格").onclick = async () => {
    const p = await 请求("POST", "/api/personas", { 名字: "新人格", 简介: "说说它擅长什么", 颜色: 色板[人格们.length % 色板.length] });
    选中id = p.id;
    await 刷新();
    document.querySelector('#人格主区 [name="名字"]')?.select();
  };

  模块们.人格 = { 进入: 刷新 };
})();
