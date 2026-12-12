"use strict";
/* 给管家界面开的小接口：只有内嵌浏览器的标签、摆放、前进后退、截图，没有别的权限。
   界面里用 window.管家壳 判断是不是在 Electron 外壳里（网页版没有它）。 */
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("管家壳", {
  浏览器: {
    位置: (区) => ipcRenderer.invoke("浏览器:位置", 区 ? { x: 区.x, y: 区.y, width: 区.width, height: 区.height } : null),
    动作: (动作) => ipcRenderer.invoke("浏览器:动作", 动作),
    标签们: () => ipcRenderer.invoke("浏览器:标签们"),
    新标签: (网址) => ipcRenderer.invoke("浏览器:新标签", 网址 || ""),
    关标签: (id) => ipcRenderer.invoke("浏览器:关标签", id),
    切标签: (id) => ipcRenderer.invoke("浏览器:切标签", id),
    设管家: (id) => ipcRenderer.invoke("浏览器:设管家", id),
    截图: (方式) => ipcRenderer.invoke("浏览器:截图", 方式),
    找商品: () => ipcRenderer.invoke("浏览器:找商品"),
    收快捷键: (回调) => {
      const 听 = (_e, 方式) => 回调(方式);
      ipcRenderer.on("浏览器:快捷键", 听);
      return () => ipcRenderer.removeListener("浏览器:快捷键", 听);
    },
    收标签: (回调) => {
      const 听 = (_e, 信息) => 回调(信息);
      ipcRenderer.on("浏览器:标签", 听);
      return () => ipcRenderer.removeListener("浏览器:标签", 听);
    },
  },
});
