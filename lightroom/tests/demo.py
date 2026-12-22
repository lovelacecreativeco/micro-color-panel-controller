"""Runs the bridge against the fake Lightroom, to try the editor without hardware.

    python tests/demo.py [editor port]
"""
import sys
import tempfile

from conftest import FakeLightroom, free_ports

from micropanel.app import App
from micropanel.server import serve

ports = free_ports(2)
lr = FakeLightroom(ports)
app = App(root=tempfile.mkdtemp(prefix="micropanel-demo-"), ports=ports, use_panel=False)
app.panel_status = {"connected": False, "message": "Demo without hardware", "battery": None}
app.start()
port = int(sys.argv[1]) if len(sys.argv) > 1 else 37473
print("http://127.0.0.1:%d/" % port, flush=True)
serve(app, port).serve_forever()
