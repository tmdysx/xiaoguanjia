"""语音输入：麦克风录音、读取音频文件、用 Gemma 4 自己的"耳朵"转成文字（不用另装语音识别模型）。

- 录音在后台用 sounddevice 做（不依赖桌面窗口的麦克风权限）
- Gemma 4 一次最多听 30 秒左右，所以长音频按 25 秒一段、在停顿处切开，逐段转写再拼起来
- 支持的音频文件：wav、mp3、flac、ogg（soundfile 能读的都行）
"""
import base64
import io
import threading
import time
import uuid

import numpy as np
import soundfile as sf

from . import 模型
from .配置 import 数据目录, 读设置

采样率 = 16000          # 给模型的音频统一成 16kHz 单声道
每段秒数 = 25
最长录音秒数 = 300
录音目录 = 数据目录 / "录音"
转写提示 = ("把这段语音一字不差地转写成文字。说的是什么语言就用什么语言写，中文用简体字，加上正常的标点。"
        "只输出转写结果，不要加任何说明、引号或前缀。如果听不到有人说话，就只输出：（没有听到说话）")


def 转单声道16k(数据: np.ndarray, 原采样率: int) -> np.ndarray:
    if 数据.ndim > 1:
        数据 = 数据.mean(axis=1)
    数据 = 数据.astype(np.float32)
    if 原采样率 != 采样率 and len(数据):
        新长度 = int(len(数据) * 采样率 / 原采样率)
        数据 = np.interp(np.linspace(0, len(数据) - 1, 新长度), np.arange(len(数据)), 数据).astype(np.float32)
    return 数据


def 读音频(内容: bytes) -> np.ndarray:
    数据, 率 = sf.read(io.BytesIO(内容), dtype="float32", always_2d=False)
    return 转单声道16k(数据, 率)


def _wav字节(数据: np.ndarray) -> bytes:
    缓冲 = io.BytesIO()
    sf.write(缓冲, 数据, 采样率, format="WAV", subtype="PCM_16")
    return 缓冲.getvalue()


def 切段(数据: np.ndarray) -> list[np.ndarray]:
    """按 25 秒切，尽量切在最后 3 秒里最安静的地方，免得把一个字切成两半。"""
    段们, 起 = [], 0
    段长, 窗 = 每段秒数 * 采样率, 采样率 // 10
    while 起 < len(数据):
        止 = min(len(数据), 起 + 段长)
        if 止 < len(数据):
            搜索区 = 数据[止 - 3 * 采样率:止]
            能量 = [float(np.sqrt(np.mean(搜索区[i:i + 窗] ** 2))) for i in range(0, len(搜索区) - 窗, 窗)]
            if 能量:
                止 = 止 - 3 * 采样率 + int(np.argmin(能量)) * 窗 + 窗 // 2
        段们.append(数据[起:止])
        起 = 止
    return 段们


def 有声音(数据: np.ndarray) -> bool:
    return len(数据) > 采样率 * 0.3 and float(np.sqrt(np.mean(数据 ** 2))) > 0.003


# 【语音:转文字】
async def 转文字(数据: np.ndarray) -> str:
    """整段音频 → 文字。"""
    if not 有声音(数据):
        return ""
    设置 = 读设置()
    结果 = []
    for 段 in 切段(数据):
        if not 有声音(段):
            continue
        文字 = await 模型.一次对话(
            设置["ollama地址"], 设置["模型"],
            [{"role": "user", "content": 转写提示, "images": [base64.b64encode(_wav字节(段)).decode()]}],
            {"num_ctx": 设置["上下文"], "temperature": 0}, 用量={"来源": "语音转文字"})
        文字 = 文字.strip().strip('"“”「」').strip()
        if 文字 and "没有听到说话" not in 文字:
            结果.append(文字)
    # 段与段之间直接接上；英文的话中间补个空格
    拼 = ""
    for 段 in 结果:
        拼 += (" " if 拼 and 拼[-1].isascii() and 拼[-1].isalnum() and 段[:1].isascii() else "") + 段
    return 拼
# 【/语音:转文字】


def 存录音(数据: np.ndarray) -> str:
    录音目录.mkdir(parents=True, exist_ok=True)
    文件 = 录音目录 / f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.wav"
    sf.write(文件, 数据, 采样率, subtype="PCM_16")
    return str(文件)


class _录音机:
    """全局只有一个麦克风：同一时间只能录一段。"""

    def __init__(self):
        self._锁 = threading.Lock()
        self._流 = None
        self._块们: list[np.ndarray] = []
        self._采样率 = 采样率
        self._开始 = 0.0
        self.音量 = 0.0

    @property
    def 录音中(self) -> bool:
        return self._流 is not None

    def 开始(self):
        import sounddevice as sd
        with self._锁:
            if self._流:
                return
            设备 = sd.query_devices(kind="input")
            self._采样率 = int(设备["default_samplerate"])
            self._块们 = []
            self.音量 = 0.0

            def 收(数据, *_):
                self._块们.append(数据[:, 0].copy())
                self.音量 = float(np.sqrt(np.mean(数据 ** 2)))
                if time.time() - self._开始 > 最长录音秒数:  # 忘了停：5 分钟自动停
                    raise sd.CallbackStop

            self._流 = sd.InputStream(samplerate=self._采样率, channels=1, dtype="float32", callback=收)
            self._开始 = time.time()
            self._流.start()

    def 停止(self) -> np.ndarray:
        with self._锁:
            if not self._流:
                return np.zeros(0, dtype=np.float32)
            try:
                self._流.stop()
                self._流.close()
            finally:
                self._流 = None
            数据 = np.concatenate(self._块们) if self._块们 else np.zeros(0, dtype=np.float32)
            self._块们 = []
            return 转单声道16k(数据, self._采样率)

    def 状态(self) -> dict:
        return {"录音中": self.录音中, "秒数": round(time.time() - self._开始, 1) if self.录音中 else 0,
                "音量": round(min(1.0, self.音量 * 8), 3)}


录音机 = _录音机()
