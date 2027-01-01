import re

from PySide6.QtCore import (Qt, QTimer, Signal)
from PySide6.QtWidgets import (QApplication, QMessageBox, QVBoxLayout, QWidget)

from core.parser_6530 import (Cell, Engine6530)
from core.ssh_client import NonStopSSHClient
from ui.terminal_view import TerminalWidget

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- Function Keys tooltips
#-------------------------------------------------------------------------------------------------------------------------------------------

# Gestione tasti con tooltip
EDIT_FKEY_MAP = {
    0x40: "Page Up",
    0x41: "Page Down",
    0x42: "Back 8 lines",
    0x43: "Ahead 8 lines",
    0x44: "Insert 1 line",
    0x45: "Cut 1 line",
    0x46: "Get line",
    0x47: "Copy line",
    0x48: "Break line",
    0x49: "Join line",
    
    0x60: "BOF",
    0x61: "EOF",
    0x62: "Back 1 line",
    0x63: "Ahead 1 line",
    0x64: "Insert page",
    0x65: "Cut page",
    0x66: "Get page",
    0x67: "Copy page",
    0x6B: "Insert col",
    0x6F: "Exit",
}
SYSBUSY_FKEY_MAP = {
    0x40: ("Process", "Process"),
    0x41: ("CPU", "CPU"),
    0x6F: ("Exit", "Exit"),
}
TEDIT_FKEY_MAP = {
    0x40: ("Cmd", "Command"),
    0x41: ("EOLine", "End of line"),
    0x42: ("Line", "Insert / Split line"),
    0x43: ("Mark", "Mark block"),
    0x44: ("Goto", "Go to line"),
    0x45: ("Window", "Window"),
    0x46: ("Region", "Region"),
    0x47: ("Define", "Define"),
    0x48: ("Note", "Notebook"),
    0x49: ("Retr", "Retrieve"),
    0x4A: ("FNext", "Find next"),
    0x4B: ("Search", "Search"),
    0x4C: ("Tab", "Tab"),
    0x4D: ("Undo", "Undo"),
    0x4E: ("Help", "Help"),
    0x4F: ("Cancel", "Cancel"),

    0x60: ("Open", "Open file"),
    0x61: ("Align", "Align"),
    0x62: ("Copy", "Copy block"),
    0x63: ("Move", "Move block"),
    0x64: ("Insert", "Insert"),
    0x65: ("Delete", "Delete"),
    0x66: ("PgBack", "Page back"),
    0x67: ("PgFrwd", "Page forward"),
    0x68: ("Prev", "Previous"),
    0x69: ("LCase", "Lowercase"),
    0x6A: ("FPrev", "Find previous"),
    0x6B: ("Replace", "Replace"),
    0x6C: ("Backtab", "Back tab"),
    0x6D: ("Redo", "Redo"),
    0x6E: ("Options", "Options"),
    0x6F: ("Exit", "Exit"),
}

