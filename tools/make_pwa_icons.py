"""由 make_icon.base_image 生成 PWA 图标：web/icon-192.png、web/icon-512.png。"""
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_icon

WEB = os.path.join(HERE, "..", "web")
base = make_icon.base_image()
for s in (192, 512):
    out = os.path.join(WEB, "icon-%d.png" % s)
    base.resize((s, s), Image.LANCZOS).save(out)
    print("wrote", os.path.normpath(out))