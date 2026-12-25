# JS event.code -> Windows 虚拟键码（VK）映射。
# 参考 WinUser.h 与 KeyboardEvent.code 规范。

VK_CODE_MAP = {
    "Backquote": 0xC0, "Minus": 0xBD, "Equal": 0xBB,
    "BracketLeft": 0xDB, "BracketRight": 0xDD, "Backslash": 0xDC,
    "Semicolon": 0xBA, "Quote": 0xDE, "Comma": 0xBC, "Period": 0xBE, "Slash": 0xBF,
    "Space": 0x20, "Enter": 0x0D, "NumpadEnter": 0x0D, "Tab": 0x09,
    "Escape": 0x1B, "Backspace": 0x08, "Delete": 0x2E, "Insert": 0x2D,
    "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22,
    "ArrowUp": 0x26, "ArrowDown": 0x28, "ArrowLeft": 0x25, "ArrowRight": 0x27,
    "CapsLock": 0x14, "ContextMenu": 0x5D, "PrintScreen": 0x2C,
    "ScrollLock": 0x91, "Pause": 0x13,
    "ShiftLeft": 0xA0, "ShiftRight": 0xA1,
    "ControlLeft": 0xA2, "ControlRight": 0xA3,
    "AltLeft": 0xA4, "AltRight": 0xA5,
    "MetaLeft": 0x5B, "MetaRight": 0x5C,
}

for _i in range(1, 13):
    VK_CODE_MAP[f"F{_i}"] = 0x6F + _i
for _i in range(10):
    VK_CODE_MAP[f"Digit{_i}"] = 0x30 + _i
    VK_CODE_MAP[f"Numpad{_i}"] = 0x60 + _i
for _c in range(26):
    VK_CODE_MAP[f"Key{chr(65 + _c)}"] = 0x41 + _c

MODIFIER_CODES = {
    "ShiftLeft", "ShiftRight", "ControlLeft", "ControlRight",
    "AltLeft", "AltRight", "MetaLeft", "MetaRight",
}

# 会改变 Ctrl/Alt/Win 语义的修饰键：带这些修饰的按键走 VK 组合键路径，不走 Unicode 直注。
CTRL_ALT_MODS = {
    "ControlLeft", "ControlRight", "AltLeft", "AltRight", "MetaLeft", "MetaRight",
}

# 需要 KEYEVENTF_EXTENDEDKEY 标志的键（方向键、编辑键区、右侧修饰键、小键盘等）。
EXTENDED_KEYS = {
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    "Delete", "Insert", "Home", "End", "PageUp", "PageDown",
    "ControlRight", "AltRight", "MetaLeft", "MetaRight", "NumpadEnter", "PrintScreen", "ContextMenu",
}
