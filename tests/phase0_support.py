"""Test-only clock and server; no production source edits or real data access."""
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
import threading

NOW = datetime(2026,11,16,12,tzinfo=timezone(timedelta(hours=8)))
ZONE = 'Asia/Shanghai'

@contextmanager
def fixed_clock(value=NOW):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(value.year,value.month,value.day)
    class FixedDatetime(datetime):
        @classmethod
        def now(cls,tz=None):
            local = value.astimezone(tz) if tz else value.replace(tzinfo=None)
            return cls.fromisoformat(local.isoformat())
        @classmethod
        def today(cls):
            return cls.now()
    from medical_admin import db, server, office, attachments, excel
    with ExitStack() as stack:
        for module in (db,server,office,attachments,excel):
            for name, replacement in [('date',FixedDate),('datetime',FixedDatetime)]:
                if hasattr(module,name):stack.enter_context(patch.object(module,name,replacement))
        yield

@contextmanager
def synthetic_server(store):
    from medical_admin.server import Server
    server=Server(('127.0.0.1',0),store)
    server.auth.setup('phase0-synthetic-password')
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield server, f'http://127.0.0.1:{server.server_port}'
    finally:server.shutdown();server.server_close();thread.join()

def prepare_page(browser,url,clock=NOW,width=1440):
    context=browser.new_context(viewport=dict(width=width,height=1080),timezone_id=ZONE,
                                locale='zh-CN',reduced_motion='reduce',device_scale_factor=1)
    context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url+'/') else route.abort())
    page=context.new_page()
    page.clock.set_fixed_time(clock)
    page.set_default_timeout(6000)
    page.goto(url)
    return context,page

def login(page):
    page.locator('#password').fill('phase0-synthetic-password')
    page.locator('#login-submit').click()
    page.wait_for_selector('#nav a')

def ready(page):
    page.evaluate("async()=>{await document.fonts.ready; await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})))}")
