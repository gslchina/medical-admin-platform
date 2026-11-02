import sys
from medical_admin.server import main

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        if sys.platform == 'win32' and getattr(sys, 'frozen', False):
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, '启动失败：'+str(exc)+'\n请将程序解压到可写目录，并确认端口未被占用。', '医务工作台', 16)
        else:
            raise
