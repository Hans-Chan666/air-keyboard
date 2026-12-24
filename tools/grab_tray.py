"""截取任务栏右下角托盘区域，供自检图标是否渲染。"""
import os
from PIL import ImageGrab

im = ImageGrab.grab()
w, h = im.size
out = os.path.join(os.environ.get("TEMP", "."), "tray-check.png")
im.crop((w - 1000, h - 140, w, h)).save(out)
print("screen", w, h, "->", out)