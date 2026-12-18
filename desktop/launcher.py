"""Native launcher for the existing local workbench. No terminal required."""
from pathlib import Path
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser

from paperdock import __version__
from paperdock.server import LocalServer


ROOT = Path(__file__).resolve().parent


def main():
    testing = sys.argv[1:] == ['--test-launch']
    window = tk.Tk(className='PaperDock')
    window.withdraw()
    window.title('PaperDock')
    window.resizable(False, False)
    try:
        server = LocalServer(0)
    except OSError:
        if not testing:
            messagebox.showerror('PaperDock', '无法启动本机服务，请检查系统是否允许本机连接。')
        window.destroy()
        return 1

    def open_workbench():
        if not webbrowser.open(server.origin + '/'):
            messagebox.showinfo('PaperDock', '请复制启动窗口中的地址，在本机浏览器打开。')

    def exit_app():
        if not server.gate.locked() or messagebox.askokcancel(
                'PaperDock', '还有任务正在处理。退出后无法继续使用工作台，确定退出吗？'):
            window.quit()

    frame = ttk.Frame(window, padding=(24, 20))
    frame.pack(fill='both')
    logo = tk.PhotoImage(file=str(ROOT / 'logo.png'))
    window.iconphoto(True, logo)
    ttk.Label(frame, text='  PaperDock', font=('TkDefaultFont', 18, 'bold'),
              image=logo, compound='left').pack(anchor='w')
    ttk.Label(frame, text='工作台已在本机运行，文件只在这台电脑上处理。').pack(anchor='w', pady=(16, 8))
    address = ttk.Entry(frame, width=38, justify='center')
    address.insert(0, server.origin + '/')
    address.configure(state='readonly')
    address.pack(fill='x')
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=(16, 12))
    ttk.Button(buttons, text='打开工作台', command=open_workbench).pack(side='left')
    ttk.Button(buttons, text='使用手册', command=lambda: webbrowser.open(
        (ROOT / 'docs' / 'manual.html').as_uri())).pack(side='left', padx=6)
    ttk.Button(buttons, text='退出', command=exit_app).pack(side='right')
    ttk.Label(frame, text=f'v{__version__}   退出前请下载结果。关闭此窗口会停止服务。').pack(anchor='w')
    window.protocol('WM_DELETE_WINDOW', exit_app)
    if sys.platform == 'darwin':
        window.createcommand('tk::mac::Quit', exit_app)

    def idle_check():
        if not server.gate.locked() and time.monotonic() - server.last_seen > 1800:
            window.quit()
        else:
            window.after(5000, idle_check)

    # Installer tests run the same widgets, HTTP server and shutdown path in a
    # private working directory. No browser, network control endpoint or fixed port.
    def check_test_done():
        if Path('stop').exists() or time.monotonic() - started > 240:
            window.quit()
        else:
            window.after(150, check_test_done)

    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        if testing:
            started = time.monotonic()
            with Path('port').open('x', encoding='ascii') as handle:
                handle.write(str(server.server_port))
            check_test_done()
        else:
            window.deiconify()
            window.after(250, open_workbench)
            idle_check()
        window.mainloop()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
        window.destroy()
    return 0


if __name__ == '__main__':
    sys.exit(main())
