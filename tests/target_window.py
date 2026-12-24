"""回环测试目标窗口：Tkinter 文本框，内容实时落盘，供自动化断言。
用法：python tests/target_window.py [输出文件路径]
"""
import os
import sys
import tkinter as tk

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "target_content.txt")


def main():
    root = tk.Tk()
    root.title("air-keyboard-test-target")
    root.geometry("480x200+200+200")
    text = tk.Text(root, wrap="word", font=("Consolas", 14))
    text.pack(fill="both", expand=True)
    text.focus_set()

    def grab_focus():
        # 置顶并抢焦点，确保 SendInput 注入落在本窗口
        try:
            import ctypes
            user32 = ctypes.windll.user32
            root.attributes("-topmost", True)
            user32.SetForegroundWindow(user32.GetParent(root.winfo_id()))
            root.focus_force()
            text.focus_set()
        except Exception:
            pass

    root.after(300, grab_focus)
    root.after(900, grab_focus)

    def dump():
        try:
            with open(OUT, "w", encoding="utf-8") as f:
                f.write(text.get("1.0", "end-1c"))
        except OSError:
            pass
        root.after(150, dump)

    root.after(150, dump)
    root.mainloop()


if __name__ == "__main__":
    main()
