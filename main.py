import asyncio
import qasync
import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.utils import TangoColor

# Temporary fault handler to understand where application gets frozen
#import faulthandler
#faulthandler.dump_traceback_later(5, repeat=True)

# Patch di compatibilità per Python 3.15+ (propagazione contextvars in asyncio)
def _patch_qasync_for_py315():
	for method_name in ('_add_reader', '_add_writer'):
		if hasattr(qasync.QEventLoop, method_name):
			orig_method = getattr(qasync.QEventLoop, method_name)
			
			def make_patched(orig):
				def patched(self, fd, callback, *args, **kwargs):
					kwargs.pop('context', None)
					return orig(self, fd, callback, *args, **kwargs)
				return patched
				
			setattr(qasync.QEventLoop, method_name, make_patched(orig_method))

_patch_qasync_for_py315()


if __name__ == "__main__":
	app = QApplication(sys.argv)
	
	# Force consistent style on all platforms
	app.setStyle("Fusion")
	app.setStyleSheet(f"""
		QMenuBar, QMenu, DQialog, QLabel {{
			font-size: 13pt;
		}}
		QToolTip {{
			background-color: {TangoColor.SLATE_MEDIUM.hex};
			color: {TangoColor.ALUMINIUM_LIGHT.hex};
			font-size: 12pt;
			border: 1px solid {TangoColor.ALUMINIUM_MEDIUM.hex};
			border-radius: 4px;
			padding: 2px 4px;
		}}
	""")

	loop = qasync.QEventLoop(app)
	asyncio.set_event_loop(loop)

	window = MainWindow()
	window.show()

	with loop:
		loop.run_forever()