# Gestione inversa dei tasti per auto-update in base a quanto ricevuto da STN
FKEY_NAME_TO_AID = {
	**{f"F{i}": 0x40 + i - 1 for i in range(1, 17)},
	**{f"SF{i}": 0x60 + i - 1 for i in range(1, 17)},
}

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- GUI Session Tab
#-------------------------------------------------------------------------------------------------------------------------------------------
class SessionTab(QWidget):
	host_data_received = Signal(str)
	ssh_status_received = Signal(str, str)
	connection_state_changed = Signal(bool)
	
	def __init__(self, host: str, port: int, username: str, password=None, key_path=None, passphrase=None, debug_dump=False, initial_history=None):
		super().__init__()
		self.is_connected = False
		self.config = {
			"host": host,
			"port": port,
			"username": username,
			"key_path": key_path or "",
			"debug_dump": debug_dump,
		}
		self.engine = Engine6530()
		self.host_data_received.connect(self._on_host_data, Qt.QueuedConnection)
		self.ssh_status_received.connect(self._on_ssh_status, Qt.QueuedConnection)
		self.ssh_client = NonStopSSHClient(
			on_data_callback=lambda s: self.host_data_received.emit(s),
			on_status_callback=lambda st, msg: self.ssh_status_received.emit(st, msg),
			debug_dump=debug_dump
		)
		self.engine.on_send_response_callback = self.ssh_client.send
		self.engine.on_bell_callback = QApplication.beep
		self.engine.on_status_line_callback = self._on_status_line
		self._active_fkey_map = None

		# Stato buffer linea e storico comandi (Command Recall stile MR-Win6530)
		self._line_buffer = ""
		self._line_cursor = 0
		self._h_scroll = 0
		self._sel_anchor = None
		self._filter_prefix = ""
		self._cmd_history = list(initial_history) if initial_history else []
		self._history_dirty = False
		self._filtered_history = []
		self._history_index = -1
		self._history_browsing = False
		self._prompt_abs_r = 0
		self._prompt_c = 0
		self._prev_rendered_span = 0

		layout = QVBoxLayout(self)
		layout.setContentsMargins(0, 0, 0, 0)
		self.terminal = TerminalWidget(self.engine, self._handle_user_input, self._handle_special_key)
		self.engine.on_update_callback = self.terminal.refresh
		self.terminal.on_history_item_chosen = self._apply_history_choice
		layout.addWidget(self.terminal)

		QTimer.singleShot(0, lambda: self.ssh_client.start(host, port, username, password, key_path, passphrase))

	def _on_ssh_status(self, status: str, detail: str):
		"""Gestisce i cambi di stato SSH nel thread principale Qt."""
		if status == "CONNECTED":
			self.is_connected = True
			self.connection_state_changed.emit(True)
		elif status == "DISCONNECTED":
			self.is_connected = False
			self.connection_state_changed.emit(False)
		elif status == "ERROR":
			self.is_connected = False
			self.connection_state_changed.emit(False)
			QMessageBox.warning(self, "Connection Error", f"SSH connection failed:\n{detail}")
			main_win = self.window()
			if hasattr(main_win, "open_connect_dialog"):
				QTimer.singleShot(0, lambda: main_win.open_connect_dialog(existing_tab=self))

	def disconnect_session(self):
		"""Chiude manualmente la sessione SSH corrente mantenendo aperta la scheda."""
		self.ssh_client.close()
		self.is_connected = False
		self.connection_state_changed.emit(False)

	def reconnect(self, cfg: dict):
		"""Riconnette la scheda corrente con i nuovi parametri dal LoginDialog."""
		if self.is_connected:
			self.ssh_client.close()
		self.config.update({
			"host": cfg.get("host", self.config["host"]),
			"port": cfg.get("port", self.config["port"]),
			"username": cfg.get("username", self.config["username"]),
			"key_path": cfg.get("key_path", ""),
			"debug_dump": cfg.get("debug_dump", False),
		})
		self.ssh_client.debug_dump = self.config["debug_dump"]
		self.ssh_client.start(
			self.config["host"],
			self.config["port"],
			self.config["username"],
			password=cfg.get("password"),
			key_path=cfg.get("key_path"),
			passphrase=cfg.get("passphrase"),
		)

	def _on_host_data(self, text: str):
		"""Riceve dati dall'host, aggiorna il parser e memorizza l'inizio del prompt."""
		if not self.is_connected and self.ssh_client.conn is not None:
			self.is_connected = True
			self.connection_state_changed.emit(True)
		
		#print("FEED:", len(text))
		if self._history_browsing or self._prev_rendered_span > 0:
			self._history_browsing = False
			self._line_buffer = ""
			self._line_cursor = 0
			self._render_line_buffer()
		self.terminal.hide_history_popup()
		self._line_buffer = ""
		self._line_cursor = 0
		self._sel_anchor = None
		self.terminal.canvas.clear_selection()
		self._h_scroll = 0
		self._filter_prefix = ""
		self._history_index = -1
		self._prev_rendered_span = 0
		
		prev_mode = self.engine.mode
		self.engine.feed(text)
		
		self._prompt_abs_r = len(self.engine.scrollback) + self.engine.cursor_r
		self._prompt_c = self.engine.cursor_c
		self._sync_fkey_context()

	def _on_status_line(self, status_text: str):
		"""Aggiorna la riga di stato host (ESC o) e rileva il contesto tasti funzione (SYSBUSY / TEDIT)."""
		clean_text = status_text.strip()
		#if hasattr(self.terminal_view, "lbl_host_status"):
		#	self.terminal_view.lbl_host_status.setText(clean_text)

		if "F1 Process" in clean_text and "F2 CPU" in clean_text:
			self._apply_fkey_context(SYSBUSY_FKEY_MAP)
		elif any(marker in clean_text for marker in ("(BOF)", "(EOF)", "1)")):
			if self._active_fkey_map is not TEDIT_FKEY_MAP:
				self._apply_fkey_context(TEDIT_FKEY_MAP)

	def _sync_fkey_context(self):
		"""Aggiorna tooltip e abilitazione dei 32 tasti funzione in base al contenuto corrente dello schermo."""
		if self.engine.mode == "BLOCK":
			rows_to_scan = self.engine.grid[-4:]
		else:
			rows_to_scan = (list(self.engine.scrollback) + self.engine.grid)[-5:]

		parsed = {}
		# Estrae coppie tipo F1=TACL, SF3=A-Event, F1-Continue, SF16-Exit dalle righe inferiori (20..23)
		pattern = re.compile(r'\b(S?F(?:1[0-6]|[1-9]))\s*[=-]\s*([^\s=-][^\s]*(?:\s+(?!S?F(?:1[0-6]|[1-9])\s*[=-])[^\s]+)*)')
		for row in rows_to_scan:
			line = "".join(c.char for c in row)
			for match in pattern.finditer(line):
				key_name = match.group(1).upper()
				desc = match.group(2).strip()
				if desc:
					aid = FKEY_NAME_TO_AID.get(key_name)
					if aid is not None:
						parsed[aid] = desc

		if len(parsed) >= 2:
			if parsed != self._active_fkey_map:
				self._apply_fkey_context(parsed)
		elif self.engine.mode == "BLOCK":
			if self._active_fkey_map is SYSBUSY_FKEY_MAP:
				return
			row0 = "".join(c.char for c in self.engine.grid[0])
			status = getattr(self.engine, "status_line", "")
			is_tedit = (
				"(BOF)" in status
				or "(EOF)" in status
				or "Do you really want to exit?" in row0
				or (self._active_fkey_map is TEDIT_FKEY_MAP and self.engine.protect_mode)
			)

			if is_tedit:
				if self._active_fkey_map is not TEDIT_FKEY_MAP:
					self._apply_fkey_context(TEDIT_FKEY_MAP)
			elif not self.engine.protect_mode:
				if "VIEWSYS" in row0:
					if self._active_fkey_map is not None:
						self._apply_fkey_context(None)
				elif self._active_fkey_map is not EDIT_FKEY_MAP:
					self._apply_fkey_context(EDIT_FKEY_MAP)
			else:
				self._apply_fkey_context(None)
		elif self._active_fkey_map is not None:
			self._apply_fkey_context(None)

	def _apply_fkey_context(self, context_map: dict | None):
		"""Aggiorna tooltip e abilitazione dei pulsanti nella MainWindow per questa tab."""
		self._active_fkey_map = context_map
		main_win = self.window()
		if hasattr(main_win, "update_fkey_context"):
			main_win.update_fkey_context(context_map)

	def _sync_prompt_anchor(self):
		"""Se _line_buffer è vuoto, aggiorna le coordinate di partenza del prompt."""
		if not self._line_buffer and not self._history_browsing and self._prev_rendered_span == 0:
			self._prompt_abs_r = len(self.engine.scrollback) + self.engine.cursor_r
			self._prompt_c = self.engine.cursor_c

	def _refresh_history_popup(self):
		"""Filtra lo storico in base a _filter_prefix e aggiorna il popup a sfondo bianco."""
		if not self._history_browsing or not self._cmd_history:
			self._filtered_history = []
			self.terminal.hide_history_popup()
			return

		prefix_low = self._filter_prefix.lower()
		if prefix_low:
			self._filtered_history = [c for c in self._cmd_history if c.lower().startswith(prefix_low)]
		else:
			self._filtered_history = list(self._cmd_history)

		if not self._filtered_history:
			self.terminal.hide_history_popup()
			return

		# Aggiorna subito la scrollbar prima di calcolare le coordinate Y del popup
		self.terminal.sync_scrollbar(keep_bottom=True)

		cols = self.engine.cols
		#cmd_rows = ((self._prompt_c + max(1, len(self._line_buffer)) - 1) // cols) + 1
		self.terminal.update_history_popup(
			items=self._filtered_history,
			selected_index=self._history_index,
			prompt_abs_r=self._prompt_abs_r,
			prompt_c=self._prompt_c,
			cmd_rows=1
		)

	def _apply_history_choice(self, cmd: str):
		"""Applica un comando cliccato nel popup storico."""
		self._line_buffer = cmd
		self._line_cursor = len(cmd)
		if cmd in self._filtered_history:
			self._history_index = self._filtered_history.index(cmd)
		self._render_line_buffer()
		self._refresh_history_popup()
		self.terminal.refresh()
		
	def _render_line_buffer(self):
		"""
		Ridisegna _line_buffer su una singola riga a partire da (_prompt_abs_r, _prompt_c)
		con scorrimento orizzontale esteso all'intera larghezza fisica del terminale (stile MR-Win6530)
		il comando resta su una riga durante l'editing e va a capo su più righe solo su Invio.
		"""
		cols = self.engine.cols
		rows = self.engine.rows
		vis_cols = self.terminal.canvas.visible_cols
		grid_avail_w = max(1, cols - self._prompt_c)
		phys_avail_w = max(grid_avail_w, vis_cols - self._prompt_c)

		if not self._history_browsing:
			self._h_scroll = 0
			self.terminal.extra_edit_text = ""
			self.terminal.logical_edit_col = None
			sb_len = len(self.engine.scrollback)
			for i in range(grid_avail_w):
				c = self._prompt_c + i
				if self._prompt_abs_r < sb_len:
					self.engine.scrollback[self._prompt_abs_r][c] = Cell(char=' ', video_attr=0)
				else:
					gr = self._prompt_abs_r - sb_len
					if 0 <= gr < rows:
						self.engine.grid[gr][c] = Cell(char=' ', video_attr=0)
			self._prev_rendered_span = 0
			self.engine.cursor_r = max(0, min(rows - 1, self._prompt_abs_r - sb_len))
			self.engine.cursor_c = self._prompt_c
			return

		# Adatta lo scroll orizzontale rispetto alla larghezza fisica della finestra:
		# 1. Mantieni il cursore dentro la finestra visibile
		if self._line_cursor < self._h_scroll:
			self._h_scroll = self._line_cursor
		elif self._line_cursor >= self._h_scroll + phys_avail_w:
			self._h_scroll = self._line_cursor - phys_avail_w + 1

		# 2. Se si cancella da destra verso sinistra e ci sono caratteri nascosti a sinistra,
		#    fai scorrere il testo verso destra tenendo il cursore al margine finché tutto il testo non rientra
		max_scroll = max(0, len(self._line_buffer) - phys_avail_w + 1)
		if self._h_scroll > max_scroll:
			self._h_scroll = max_scroll

		visible_slice = self._line_buffer[self._h_scroll : self._h_scroll + phys_avail_w]
		self.terminal.extra_edit_text = visible_slice[grid_avail_w:]
		sb_len = len(self.engine.scrollback)

		for i in range(grid_avail_w):
			c = self._prompt_c + i
			ch = visible_slice[i] if i < len(visible_slice) else ' '
			cell = Cell(char=ch, video_attr=32)
			if self._prompt_abs_r < sb_len:
				self.engine.scrollback[self._prompt_abs_r][c] = cell
			else:
				gr = self._prompt_abs_r - sb_len
				if 0 <= gr < rows:
					self.engine.grid[gr][c] = cell

				self._prev_rendered_span = grid_avail_w

		# Sincronizza la selezione visiva (per disegno blu e Ctrl+C)
		sel = self._get_edit_selection()
		if sel:
			s_idx, e_idx = sel
			vis_s = max(0, s_idx - self._h_scroll)
			vis_e = min(phys_avail_w, e_idx - self._h_scroll) - 1
			if vis_s <= vis_e:
				grid_e = min(cols - 1, self._prompt_c + vis_e)
				if self._prompt_c + vis_s <= grid_e:
					self.terminal.canvas.sel_start = (self._prompt_abs_r, self._prompt_c + vis_s)
					self.terminal.canvas.sel_end = (self._prompt_abs_r, grid_e)
				else:
					self.terminal.canvas.sel_start = None
					self.terminal.canvas.sel_end = None

				if vis_e >= grid_avail_w:
					ex_s = max(0, vis_s - grid_avail_w)
					ex_e = vis_e - grid_avail_w
					self.terminal.extra_edit_sel_range = (ex_s, ex_e)
				else:
					self.terminal.extra_edit_sel_range = None
			else:
				self.terminal.canvas.sel_start = None
				self.terminal.canvas.sel_end = None
				self.terminal.extra_edit_sel_range = None
		else:
			self.terminal.extra_edit_sel_range = None

		vis_cursor_offset = self._line_cursor - self._h_scroll
		self.engine.cursor_r = max(0, min(rows - 1, self._prompt_abs_r - sb_len))
		self.engine.cursor_c = min(vis_cols - 1, self._prompt_c + vis_cursor_offset)
		self.terminal.logical_edit_col = self._prompt_c + self._line_cursor + 1

	def _handle_user_input(self, data: str):
		# 1. Modalità BLOCK MODE (es. EDIT ...; xvs f / maschere Pathway)
		if self.engine.mode == "BLOCK":
			for ch in data:
				if ch == '\r':
					if self.engine.protect_mode:
						if getattr(self.engine, "_has_fs_fields", False):
							payload = self.engine.build_block_submit(aid_code=0x56)
							self.ssh_client.send(payload)
						else:
							self.engine.tab_next_field(backwards=False)
					else:
						# In Unprotected Block Mode (EDIT), Enter porta il cursore a colonna 0 della riga successiva
						self.engine.cursor_r = (self.engine.cursor_r + 1) % self.engine.rows
						self.engine.cursor_c = 0
				elif ch == '\b':
					self.engine.backspace_block_char()
				elif ord(ch) < 0x20:
					if ch == '\x19' and not self.ssh_client.remote_echo:
						self.engine.feed('EOF!\r\n')
					self.ssh_client.send(ch)
				elif ord(ch) >= 0x20:
					self.engine.write_block_char(ch)
			self.terminal.refresh()
			return

		# 2. Modalità CONVERSATIONAL con eco remoto attivo (es. password STN o prompt TEDIT "File:")
		if self.ssh_client.remote_echo:
			self.ssh_client.send(data)
			return

		# 3. Modalità 6530-Line / TACL (ingresso immediato in Command Recall su digitazione)
		self._sync_prompt_anchor()

		for ch in data:
			if ch == '\r':
				self.terminal.hide_history_popup()
				cmd_to_send = self._line_buffer
				
				self._sel_anchor = None
				self.terminal.canvas.clear_selection()

				# Ripulisce l'area chiara a riga singola e stampa il comando completo (anche multiriga)
				self._history_browsing = False
				self._line_buffer = ""
				self._line_cursor = 0
				self._h_scroll = 0
				self._render_line_buffer()

				if cmd_to_send.strip():
					if cmd_to_send in self._cmd_history:
						self._cmd_history.remove(cmd_to_send)
					self._cmd_history.append(cmd_to_send)
					if len(self._cmd_history) > 200:
						self._cmd_history = self._cmd_history[-200:]
					self._history_dirty = True

				self.engine.feed(cmd_to_send + '\r\n')

				self._filter_prefix = ""
				self._history_index = -1
				self._prev_rendered_span = 0
				self._prompt_abs_r = len(self.engine.scrollback) + self.engine.cursor_r
				self._prompt_c = self.engine.cursor_c

				self.ssh_client.send(cmd_to_send + '\r')

			elif ch == '\b':
				if self._delete_edit_selection():
					self.terminal.canvas.clear_selection()
					self._filter_prefix = self._line_buffer
					self._history_index = -1
					if not self._line_buffer:
						self._history_browsing = False
					self._render_line_buffer()
					self._refresh_history_popup()
				elif self._line_cursor > 0:
					self._line_buffer = (
						self._line_buffer[:self._line_cursor - 1]
						+ self._line_buffer[self._line_cursor:]
					)
					self._line_cursor -= 1
					self._filter_prefix = self._line_buffer
					self._history_index = -1
					if not self._line_buffer:
						self._history_browsing = False
					self._render_line_buffer()
					self._refresh_history_popup()


			elif ch == '\x1b':
				# Esc annulla la riga corrente, chiude il popup e rimuove lo sfondo chiaro
				self._sel_anchor = None
				self.terminal.canvas.clear_selection()
				self.terminal.hide_history_popup()
				self._history_browsing = False
				self._history_index = -1
				self._line_buffer = ""
				self._line_cursor = 0
				self._h_scroll = 0
				self._filter_prefix = ""
				self._render_line_buffer()

			elif ord(ch) < 32:
				if ch == '\x19' and not self.ssh_client.remote_echo:
					self.engine.feed('EOF!\r\n')
				self.ssh_client.send(ch)

			else:
				# Se c'è del testo selezionato con Shift, lo sovrascrive con il nuovo carattere
				if self._delete_edit_selection():
					self.terminal.canvas.clear_selection()

				# Appena si digita qualcosa si entra subito in Command Recall (sfondo chiaro + popup filtrato)
				self._history_browsing = True
				self._line_buffer = (
					self._line_buffer[:self._line_cursor]
					+ ch
					+ self._line_buffer[self._line_cursor:]
				)
				self._line_cursor += 1
				self._filter_prefix = self._line_buffer
				self._history_index = -1
				self._render_line_buffer()
				self._refresh_history_popup()

		self.terminal.refresh()

	def _handle_special_key(self, action: str, param: int = 0):
		"""Gestisce F1..F16 (AID), frecce direzionali, Home, End, Canc e Tab."""
		if action == "AID":
			self.terminal.hide_history_popup()
			if self.engine.mode == "BLOCK":
				payload = self.engine.build_block_submit(aid_code=param)
			else:
				payload = (
					f"\x01{chr(param)}"
					f"{chr(self.engine.cursor_r + 0x20)}"
					f"{chr(self.engine.cursor_c + 0x20)}\r"
				)
			self.ssh_client.send(payload)

		elif action == "TAB":
			if self.engine.mode == "BLOCK":
				if not (self.engine.protect_mode and not self.engine.has_unprotected_fields()):
					self.engine.tab_next_field(backwards=bool(param))
			else:
				self._handle_user_input("\t")

		elif action == "HOME":
			is_shift = bool(param)
			if self.engine.mode == "BLOCK":
				row0 = "".join(c.char for c in self.engine.grid[0])
				is_tedit = (
					self._active_fkey_map is TEDIT_FKEY_MAP
					and "Do you really want to exit?" not in row0
				)
				if self.engine.protect_mode and not is_tedit:
					r, c = self.engine.cursor_r, self.engine.cursor_c
					start_c = c
					while start_c > 0 and not self.engine.grid[r][start_c - 1].is_protected:
						start_c -= 1
					self.engine.cursor_c = start_c
				elif is_tedit:
					# In TEDIT col 0 è il delimitatore protetto: inizio utile è (0, 1)
					self.engine.cursor_r = 0
					self.engine.cursor_c = 1 if self.engine.grid[0][0].is_protected else 0
				else:
					self.engine.cursor_r = 0
					self.engine.cursor_c = 0
			elif not self.ssh_client.remote_echo:
				self._sync_prompt_anchor()
				if is_shift:
					if self._sel_anchor is None:
						self._sel_anchor = self._line_cursor
				else:
					self._sel_anchor = None
					self.terminal.canvas.clear_selection()
				self._line_cursor = 0
				self._render_line_buffer()

		elif action == "END":
			is_shift = bool(param)
			if self.engine.mode == "BLOCK":
				row0 = "".join(c.char for c in self.engine.grid[0])
				is_tedit = (
					self._active_fkey_map is TEDIT_FKEY_MAP
					and "Do you really want to exit?" not in row0
				)
				if self.engine.protect_mode and not is_tedit:
					r, c = self.engine.cursor_r, self.engine.cursor_c
					start_c = c
					while start_c > 0 and not self.engine.grid[r][start_c - 1].is_protected:
						start_c -= 1
					end_c = c
					while (
						end_c + 1 < self.engine.cols
						and not self.engine.grid[r][end_c + 1].is_protected
					):
						end_c += 1
					last_char_c = start_c
					for k in range(end_c, start_c - 1, -1):
						if self.engine.grid[r][k].char != ' ':
							last_char_c = min(end_c, k + 1)
							break
					self.engine.cursor_c = last_char_c
				else:
					def _row_end_col(r_idx: int) -> int:
						row_cells = self.engine.grid[r_idx]
						min_c = 1 if (is_tedit and row_cells[0].is_protected) else 0
						last_c = min_c - 1
						for c in range(self.engine.cols - 1, min_c - 1, -1):
							if row_cells[c].char != ' ':
								last_c = c
								break
						return min(self.engine.cols - 1, last_c + 1)

					target_c = _row_end_col(self.engine.cursor_r)
					if self.engine.cursor_c != target_c:
						self.engine.cursor_c = target_c
					elif self.engine.cursor_r < self.engine.rows - 1:
						self.engine.cursor_r += 1
						self.engine.cursor_c = _row_end_col(self.engine.cursor_r)
			elif not self.ssh_client.remote_echo:
				self._sync_prompt_anchor()
				if is_shift:
					if self._sel_anchor is None:
						self._sel_anchor = self._line_cursor
				else:
					self._sel_anchor = None
					self.terminal.canvas.clear_selection()
				self._line_cursor = len(self._line_buffer)
				self._render_line_buffer()

		elif action == "DEL":
			if self.engine.mode == "BLOCK":
				self.engine.delete_block_char()
				self.terminal.refresh()
			elif not self.ssh_client.remote_echo:
				self._sync_prompt_anchor()
				if self._delete_edit_selection():
					self.terminal.canvas.clear_selection()
					self._filter_prefix = self._line_buffer
					self._history_index = -1
					if not self._line_buffer:
						self._history_browsing = False
					self._render_line_buffer()
					self._refresh_history_popup()
				elif self._line_cursor < len(self._line_buffer):
					self._line_buffer = (
						self._line_buffer[:self._line_cursor]
						+ self._line_buffer[self._line_cursor + 1:]
					)
					self._filter_prefix = self._line_buffer
					self._history_index = -1
					if not self._line_buffer:
						self._history_browsing = False
					self._render_line_buffer()
					self._refresh_history_popup()

		elif action == "DEL_LINE":
			if self.engine.mode == "BLOCK":
				self.engine.delete_block_line()
				self.terminal.refresh()

		elif action == "INS":
			if self.engine.mode == "BLOCK":
				self.engine.insert_block_space()
				self.terminal.refresh()

		elif action == "INS_LINE":
			if self.engine.mode == "BLOCK":
				self.engine.insert_block_line()
				self.terminal.refresh()

		elif action == "MOVE":
			dr, dc = param[0], param[1]
			is_shift = param[2] if len(param) > 2 else False
			if self.engine.mode == "BLOCK":
				if not (self.engine.protect_mode and not self.engine.has_unprotected_fields()):
					self.engine.move_cursor(dr, dc)
			elif not self.ssh_client.remote_echo:
				# Modalità 6530-Line: Freccia Su/Giù scorre lo storico; Freccia Sx/Dx muove nel comando
				self._sync_prompt_anchor()
				
				if dr == -1:  # Freccia Su -> comando precedente nello storico filtrato
					self._sel_anchor = None
					self.terminal.canvas.clear_selection()
					self._history_browsing = True
					if not self._filtered_history:
						self._refresh_history_popup()
					if self._filtered_history:
						if self._history_index == -1:
							self._history_index = len(self._filtered_history) - 1
						elif self._history_index > 0:
							self._history_index -= 1
						self._line_buffer = self._filtered_history[self._history_index]
						self._line_cursor = len(self._line_buffer)
					self._render_line_buffer()
					self._refresh_history_popup()

				elif dr == 1:  # Freccia Giù -> comando successivo nello storico filtrato
					self._sel_anchor = None
					self.terminal.canvas.clear_selection()
					self._history_browsing = True
					if not self._filtered_history:
						self._refresh_history_popup()
					if self._filtered_history:
						if self._history_index == -1:
							self._history_index = 0
							self._line_buffer = self._filtered_history[self._history_index]
						elif self._history_index < len(self._filtered_history) - 1:
							self._history_index += 1
							self._line_buffer = self._filtered_history[self._history_index]
						else:
							self._history_index = -1
							self._line_buffer = self._filter_prefix
						self._line_cursor = len(self._line_buffer)
					self._render_line_buffer()
					self._refresh_history_popup()

				elif dc == -1:  # Freccia Sinistra -> sposta cursore nel comando
					if is_shift:
						if self._sel_anchor is None:
							self._sel_anchor = self._line_cursor
					else:
						self._sel_anchor = None
						self.terminal.canvas.clear_selection()
					if self._line_cursor > 0:
						self._line_cursor -= 1
						self._render_line_buffer()

				elif dc == 1:  # Freccia Destra -> sposta cursore nel comando
					if is_shift:
						if self._sel_anchor is None:
							self._sel_anchor = self._line_cursor
					else:
						self._sel_anchor = None
						self.terminal.canvas.clear_selection()
					if self._line_cursor < len(self._line_buffer):
						self._line_cursor += 1
						self._render_line_buffer()
			else:
				seq_map = {(-1, 0): "\x1bA", (1, 0): "\x1bB", (0, 1): "\x1bC", (0, -1): "\x1bD"}
				if (dr, dc) in seq_map:
					self.ssh_client.send(seq_map[(dr, dc)])

		elif action.startswith("CLICK_CONV:"):
			if self.engine.mode == "CONV" and not self.ssh_client.remote_echo:
				_, r_str, c_str = action.split(":")
				r, c = int(r_str), int(c_str)
				self._sync_prompt_anchor()
				if r == self.engine.cursor_r and c >= self._prompt_c:
					self._sel_anchor = None
					self.terminal.canvas.clear_selection()
					self._line_cursor = min(len(self._line_buffer), c - self._prompt_c)
					if self._line_buffer:
						self._history_browsing = True
					self._render_line_buffer()

		self.terminal.refresh()

	def _get_edit_selection(self):
		"""Restituisce (start_idx, end_idx) escluso end_idx della selezione nella riga di editing, oppure None."""
		if self._sel_anchor is None or self._sel_anchor == self._line_cursor:
			return None
		return (min(self._sel_anchor, self._line_cursor), max(self._sel_anchor, self._line_cursor))

	def _delete_edit_selection(self) -> bool:
		"""Se c'è una selezione attiva nella riga di editing, la cancella e riporta il cursore all'inizio."""
		sel = self._get_edit_selection()
		self._sel_anchor = None
		if not sel:
			return False
		s, e = sel
		self._line_buffer = self._line_buffer[:s] + self._line_buffer[e:]
		self._line_cursor = s
		return True

	def clear_screen(self):
		"""Pulisce lo schermo attivo e lo storico (scrollback) della sessione."""
		self.terminal.hide_history_popup()
		self.engine.scrollback.clear()
		self.engine.grid = self.engine._make_empty_grid()
		self.engine.cursor_r = 0
		self.engine.cursor_c = 0
		self.engine.current_video_attr = 0
		self._line_buffer = ""
		self._line_cursor = 0
		self._filter_prefix = ""
		self._history_index = -1
		self._history_browsing = False
		self._prev_rendered_span = 0
		self._prompt_abs_r = 0
		self._prompt_c = 0
		self.terminal.canvas.clear_selection()
		self.terminal.refresh(keep_bottom=True)

	def send_break(self):
		"""Invia il segnale di Break (ETX 0x03) all'host Tandem NonStop."""
		self.terminal.hide_history_popup()
		self._line_buffer = ""
		self._line_cursor = 0
		self._filter_prefix = ""
		self._history_index = -1
		self._history_browsing = False
		self._prev_rendered_span = 0
		self.ssh_client.send('\x03')
		self.terminal.refresh(keep_bottom=True)

	def close_session(self):
		self.ssh_client.close()
