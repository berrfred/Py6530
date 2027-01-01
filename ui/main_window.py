import json
from pathlib import Path
import sys

from PySide6.QtCore import (Qt, QSize, QTimer)
from PySide6.QtGui import (QAction, QIcon, QPixmap)
from PySide6.QtWidgets import (
	QApplication, QMainWindow,
	QDialog, QDialogButtonBox, QFileDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
	QMessageBox, QPushButton, QStyle, QToolBar, QVBoxLayout,
	QStackedWidget, QTabWidget, QWidget
)

from ui.login_dialog import LoginDialog
from ui.session_tab import SessionTab
from ui.utils import TangoColor, TangoIcon

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- GUI
#-------------------------------------------------------------------------------------------------------------------------------------------
class MainWindow(QMainWindow):
	def __init__(self):
		super().__init__()
		self.setWindowTitle("Py6530 - NonStop 6530 Terminal")
		self.resize(1280, 800)
		self.icon = QIcon(TangoIcon.get("logo", QStyle.SP_DesktopIcon, self.style()))
		#app_icon = QIcon()
		#for size in (16, 24, 32, 48, 64, 128, 256):
		#	app_icon.addPixmap(self.icon.pixmap(size, size))
		self.setWindowIcon(self.icon)
		if QApplication.instance() is not None:
			QApplication.instance().setWindowIcon(self.icon)

		self._setup_menubar()
		self._setup_toolbar()

		central_widget = QWidget()
		self.setCentralWidget(central_widget)
		main_layout = QVBoxLayout(central_widget)
		main_layout.setContentsMargins(6, 6, 6, 6)
		main_layout.setSpacing(6)

		# --- Barra superiore: 32 tasti funzione su 2 righe (riga 1 = SF1..SF16, riga 2 = F1..F16) ---
		top_bar = QHBoxLayout()
		top_bar.setSpacing(10)

		fkeys_container = QVBoxLayout()
		fkeys_container.setContentsMargins(0, 0, 0, 0)
		fkeys_container.setSpacing(4)

		row_shift = QHBoxLayout()
		row_shift.setSpacing(4)

		row_normal = QHBoxLayout()
		row_normal.setSpacing(4)

		sfkey_style = (f"""
			QPushButton {{
				background-color: {TangoColor.ALUMINIUM_LIGHT.hex};
				color: {TangoColor.SKY_BLUE_MEDIUM.hex};
				font-size: 13pt;
				font-weight: bold;
				border: 1px solid {TangoColor.SLATE_LIGHT.hex};
				border-radius: 4px; 
				min-width: 64px;
				padding: 2px 4px;
			}}
			QPushButton:hover {{
				background-color: {TangoColor.ALUMINIUM_MEDIUM.hex};
				border-color: {TangoColor.SLATE_MEDIUM.hex};
			}}
			QPushButton:pressed {{
				background-color: {TangoColor.ALUMINIUM_DARK.hex};
				border-color: {TangoColor.SLATE_DARK.hex};
			}}
			QPushButton:disabled {{
				background-color: {TangoColor.ALUMINIUM_LIGHT.hex};
				color: {TangoColor.SKY_BLUE_MEDIUM.rgba(64)};
				border-color: {TangoColor.ALUMINIUM_MEDIUM.hex};
			}}
		""")

		fkey_style = (f"""
			QPushButton {{
				background-color: {TangoColor.ALUMINIUM_LIGHT.hex};
				color: {TangoColor.SLATE_DARK.hex};
				font-size: 13pt;
				font-weight: bold;
				border: 1px solid {TangoColor.SLATE_LIGHT.hex};
				border-radius: 4px;
				min-width: 64px;
				padding: 2px 4px;
			}}
			QPushButton:hover {{
				background-color: {TangoColor.ALUMINIUM_MEDIUM.hex};
				border-color: {TangoColor.SLATE_MEDIUM.hex};
			}}
			QPushButton:pressed {{
				background-color: {TangoColor.ALUMINIUM_DARK.hex};
				border-color: {TangoColor.SLATE_DARK.hex};
			}}
			QPushButton:disabled {{
				background-color: {TangoColor.ALUMINIUM_LIGHT.hex};
				color: {TangoColor.SLATE_DARK.rgba(64)};
				border-color: {TangoColor.ALUMINIUM_MEDIUM.hex};
			}}
		""")

		self.fkey_buttons = {}  # aid (0x40..0x4F, 0x60..0x6F) -> QPushButton

		for idx in range(16):
			num = idx + 1
			# Tasto Shift+F1..Shift+F16 (AID 0x60..0x6F)
			sf_aid = 0x60 + idx
			btn_sf = QPushButton(f"SF{num}")
			btn_sf.setFocusPolicy(Qt.NoFocus)
			btn_sf.setStyleSheet(sfkey_style)
			#if 12 <= idx <= 15:
			#	ctrl_num = idx - 9
			#	btn_sf.setToolTip(f"Ctrl+Shift+F{ctrl_num}")
			#else:
			#	btn_sf.setToolTip(f"Shift+F{num}")
			btn_sf.clicked.connect(lambda checked=False, a=sf_aid: self._send_aid_to_active_tab(a))
			if idx in (4, 8, 12):
				row_shift.addSpacing(8)  # Spazio visivo tra gruppi di 4 tasti
			row_shift.addWidget(btn_sf)
			self.fkey_buttons[sf_aid] = btn_sf

			# Tasto F1..F16 (AID 0x40..0x4F)
			f_aid = 0x40 + idx
			btn_f = QPushButton(f"F{num}")
			btn_f.setFocusPolicy(Qt.NoFocus)
			btn_f.setStyleSheet(fkey_style)
			#if 12 <= idx <= 15:
			#	ctrl_num = idx - 9
			#	btn_f.setToolTip(f"Ctrl+F{ctrl_num}")
			#else:
			#	btn_f.setToolTip(f"F{num}")
			btn_f.clicked.connect(lambda checked=False, a=f_aid: self._send_aid_to_active_tab(a))
			if idx in (4, 8, 12):
				row_normal.addSpacing(8)  # Spazio visivo tra gruppi di 4 tasti
			row_normal.addWidget(btn_f)
			self.fkey_buttons[f_aid] = btn_f
		
		self.update_fkey_context(None)

		fkeys_container.addLayout(row_shift)
		fkeys_container.addLayout(row_normal)
		top_bar.addLayout(fkeys_container)
		top_bar.addStretch()

		main_layout.addLayout(top_bar)

		# --- Tab Widget per le sessioni multiple ---
		self.tabs = QTabWidget()
		self.tabs.setTabsClosable(True)
		self.tabs.setMovable(True)
		self.tabs.tabCloseRequested.connect(self.close_tab)
		self.tabs.currentChanged.connect(self._on_tab_changed)
		self.tabs.setStyleSheet(f"""
			QTabBar::tab {{
				font-size: 13pt;
			}}
			QTabBar::tab:selected {{
				background-color: {TangoColor.SLATE_MEDIUM.hex};
				color: {TangoColor.ALUMINIUM_LIGHT.hex};
			}}
		""")
		
		#main_layout.addWidget(self.tabs)
		
		# --- Area centrale: logo di sfondo (pagina 0) oppure QTabWidget (pagina 1) ---
		self.central_stack = QStackedWidget()

		empty_page = QWidget()
		empty_page.setStyleSheet(f"""
			background-color: {TangoColor.SLATE_DARK.hex};
			border-radius: 4px;
		""")
		empty_layout = QVBoxLayout(empty_page)
		empty_layout.setAlignment(Qt.AlignCenter)

		bg_logo = QLabel(empty_page)
		bg_pix = self.icon.pixmap(512, 512)
		bg_logo.setPixmap(bg_pix)
		bg_logo.setAlignment(Qt.AlignCenter)
		opacity = QGraphicsOpacityEffect(bg_logo)
		opacity.setOpacity(0.50)
		bg_logo.setGraphicsEffect(opacity)
		empty_layout.addWidget(bg_logo)

		self.central_stack.addWidget(empty_page)
		self.central_stack.addWidget(self.tabs)
		main_layout.addWidget(self.central_stack)
		self._update_empty_background()

	def _update_empty_background(self):
		"""Mostra il logo di sfondo se non ci sono sessioni aperte, altrimenti il QTabWidget."""
		self._update_connection_actions()
		if hasattr(self, "central_stack"):
			self.central_stack.setCurrentIndex(1 if self.tabs.count() > 0 else 0)

	def _setup_menubar(self):
		menubar = self.menuBar()

		file_menu = menubar.addMenu("&File")
		
		self.act_new = QAction(TangoIcon.get("Tango/document-new", QStyle.SP_FileIcon, self.style()), "&New", self)
		self.act_new.setToolTip("New Session")
		self.act_new.triggered.connect(self.open_connect_dialog)
		file_menu.addAction(self.act_new)
		
		self.act_open = QAction(TangoIcon.get("Tango/document-open", QStyle.SP_DirOpenIcon, self.style()), "&Open...", self)
		self.act_open.setToolTip("Open Session from saved profiles")
		self.act_open.triggered.connect(self.open_session_file)
		file_menu.addAction(self.act_open)
		
		file_menu.addSeparator()
		
		self.act_save = QAction(TangoIcon.get("Tango/document-save", QStyle.SP_DialogSaveButton, self.style()), "&Save", self)
		self.act_save.setToolTip("Save Session into profile")
		self.act_save.triggered.connect(self.save_session_file)
		file_menu.addAction(self.act_save)
		
		self.act_save_as = QAction(TangoIcon.get("Tango/document-save-as", QStyle.SP_DriveHDIcon, self.style()), "Save &As...", self)
		self.act_save_as.setToolTip("Save Session into new profile")
		self.act_save_as.triggered.connect(self.save_session_file_as)
		file_menu.addAction(self.act_save_as)
		
		file_menu.addSeparator()

		self.act_connect = QAction(TangoIcon.get("Tango/network-connect", QStyle.SP_DriveNetIcon, self.style()), "&Connect...", self)
		self.act_connect.setToolTip("Connect current session")
		self.act_connect.setEnabled(False)
		self.act_connect.triggered.connect(self.connect_current_session)
		file_menu.addAction(self.act_connect)

		self.act_disconnect = QAction(TangoIcon.get("Tango/network-disconnect", QStyle.SP_DialogCancelButton, self.style()), "&Disconnect", self)
		self.act_disconnect.setToolTip("Disconnect current session")
		self.act_disconnect.setEnabled(False)
		self.act_disconnect.triggered.connect(self.disconnect_current_session)
		file_menu.addAction(self.act_disconnect)
		
		file_menu.addSeparator()
		
		self.act_exit = QAction(TangoIcon.get("Tango/exit", QStyle.SP_DialogCloseButton, self.style()), "E&xit", self)
		self.act_exit.setToolTip("Exit from application")
		self.act_exit.triggered.connect(self.close)
		file_menu.addAction(self.act_exit)

		edit_menu = menubar.addMenu("&Edit")
		
		self.act_copy = QAction(TangoIcon.get("Tango/edit-copy", QStyle.SP_FileDialogDetailedView, self.style()), "&Copy", self)
		self.act_copy.setShortcut("Ctrl+C")
		self.act_copy.setToolTip("Copy selection from terminal (Ctrl+C)")
		self.act_copy.triggered.connect(self.copy_terminal_selection)
		edit_menu.addAction(self.act_copy)
		
		self.act_paste = QAction(TangoIcon.get("Tango/edit-paste", QStyle.SP_FileDialogContentsView, self.style()), "&Paste", self)
		self.act_paste.setShortcut("Ctrl+V")
		self.act_paste.setToolTip("Paste into terminal (Ctrl+V)")
		self.act_paste.triggered.connect(self.paste_to_terminal)
		edit_menu.addAction(self.act_paste)
		
		edit_menu.addSeparator()
		
		self.act_clear = QAction(TangoIcon.get("Tango/window-new", QStyle.SP_DialogResetButton, self.style()), "C&lear Screen", self)
		self.act_clear.setToolTip("Clear screen and buffer")
		self.act_clear.triggered.connect(self.clear_terminal_screen)
		edit_menu.addAction(self.act_clear)
		
		self.act_break = QAction(TangoIcon.get("Tango/process-stop", QStyle.SP_BrowserStop), "Send &Break", self)
		self.act_break.setToolTip("Send Break")
		self.act_break.triggered.connect(self.send_terminal_break)
		edit_menu.addAction(self.act_break)
		
		view_menu = menubar.addMenu("&View")

		self.act_scale_fit = QAction(TangoIcon.get("Tango/view-fullscreen", QStyle.SP_TitleBarMaxButton, self.style()), "&Scale To Fit", self)
		self.act_scale_fit.setCheckable(True)
		self.act_scale_fit.setChecked(True)
		self.act_scale_fit.setToolTip("Scale To Fit")
		self.act_scale_fit.toggled.connect(self.toggle_scale_to_fit)
		view_menu.addAction(self.act_scale_fit)

		help_menu = menubar.addMenu("&Help")
		
		self.act_about = QAction(TangoIcon.get("Tango/help-about", QStyle.SP_MessageBoxInformation, self.style()), "&About...", self)
		self.act_about.setToolTip("Informazioni sull'applicazione")
		self.act_about.triggered.connect(self._show_about_dialog)
		help_menu.addAction(self.act_about)

	def _setup_toolbar(self):
		toolbar = QToolBar("Main Toolbar", self)
		toolbar.setMovable(False)
		toolbar.setIconSize(QSize(32, 32))
		toolbar.setToolButtonStyle(Qt.ToolButtonIconOnly)
		self.addToolBar(Qt.TopToolBarArea, toolbar)
		
		toolbar.addAction(self.act_new)
		toolbar.addAction(self.act_open)
		toolbar.addAction(self.act_save)
		toolbar.addAction(self.act_save_as)
		
		toolbar.addSeparator()
		toolbar.addAction(self.act_connect)
		toolbar.addAction(self.act_disconnect)

		toolbar.addSeparator()
		toolbar.addAction(self.act_copy)
		toolbar.addAction(self.act_paste)
		
		toolbar.addSeparator()
		toolbar.addAction(self.act_scale_fit)
		
		toolbar.addSeparator()
		toolbar.addAction(self.act_clear)
		toolbar.addAction(self.act_break)

	def update_fkey_context(self, context_map: dict | None):
		"""Aggiorna etichetta, tooltip e stato abilitato/disabilitato dei 32 tasti funzione."""
		for aid, btn in self.fkey_buttons.items():
			if aid >= 0x60:
				idx = aid - 0x60
				base_lbl = f"Ctrl+Shift+F{idx - 9}" if 12 <= idx <= 15 else f"Shift+F{idx + 1}"
				short_key = f"SF{idx + 1}"
			else:
				idx = aid - 0x40
				base_lbl = f"Ctrl+F{idx - 9}" if 12 <= idx <= 15 else f"F{idx + 1}"
				short_key = f"F{idx + 1}"

			if context_map is None:
				btn.setEnabled(True)
				btn.setText(short_key)
				btn.setToolTip(base_lbl)
			elif aid in context_map:
				entry = context_map[aid]
				if isinstance(entry, tuple):
					short_desc, full_desc = entry
				else:
					full_desc = str(entry)
					short_desc = short_key

				btn.setEnabled(True)
				btn.setText(f"{short_desc}")
				btn.setToolTip(f"{base_lbl}: {full_desc}")
			else:
				btn.setEnabled(False)
				btn.setText(short_key)
				btn.setToolTip(f"{base_lbl} (not used)")

	def copy_terminal_selection(self):
		tab = self.tabs.currentWidget()
		if isinstance(tab, SessionTab):
			tab.terminal.copy_selection()
			tab.terminal.canvas.setFocus()

	def paste_to_terminal(self):
		tab = self.tabs.currentWidget()
		if isinstance(tab, SessionTab):
			tab.terminal.paste_clipboard()
			tab.terminal.canvas.setFocus()

	def clear_terminal_screen(self):
		tab = self.tabs.currentWidget()
		if isinstance(tab, SessionTab):
			tab.clear_screen()
			tab.terminal.canvas.setFocus()

	def send_terminal_break(self):
		tab = self.tabs.currentWidget()
		if isinstance(tab, SessionTab):
			tab.send_break()
			tab.terminal.canvas.setFocus()

	def _show_about_dialog(self):
		dlg = QDialog()
		dlg.setWindowTitle("About Py6530")
		dlg.setWindowModality(Qt.ApplicationModal)
		dlg.setFixedSize(880, 400)

		main_layout = QHBoxLayout(dlg)
		main_layout.setContentsMargins(18, 18, 18, 18)
		main_layout.setSpacing(18)

		# Logo a sinistra
		logo_label = QLabel(dlg)
		pix = self.icon.pixmap(256, 256)
		logo_label.setPixmap(pix)
		logo_label.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
		main_layout.addWidget(logo_label)

		# Testo informativo + bottone Close a destra
		right_layout = QVBoxLayout()
		info_label = QLabel(
			"<h2>Py6530 - NonStop 6530 Terminal &nbsp;<i>v1.0</i></h2>"
			"<p><b>TN6530-8</b> terminal emulator over SSH/Telnet for HPE NonStop systems.</p>"
			"<p><b><i>Main functionalities:</b></i><br>"
			"<span style='color:#4e9a06; font-weight:bold;'>&#10004;</span>&nbsp;&nbsp;"
			"Conversational and Block Protected/Unprotected modes<br>"
			"<span style='color:#4e9a06; font-weight:bold;'>&#10004;</span>&nbsp;&nbsp;"
			"32 function keys (F1..F16 and SF1..SF16)<br>"
			"<span style='color:#4e9a06; font-weight:bold;'>&#10004;</span>&nbsp;&nbsp;"
			"Multiple session tabs and profiles management</p>"
			"<hr>"
			"<p>Copyright &copy; 2026 - F.Berrouet - "
			"<a href='mailto:frederic.berrouet@gmail.com'>frederic.berrouet@gmail.com</a><br>"
			"<a href='https://github.com/berrfred/Py6530'>https://github.com/berrfred/Py6530</a></p>"
			"<p>This program is free software, released under the terms of the <br>"
			"<b>GNU General Public License v3.0 (GPLv3)</b>.</p>"
		)
		info_label.setOpenExternalLinks(True)
		info_label.setWordWrap(True)
		right_layout.addWidget(info_label)
		right_layout.addStretch()

		btn_box = QDialogButtonBox(QDialogButtonBox.Ok)
		btn_box.accepted.connect(dlg.accept)
		right_layout.addWidget(btn_box)

		main_layout.addLayout(right_layout, 1)
		
		# Centra il dialogo rispetto alla finestra principale anche su GNOME
		center = self.mapToGlobal(self.rect().center())
		dlg_geo = dlg.frameGeometry()
		dlg.move(center.x() - dlg_geo.width() / 2, center.y() - dlg_geo.height() / 2)
		dlg.exec()

	def _send_aid_to_active_tab(self, aid: int):
		widget = self.tabs.currentWidget()
		if isinstance(widget, SessionTab):
			widget._handle_special_key("AID", aid)
			widget.terminal.canvas.setFocus()

	def toggle_scale_to_fit(self, checked: bool):
		for i in range(self.tabs.count()):
			widget = self.tabs.widget(i)
			if isinstance(widget, SessionTab):
				widget.terminal.set_scale_to_fit(checked)
		tab = self.tabs.currentWidget()
		if isinstance(tab, SessionTab):
			tab.terminal.canvas.setFocus()

	def _create_session_tab(self, cfg: dict, file_path: str = None):
		initial_history = cfg.get("history", [])
		tab = SessionTab(
			host=cfg["host"],
			port=cfg["port"],
			username=cfg["username"],
			password=cfg.get("password"),
			key_path=cfg.get("key_path"),
			passphrase=cfg.get("passphrase"),
			debug_dump=cfg.get("debug_dump", False),
			initial_history=initial_history
		)
		tab.session_config = {
			"host": cfg["host"],
			"port": cfg["port"],
			"username": cfg["username"],
			"key_path": cfg.get("key_path", ""),
			"debug_dump": cfg.get("debug_dump", False),
			"history": list(initial_history)
		}
		tab.saved_file_path = file_path

		tab_title = f"{cfg['username']}@{cfg['host']}"
		tab.terminal.set_scale_to_fit(self.act_scale_fit.isChecked())
		tab.connection_state_changed.connect(self._update_connection_actions)
		idx = self.tabs.addTab(tab, tab_title)
		self.tabs.setCurrentIndex(idx)
		self._update_connection_actions()
		tab.terminal.canvas.setFocus()

	def _update_connection_actions(self, _state=None):
		"""Abilita/disabilita Connect e Disconnect in base allo stato della scheda attiva."""
		tab = self.tabs.currentWidget()
		if tab is None:
			self.act_connect.setEnabled(False)
			self.act_disconnect.setEnabled(False)
			return
		connected = getattr(tab, "is_connected", False)
		self.act_connect.setEnabled(not connected)
		self.act_disconnect.setEnabled(connected)

	def connect_current_session(self):
		"""Riconnette la scheda corrente se disconnessa."""
		tab = self.tabs.currentWidget()
		if tab is None or getattr(tab, "is_connected", False):
			return
		# Riapre il dialogo precompilato e riconnette la scheda corrente
		self.open_connect_dialog(existing_tab=tab)

	def disconnect_current_session(self):
		"""Disconnette la sessione SSH della scheda attiva mantenendo aperto il tab."""
		tab = self.tabs.currentWidget()
		if tab and getattr(tab, "is_connected", False):
			tab.disconnect_session()
			self._update_connection_actions()

	def open_connect_dialog(self, prefill_cfg: dict = None, file_path: str = None, existing_tab=None):
		if existing_tab is not None and prefill_cfg is None:
			prefill_cfg = getattr(existing_tab, "config", None)
			file_path = getattr(existing_tab, "file_path", None)

		dialog = LoginDialog(self)
		if prefill_cfg:
			dialog.host_input.setText(prefill_cfg.get("host", ""))
			dialog.port_input.setText(str(prefill_cfg.get("port", 22)))
			dialog.user_input.setText(prefill_cfg.get("username", ""))
			dialog.key_input.setText(prefill_cfg.get("key_path", ""))
			dialog.dump_checkbox.setChecked(bool(prefill_cfg.get("debug_dump", False)))

		if dialog.exec():
			cfg = dialog.get_config()
			if not cfg["host"] or not cfg["username"]:
				QMessageBox.warning(self, "Missing data", "Insert at least Host and Username.")
				return
			if prefill_cfg and "history" in prefill_cfg:
				cfg["history"] = prefill_cfg["history"]

			if existing_tab is not None:
				existing_tab.reconnect(cfg)
				self._update_connection_actions()
			else:
				self._create_session_tab(cfg, file_path=file_path)

	def open_session_file(self):
		file_path, _ = QFileDialog.getOpenFileName(
			self,
			"Open 6530 session profile",
			"",
			"6530 Session Profile (*.6530 *.json);;All Files (*)"
		)
		if not file_path:
			return
		
		try:
			with open(file_path, "r", encoding="utf-8") as f:
				cfg = json.load(f)
			self.open_connect_dialog(prefill_cfg=cfg, file_path=file_path)
		except Exception as e:
			QMessageBox.critical(self, "Opening Error", f"Unable to open file:\n{e}")

	def save_session_file(self):
		tab = self.tabs.currentWidget()
		if not isinstance(tab, SessionTab):
			QMessageBox.information(self, "No Session", "First open a connection to save it.")
			return
		
		file_path = getattr(tab, "saved_file_path", None)
		if not file_path:
			self.save_session_file_as()
			return
		
		self._write_session_to_file(tab, file_path)

	def save_session_file_as(self):
		tab = self.tabs.currentWidget()
		if not isinstance(tab, SessionTab):
			QMessageBox.information(self, "No Session", "First open a connection to save it.")
			return
		
		default_name = f"{tab.session_config['username']}@{tab.session_config['host']}.6530"
		file_path, _ = QFileDialog.getSaveFileName(
			self,
			"Save 6530 session profile",
			default_name,
			"6530 Session Profile (*.6530 *.json);;All Files (*)"
		)
		if not file_path:
			return
		
		self._write_session_to_file(tab, file_path)

	def _write_session_to_file(self, tab: SessionTab, file_path: str) -> bool:
		try:
			tab.session_config["history"] = list(tab._cmd_history)
			with open(file_path, "w", encoding="utf-8") as f:
				json.dump(tab.session_config, f, indent=2)
			tab.saved_file_path = file_path
			tab._history_dirty = False
			return True
		except Exception as e:
			QMessageBox.critical(self, "Saving Error", f"Unable to save file:\n{e}")
			return False

	def _confirm_save_tab(self, tab: SessionTab) -> bool:
		"""
		Se lo storico comandi della scheda è stato modificato, chiede conferma
		prima della chiusura. Restituisce True se si può procedere a chiudere.
		"""
		if not isinstance(tab, SessionTab) or not getattr(tab, "_history_dirty", False):
			return True

		tab_label = f"{tab.session_config['username']}@{tab.session_config['host']}"
		reply = QMessageBox.question(
			self,
			"Save command history",
			f"Do you want to save the command history for session {tab_label}?",
			QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
			QMessageBox.Yes
		)

		if reply == QMessageBox.Cancel:
			return False

		if reply == QMessageBox.Yes:
			file_path = getattr(tab, "saved_file_path", None)
			if file_path:
				return self._write_session_to_file(tab, file_path)
			default_name = f"{tab.session_config['username']}@{tab.session_config['host']}.6530"
			chosen_path, _ = QFileDialog.getSaveFileName(
				self,
				"Save 6530 session profile and command history",
				default_name,
				"6530 Session Profile (*.6530 *.json);;All Files (*)"
			)
			if not chosen_path:
				return False
			return self._write_session_to_file(tab, chosen_path)

		return True

	def _on_tab_changed(self, index: int):
		self._update_empty_background()
		widget = self.tabs.widget(index)
		if widget:
			widget.terminal.canvas.setFocus()
			self.update_fkey_context(getattr(widget, "_active_fkey_map", None))
		else:
			self.update_fkey_context(None)

	def close_tab(self, index: int):
		widget = self.tabs.widget(index)
		if isinstance(widget, SessionTab):
			if not self._confirm_save_tab(widget):
				return
			widget.close_session()
		self.tabs.removeTab(index)
		self._update_empty_background()

	def closeEvent(self, event):
		for i in range(self.tabs.count()):
			widget = self.tabs.widget(i)
			if isinstance(widget, SessionTab):
				self.tabs.setCurrentIndex(i)
				if not self._confirm_save_tab(widget):
					event.ignore()
					return
		
		for i in range(self.tabs.count()):
			widget = self.tabs.widget(i)
			if widget:
				widget.close_session()
		event.accept()
