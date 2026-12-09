# -*- coding: utf-8 -*-
r"""
「冷静低沉·慢速」候选音色对比
在现成音色上做音高/语速调整，得到更沉稳的性格，而不是模仿某个真人。
输出：C:\AI\Tools\LocalChat\voice_menu2.wav
"""
import asyncio
import os
import wave

import edge_tts
import miniaudio
import numpy as np

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_menu2.wav")
LINE = "别急，把话说清楚。这件事，我们一件一件来。"

CANDIDATES = [
    ("zh-CN-YunyangNeural", "-25%", "-12Hz", "云扬·压慢压低（播音底子，最稳）"),
    ("zh-CN-YunjianNeural", "-30%", "-10Hz", "云健·沉厚压场（低频多）"),
    ("zh-CN-YunxiNeural", "-20%", "-14Hz", "云希·年轻冷静（清亮但收着）"),
    ("zh-CN-YunxiaNeural", "-25%", "-18Hz", "云夏·压低少年音（偏轻）"),
]


def synth(name, text, rate, pitch):
    async def run():
        comm = edge_tts.Communicate(text, name, rate=rate, pitch=pitch)
        buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                buf += chunk["data"]
        return bytes(buf)

    data = asyncio.run(run())
    if not data:
        return None
    dec = miniaudio.decode(data, output_format=miniaudio.SampleFormat.FLOAT32,
                           nchannels=1, sample_rate=24000)
    return np.array(dec.samples, dtype=np.float32)


def main():
    sr = 24000
    parts = []
    gap = np.zeros(int(0.6 * sr), dtype=np.float32)
    for name, rate, pitch, label in CANDIDATES:
        print(f"{label} …")
        try:
            arr = synth(name, LINE, rate, pitch)
        except Exception as e:
            print(f"  失败：{e}")
            continue
        if arr is None:
            continue
        parts.append(arr)
        parts.append(gap)
        print(f"  {len(arr) / sr:.2f} 秒（语速 {rate}，音高 {pitch}）")

    if not parts:
        raise SystemExit("没有生成音频")
    audio = np.concatenate(parts)
    pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    with wave.open(OUT, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(pcm.tobytes())
    print(f"\n已保存：{OUT}（{len(audio) / sr:.1f} 秒）")


if __name__ == "__main__":
    main()
