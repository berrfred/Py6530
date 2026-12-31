import time

from PySide6.QtCore import (Qt, QPoint, QTimer)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget, QScrollBar, QVBoxLayout, QWidget)
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QFontMetricsF, QPainter)

from ui.utils import TangoColor

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- Common formatting (colors, fonts, keys, ecc.)
#-------------------------------------------------------------------------------------------------------------------------------------------

# Mappa indice base (0..11) dei 12 tasti funzione fisici
FKEY_INDEX_MAP = {
	Qt.Key_F1: 0, Qt.Key_F2: 1, Qt.Key_F3: 2, Qt.Key_F4: 3,
	Qt.Key_F5: 4, Qt.Key_F6: 5, Qt.Key_F7: 6, Qt.Key_F8: 7,
	Qt.Key_F9: 8, Qt.Key_F10: 9, Qt.Key_F11: 10, Qt.Key_F12: 11,
	Qt.Key_F13: 12, Qt.Key_F14: 13, Qt.Key_F15: 14, Qt.Key_F16: 15,
}

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- GUI Terminal
#-------------------------------------------------------------------------------------------------------------------------------------------
class TerminalCanvas(QWidget):
	
	COLOR_ALERT_FG = TangoColor.SCARLET_RED_LIGHT.qcolor
	COLOR_DEFAULT_BG = TangoColor.SLATE_DARK.qcolor
	COLOR_DEFAULT_FG = TangoColor.CHAMELEON_LIGHT.qcolor
	COLOR_DEFAULT_CS = TangoColor.ALUMINIUM_LIGHT.qcolor
	COLOR_DEFAULT_SEL_BG = TangoColor.BUTTER_MEDIUM.qcolor
	COLOR_DEFAULT_SEL_FG = TangoColor.SLATE_DARK.qcolor
	COLOR_DIM_BAR_BG = TangoColor.SLATE_MEDIUM.with_alpha(128)
	COLOR_DIM_BAR_FG = TangoColor.CHAMELEON_LIGHT.with_alpha(128)
	COLOR_PROTECTED_FG = TangoColor.CHAMELEON_LIGHT.qcolor
	COLOR_PROTECTED_DIM_UL_FG = TangoColor.SKY_BLUE_MEDIUM.qcolor
	COLOR_PROTECTED_CS = TangoColor.CHOCOLATE_LIGHT.qcolor
	COLOR_REV_HEADER_BG = TangoColor.SKY_BLUE_MEDIUM.qcolor
	COLOR_REV_HEADER_FG = TangoColor.SLATE_DARK.qcolor
	COLOR_RECALL_BG = TangoColor.ALUMINIUM_LIGHT.qcolor
	COLOR_RECALL_FG = TangoColor.SLATE_DARK.qcolor
	COLOR_RECALL_SEL_BG = TangoColor.SKY_BLUE_MEDIUM.qcolor
	COLOR_RECALL_SEL_FG = TangoColor.ALUMINIUM_LIGHT.qcolor

	"""Area grafica che disegna la griglia 6530 + lo storico (scrollback)."""
	def __init__(self, engine, send_callback, special_key_callback, parent_view):
		super().__init__()
		self.engine = engine
		self.send_callback = send_callback
		self.special_key_callback = special_key_callback
		self.parent_view = parent_view

		self.setFocusPolicy(Qt.StrongFocus)
		self.setAttribute(Qt.WA_OpaquePaintEvent)
		self.setCursor(Qt.IBeamCursor)

		self.font = self.get_terminal_font(12)
		self.fm = QFontMetricsF(self.font)
		self.char_w = max(1, int(round(self.fm.horizontalAdvance('M'))))
		self.char_h = max(1, int(round(self.fm.height())))
		self.ascent = int(round(self.fm.ascent()))

		self.visible_rows = 24
		self.cursor_visible = True
		self.scale_to_fit = True
		self.pad_x = 8
		self.pad_y = 4
		
		# Stato selezione mouse (coordinate assolute nel buffer totale: riga, colonna)
		self.sel_start = None
		self.sel_end = None
		self.is_selecting = False
		
		# Selezione parola/riga con doppio/triplo click
		self._last_double_click_ms = 0
		self._last_double_click_cell = None

		self.blink_timer = QTimer(self)
		self.blink_timer.timeout.connect(self._toggle_cursor)
		self.blink_timer.start(500)

	def _toggle_cursor(self):
		self.cursor_visible = not self.cursor_visible
		self.update()

	def get_terminal_font(self, point_size: int = 12) -> QFont:
		font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
		font.setFamilies([
			"Consolas",         # Windows default modern monospace
			"Menlo",            # macOS classic terminal font
			"SF Mono",          # macOS modern monospace
			"DejaVu Sans Mono", # Linux standard (crisp box-drawing & blocks)
			"Liberation Mono",  # Linux fallback
			"Monospace",        # Generic X11/Fontconfig fallback
		])
		font.setPointSize(point_size)
		font.setStyleHint(QFont.Monospace)
		font.setFixedPitch(True)
		return font

		self.font = self.get_terminal_font(12)
		self.fm = QFontMetricsF(self.font)
		self.char_w = max(1, int(round(self.fm.horizontalAdvance('M'))))
		self.char_h = max(1, int(round(self.fm.height())))
		self.ascent = int(round(self.fm.ascent()))

	def _recalc_font_to_fit(self):
		"""Se scale_to_fit è attivo, adatta il font in virgola mobile affinché 80x24 riempia la finestra; altrimenti usa 13pt."""
		w = self.width() - (2 * self.pad_x)
		h = self.height() - (2 * self.pad_y)
		if w <= 50 or h <= 50:
			return

		if self.scale_to_fit:
			low, high = 8.0, 36.0
			best_pt = low
			test_font = QFont(self.font)  # Preserves families(), FixedPitch, and StyleHint
			for _ in range(18):
				mid = (low + high) / 2.0
				test_font.setPointSizeF(mid)
				fm = QFontMetricsF(test_font)
				cell_w = max(1, int(round(fm.horizontalAdvance('M'))))
				cell_h = max(1, int(round(fm.height())))
				if cell_w * self.engine.cols <= w and cell_h * self.engine.rows <= h:
					best_pt = mid
					low = mid
				else:
					high = mid
		else:
			best_pt = 13.0

		if abs(self.font.pointSizeF() - best_pt) > 0.01:
			self.font.setPointSizeF(best_pt)
			self.fm = QFontMetricsF(self.font)
			self.char_w = max(1, int(round(self.fm.horizontalAdvance('M'))))
			self.char_h = max(1, int(round(self.fm.height())))
			self.ascent = int(round(self.fm.ascent()))

		self.visible_rows = max(24, h // max(1, self.char_h))

	@property
	def visible_cols(self) -> int:
		"""Numero di colonne di caratteri che entrano fisicamente nella larghezza utile del canvas."""
		avail_w = max(1, self.width() - 2 * self.pad_x)
		if self.scale_to_fit and self.char_w > 0 and avail_w > self.engine.cols * self.char_w:
			return self.engine.cols
		return max(self.engine.cols, avail_w // max(1, self.char_w))

	def _pixel_to_cell(self, pos: QPoint):
		"""Converte una coordinata pixel del canvas in (riga_assoluta, colonna)."""
		x = max(0.0, float(pos.x()) - self.pad_x)
		y = max(0.0, float(pos.y()) - self.pad_y)

		if self.scale_to_fit and self.char_w > 0:
			target_w = self.engine.cols * self.char_w
			avail_w = max(1.0, float(self.width() - 2 * self.pad_x))
			if avail_w > target_w:
				x = x / (avail_w / target_w)

		col = max(0, min(self.engine.cols - 1, int(x // max(1, self.char_w))))
		vis_r = max(0, min(self.visible_rows - 1, int(y // max(1, self.char_h))))
		abs_r = self.parent_view.scrollbar.value() + vis_r
		total = self.engine.get_total_lines()
		abs_r = max(0, min(max(0, total - 1), abs_r))
		return (abs_r, col)

	def _normalized_selection(self):
		"""Restituisce ((r1, c1), (r2, c2)) ordinati dall'alto in basso e da sinistra a destra."""
		if not self.sel_start or not self.sel_end:
			return None
		if self.sel_start <= self.sel_end:
			return (self.sel_start, self.sel_end)
		return (self.sel_end, self.sel_start)

	def _is_cell_selected(self, abs_r: int, col: int, norm_sel) -> bool:
		if not norm_sel:
			return False
		(r1, c1), (r2, c2) = norm_sel
		if abs_r < r1 or abs_r > r2:
			return False
		if r1 == r2:
			return c1 <= col <= c2
		if abs_r == r1:
			return col >= c1
		if abs_r == r2:
			return col <= c2
		return True

	def _get_row_cells(self, abs_r: int):
		sb_len = len(self.engine.scrollback)
		if abs_r < sb_len:
			return self.engine.scrollback[abs_r]
		return self.engine.grid[abs_r - sb_len]

	def _is_word_char(self, ch: str) -> bool:
		return ch.isalnum() or ch in "\\$=^#.:-_"

	def _select_word_at(self, abs_r: int, col: int):
		row_cells = self._get_row_cells(abs_r)
		ch = row_cells[col].char
		if ch == ' ':
			# Se si fa doppio click su uno spazio, seleziona la sequenza contigua di spazi
			c1 = col
			while c1 > 0 and row_cells[c1 - 1].char == ' ':
				c1 -= 1
			c2 = col
			while c2 < self.engine.cols - 1 and row_cells[c2 + 1].char == ' ':
				c2 += 1
		elif self._is_word_char(ch):
			c1 = col
			while c1 > 0 and self._is_word_char(row_cells[c1 - 1].char):
				c1 -= 1
			c2 = col
			while c2 < self.engine.cols - 1 and self._is_word_char(row_cells[c2 + 1].char):
				c2 += 1
		else:
			c1 = c2 = col

		self.sel_start = (abs_r, c1)
		self.sel_end = (abs_r, c2)
		self._selecting = False
		self.update()

	def _select_line_at(self, abs_r: int):
		row_cells = self._get_row_cells(abs_r)
		line_str = "".join(c.char for c in row_cells)

		# Salta l'eventuale prompt TACL/Tandem a inizio riga (es. "\SVIMI6 $NODEA STARTUP 2> ")
		start_col = 0
		prompt_end = line_str.find("> ")
		if 0 <= prompt_end < self.engine.cols - 2:
			start_col = prompt_end + 2
		else:
			while start_col < self.engine.cols - 1 and row_cells[start_col].char == ' ':
				start_col += 1

		last_col = self.engine.cols - 1
		while last_col > start_col and row_cells[last_col].char == ' ':
			last_col -= 1

		self.sel_start = (abs_r, start_col)
		self.sel_end = (abs_r, last_col)
		self._selecting = False
		self.update()

	def get_selected_text(self) -> str:
		"""Estrae il testo attualmente evidenziato col mouse."""
		norm_sel = self._normalized_selection()
		if not norm_sel:
			return ""
		(r1, c1), (r2, c2) = norm_sel
		total = self.engine.get_total_lines()
		sb_len = len(self.engine.scrollback)
		lines_out = []

		for abs_r in range(r1, min(r2 + 1, total)):
			if abs_r < sb_len:
				row_cells = self.engine.scrollback[abs_r]
			else:
				row_cells = self.engine.grid[abs_r - sb_len]

			start_c = c1 if abs_r == r1 else 0
			end_c = c2 if abs_r == r2 else (self.engine.cols - 1)
			chars = "".join(row_cells[c].char for c in range(start_c, end_c + 1))
			lines_out.append(chars.rstrip())

		return "\n".join(lines_out)

	def clear_selection(self):
		if self.sel_start or self.sel_end:
			self.sel_start = None
			self.sel_end = None
			self.update()

	def mousePressEvent(self, event):
		if event.button() == Qt.LeftButton:
			self.setFocus()
			now = time.monotonic() * 1000.0
			raw_pos = self._pixel_to_cell(event.position())
			pos = (int(raw_pos[0]), int(raw_pos[1]))

			# Triplo clic: clic singolo subito dopo un doppio clic sullo stesso punto
			if (now - self._last_double_click_ms) <= QApplication.doubleClickInterval():
				self._last_double_click_ms = 0.0
				self._select_line_at(pos[0])
				self.is_selecting = False
				self.update()
				super().mousePressEvent(event)
				return

			# Pulisce eventuale selezione precedente senza evidenziare una singola cella al clic
			self.clear_selection()
			self._press_pos = pos
			self.is_selecting = True

			# Sposta immediatamente il cursore in BLOCK mode o sulla riga attiva del prompt in CONV mode
			abs_r, c = int(pos[0]), int(pos[1])
			r_in_grid = abs_r - len(self.engine.scrollback)
			if self.engine.mode == "BLOCK":
				if self.engine.protect_mode:
					if not self.engine.has_unprotected_fields():
						self.engine.cursor_r = 0
						self.engine.cursor_c = 0
					elif 0 <= r_in_grid < self.engine.rows:
						target_c = max(0, min(self.engine.cols - 1, c))
						if not self.engine.grid[r_in_grid][target_c].is_protected:
							self.engine.cursor_r = r_in_grid
							self.engine.cursor_c = target_c
						else:
							for first_c in range(self.engine.cols):
								if not self.engine.grid[r_in_grid][first_c].is_protected:
									self.engine.cursor_r = r_in_grid
									self.engine.cursor_c = first_c
									break
				elif 0 <= r_in_grid < self.engine.rows:
					self.engine.cursor_r = r_in_grid
					self.engine.cursor_c = max(0, min(self.engine.cols - 1, c))
				self.parent_view.refresh()
			else:
				if 0 <= r_in_grid < self.engine.rows:
					self.special_key_callback(f"CLICK_CONV:{r_in_grid}:{c}")

			self.update()
		super().mousePressEvent(event)

	def mouseMoveEvent(self, event):
		if self.is_selecting and (event.buttons() & Qt.LeftButton):
			raw_curr = self._pixel_to_cell(event.position())
			curr_pos = (int(raw_curr[0]), int(raw_curr[1]))
			press_pos = getattr(self, "_press_pos", None)
			if press_pos is not None and curr_pos != press_pos:
				self.sel_start = press_pos
				self.sel_end = curr_pos
				self.update()
		super().mouseMoveEvent(event)

	def mouseReleaseEvent(self, event):
		if event.button() == Qt.LeftButton and self.is_selecting:
			self.is_selecting = False
			self._press_pos = None
			self.update()
		super().mouseReleaseEvent(event)

	def mouseDoubleClickEvent(self, event):
		if event.button() == Qt.LeftButton:
			self.setFocus()
			cell = self._pixel_to_cell(event.position().toPoint())
			self._last_double_click_ms = int(time.monotonic() * 1000)
			self._last_double_click_cell = cell
			self._select_word_at(cell[0], cell[1])
			event.accept()
			return
		super().mouseDoubleClickEvent(event)

	def resizeEvent(self, event):
		super().resizeEvent(event)
		self._recalc_font_to_fit()
		self.parent_view.sync_scrollbar(keep_bottom=True)
		self.update()

	#def resizeEvent(self, event):
	#	super().resizeEvent(event)
	#	if self.char_h > 0:
	#		new_rows = max(24, self.height() // self.char_h)
	#		if new_rows != self.visible_rows:
	#			self.visible_rows = new_rows
	#			self.parent_view.sync_scrollbar(keep_bottom=True)

	def wheelEvent(self, event):
		delta = event.angleDelta().y()
		sb = self.parent_view.scrollbar
		step = 3
		if delta > 0:
			sb.setValue(max(0, sb.value() - step))
		elif delta < 0:
			sb.setValue(min(sb.maximum(), sb.value() + step))
		event.accept()

	def _resolve_cell_colors(self, cell, selected: bool):
		"""Restituisce (fg_color, bg_color) per la cella in base a selezione, modalità e attributi 6530."""
		attr = cell.video_attr
		eng = self.engine

		is_rev = bool(attr & eng.VIDEO_ATTR_REVERSE)
		is_dim = bool(attr & eng.VIDEO_ATTR_DIM)
		is_blink = bool(attr & eng.VIDEO_ATTR_BLINK)
		is_ul = bool(attr & eng.VIDEO_ATTR_UNDERLINE)

		# 1. Selezione mouse
		if selected:
			if attr & eng.VIDEO_ATTR_CMD_RECALL:
				return self.COLOR_RECALL_SEL_FG, self.COLOR_RECALL_SEL_BG
			return self.COLOR_DEFAULT_SEL_FG, self.COLOR_DEFAULT_SEL_BG

		# 2. Attributi REVERSE (0x04)
		if is_rev:
			if is_ul and not is_dim:
				# Campo editabile Reverse+Underline (es. Pathway / INS): verde luminoso su sfondo scuro
				return self.COLOR_DEFAULT_FG, None
			if is_blink:
				# Reverse+Blink (0x06, es. "CPU DOWN" in VIEWSYS): rosso su sfondo grigio scuro
				return self.COLOR_ALERT_FG, self.COLOR_DIM_BAR_BG
			if eng.protect_mode and not is_dim and not is_ul:
				# Reverse puro (0x04) in Protect Mode: evidenziazione critica in rosso su grigio
				return self.COLOR_ALERT_FG, self.COLOR_DIM_BAR_BG
			# Reverse standard / Reverse+Dim (0x05, barre blu intestazioni e grafici CPU)
			return self.COLOR_REV_HEADER_FG, self.COLOR_REV_HEADER_BG

		# 3. Attributi DIM (0x01) o BLINK (0x02) senza Reverse
		if is_dim or is_blink:
			if eng.protect_mode and is_ul:
				fg = self.COLOR_PROTECTED_DIM_UL_FG if cell.is_protected else self.COLOR_DEFAULT_FG
				return fg, self.COLOR_DIM_BAR_BG
			return self.COLOR_DIM_BAR_FG, self.COLOR_DIM_BAR_BG

		# 4. Striscia di editing riga / command recall
		if attr & eng.VIDEO_ATTR_CMD_RECALL:
			return self.COLOR_RECALL_FG, self.COLOR_RECALL_BG

		# 5. Testo normale (protetto vs standard)
		fg = self.COLOR_PROTECTED_FG if cell.is_protected else self.COLOR_DEFAULT_FG
		return fg, None

	def paintEvent(self, event):
		painter = QPainter(self)
		painter.setFont(self.font)
		painter.fillRect(self.rect(), self.COLOR_DEFAULT_BG)
		painter.translate(self.pad_x, self.pad_y)
		
		sx = 1.0
		if self.scale_to_fit and self.char_w > 0:
			target_w = self.engine.cols * self.char_w
			avail_w = max(1.0, float(self.width() - 2 * self.pad_x))
			if avail_w > target_w:
				sx = avail_w / target_w
				painter.scale(sx, 1.0)

		top_line = self.parent_view.scrollbar.value()
		total_lines = self.engine.get_total_lines()
		sb_len = len(self.engine.scrollback)
		norm_sel = self._normalized_selection()

		#print(f"PAINT: w={self.width()} h={self.height()} vis_r={self.visible_rows} char_h={self.char_h} lines={total_lines} row0={''.join(c.char for c in self.engine.grid[0][:20])!r}")

		for vis_r in range(self.visible_rows):
			abs_r = top_line + vis_r
			if abs_r >= total_lines:
				break

			if abs_r < sb_len:
				row_cells = self.engine.scrollback[abs_r]
			else:
				row_cells = self.engine.grid[abs_r - sb_len]

			y = vis_r * self.char_h

			for c in range(self.engine.cols):
				cell = row_cells[c]
				x = c * self.char_w
				selected = self._is_cell_selected(abs_r, c, norm_sel)

				fg_color, bg_color = self._resolve_cell_colors(cell, selected)
				if bg_color is not None:
					painter.fillRect(x, y, self.char_w, self.char_h, bg_color)
				painter.setPen(fg_color)

				is_invisible = bool(cell.video_attr & self.engine.VIDEO_ATTR_INVISIBLE)
				if cell.char != ' ' and not is_invisible:
					if self.engine.protect_mode and cell.char == '_':
						# Rende continue le linee orizzontali formate da '_' (es. maschere Pathway / INS)
						painter.drawLine(x, y + self.ascent + 2, x + self.char_w, y + self.ascent + 2)
					else:
						painter.drawText(x, y + self.ascent, cell.char)

				if cell.video_attr & self.engine.VIDEO_ATTR_UNDERLINE:
					painter.drawLine(x, y + self.ascent + 2, x + self.char_w, y + self.ascent + 2)
			
			# Se la riga contiene celle di editing attivo (video_attr & 32), estende lo sfondo chiaro
			# e gli eventuali caratteri extra fino all'intera larghezza fisica del terminale
			if self.visible_cols > self.engine.cols and (row_cells[self.engine.cols - 1].video_attr & 32):
				extra_cols = self.visible_cols - self.engine.cols
				extra_x = self.engine.cols * self.char_w
				extra_w = extra_cols * self.char_w
				painter.fillRect(extra_x, y, extra_w, self.char_h, self.COLOR_RECALL_FG)

				extra_txt = self.parent_view.extra_edit_text
				sel_ex = self.parent_view.extra_edit_sel_range
				for idx_ex in range(extra_cols):
					cx_ex = extra_x + idx_ex * self.char_w
					ch_ex = extra_txt[idx_ex] if idx_ex < len(extra_txt) else ' '
					if sel_ex and sel_ex[0] <= idx_ex <= sel_ex[1]:
						painter.fillRect(cx_ex, y, self.char_w, self.char_h, QColor("#729fcf"))
						painter.setPen(self.COLOR_RECALL_FG)
					else:
						painter.setPen(self.COLOR_DEFAULT_BG)
					if ch_ex != ' ':
						painter.drawText(cx_ex, y + self.ascent, ch_ex)

		# Disegna il cursore
		if self.cursor_visible:
			is_fixed_zero = (
				self.engine.mode == "BLOCK"
				and self.engine.protect_mode
				and not self.engine.has_unprotected_fields()
			)
			draw_r = 0 if is_fixed_zero else self.engine.cursor_r
			draw_c = 0 if is_fixed_zero else self.engine.cursor_c
			
			abs_cursor_r = sb_len + draw_r
			vis_cursor_r = abs_cursor_r - top_line
			if 0 <= vis_cursor_r < self.visible_rows:
				cx = draw_c * self.char_w
				cy = vis_cursor_r * self.char_h

				if self.engine.mode == "BLOCK":
					# In BLOCK mode: arancione (#e9b96e) se la cella è in reverse video, altrimenti bianco (#eeeeec)
					cell_under = self.engine.grid[draw_r][draw_c] if draw_c < self.engine.cols else None
					attr_under = cell_under.video_attr if cell_under else 0
					is_rev_cell = bool(
						(attr_under & self.engine.VIDEO_ATTR_REVERSE)
						and not (attr_under & self.engine.VIDEO_ATTR_UNDERLINE)
					)
					if is_rev_cell:
						# Bianco su sfondo arancione
						cursor_bg = self.COLOR_PROTECTED_CS
						cursor_fg = self.COLOR_DEFAULT_CS
					else:
						# Nero su sfondo bianco
						cursor_bg = self.COLOR_DEFAULT_CS
						cursor_fg = self.COLOR_DEFAULT_BG

					if self.engine.protect_mode:
						# Leggera trasparenza
						cursor_bg.setAlpha(200)
					painter.setPen(cursor_fg)
					
					painter.fillRect(cx, cy, self.char_w, self.char_h, cursor_bg)
					if cell_under and cell_under.char and cell_under.char != ' ' and not (attr_under & self.engine.VIDEO_ATTR_INVISIBLE):
						painter.drawText(cx, cy + self.ascent, cell_under.char)
					if attr_under & self.engine.VIDEO_ATTR_UNDERLINE:
						painter.drawLine(cx, cy + self.ascent + 2, cx + self.char_w, cy + self.ascent + 2)
				else:
					if self.engine.cursor_c < self.engine.cols:
						cursor_cell = self.engine.grid[self.engine.cursor_r][self.engine.cursor_c]
						is_edit_cursor = bool(cursor_cell.video_attr & 32)
					else:
						# Oltre colonna 80 siamo sempre nella striscia chiara dell'editor di riga
						is_edit_cursor = True

					if is_edit_cursor:
						# In fase di editing riga (sfondo chiaro): barra verticale scura ad alto contrasto
						cursor_bg = self.COLOR_DEFAULT_BG
						cursor_bg.setAlpha(255)
						painter.fillRect(cx, cy, 1, self.char_h, cursor_bg)
					else:
						# Nel terminale standard: blocco pieno
						cursor_bg = self.COLOR_DEFAULT_CS
						cursor_bg.setAlpha(255)
						painter.fillRect(cx, cy, self.char_w, self.char_h, cursor_bg)

	def event(self, event):
		# Intercetta Tab / Shift+Tab e combinazioni con F1..F12 prima che Qt o la finestra li gestiscano
		if event.type() in (event.Type.KeyPress, event.Type.ShortcutOverride):
			key = event.key()
			mods = event.modifiers()

			if key in (Qt.Key_Tab, Qt.Key_Backtab):
				if event.type() == event.Type.KeyPress:
					backwards = (key == Qt.Key_Backtab) or bool(mods & Qt.ShiftModifier)
					self.special_key_callback("TAB", int(backwards))
				event.accept()
				return True

			if key in FKEY_INDEX_MAP or key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End):
				if event.type() == event.Type.KeyPress:
					self.keyPressEvent(event)
				event.accept()
				return True

		return super().event(event)

	def keyPressEvent(self, event):
		key = event.key()
		mods = event.modifiers()
		text = event.text()
		
		# Non riposizionare lo scroll in fondo se si preme solo un tasto modificatore (es. Ctrl per Ctrl+C)
		if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
			return
		
		sb = self.parent_view.scrollbar
		if sb.value() != sb.maximum():
			sb.setValue(sb.maximum())

		# 1. Tasti funzione Tandem 6530: F1..F16 e Shift+F1..F16 (32 AID totali)
		#    - F1..F12              -> F1..F12        -> AID 0x40..0x4B ('@'..'K')
		#    - Ctrl + F3..F6        -> F13..F16       -> AID 0x4C..0x4F ('L'..'O')
		#    - Shift + F1..F12      -> Shift+F1..F12  -> AID 0x60..0x6B ('`'..'k')
		#    - Ctrl+Shift + F3..F6  -> Shift+F13..F16 -> AID 0x6C..0x6F ('l'..'o')
		if key in FKEY_INDEX_MAP:
			idx = FKEY_INDEX_MAP[key]
			is_ctrl = bool(mods & Qt.ControlModifier)
			is_shift = bool(mods & Qt.ShiftModifier)

			if is_ctrl and 2 <= idx <= 5:
				# Ctrl+F3 (idx=2) -> F13 (idx=12), Ctrl+F4 -> F14, Ctrl+F5 -> F15, Ctrl+F6 -> F16
				idx += 10

			aid = (0x60 if is_shift else 0x40) + idx
			self.special_key_callback("AID", aid)
			event.accept()
			return

		# 2. Frecce direzionali, Home, End, Canc, Ins
		is_shift = bool(mods & Qt.ShiftModifier)
		
		if key == Qt.Key_Up:
			self.special_key_callback("MOVE", (-1, 0, False))
			return
		if key == Qt.Key_Down:
			self.special_key_callback("MOVE", (1, 0, False))
			return
		if key == Qt.Key_Left:
			self.special_key_callback("MOVE", (0, -1, is_shift))
			return
		if key == Qt.Key_Right:
			self.special_key_callback("MOVE", (0, 1, is_shift))
			return
		if key == Qt.Key_Home:
			self.special_key_callback("HOME", int(is_shift))
			return
		if key == Qt.Key_End:
			self.special_key_callback("END", int(is_shift))
			return
		if key == Qt.Key_Delete:
			self.clear_selection()
			if self.engine.mode == "BLOCK" and is_shift:
				self.special_key_callback("DEL_LINE")
			else:
				self.special_key_callback("DEL")
			return
		elif key == Qt.Key_Insert and not (mods & (Qt.ControlModifier | Qt.AltModifier)):
			self.clear_selection()
			if self.engine.mode == "BLOCK" and is_shift:
				self.special_key_callback("INS_LINE")
			elif not is_shift:
				self.special_key_callback("INS")
			return
		elif key == Qt.Key_PageUp and self.engine.mode == "BLOCK":
			self.clear_selection()
			if self.engine.protect_mode:
				aid = 0x73 if is_shift else 0x53
			else:
				aid = 0x60 if is_shift else 0x40
			self.special_key_callback("AID", aid)
			return
		elif key == Qt.Key_PageDown and self.engine.mode == "BLOCK":
			self.clear_selection()
			if self.engine.protect_mode:
				aid = 0x72 if is_shift else 0x52
			else:
				aid = 0x61 if is_shift else 0x41
			self.special_key_callback("AID", aid)
			return

		# 3. Invio / Backspace / Escape / Ctrl+Y / Caratteri standard
		if key in (Qt.Key_Return, Qt.Key_Enter):
			self.clear_selection()
			is_ctrl = bool(mods & Qt.ControlModifier)
			is_shift = bool(mods & Qt.ShiftModifier)

			if self.engine.mode == "BLOCK" and is_ctrl:
				self.special_key_callback("END", 0)
				return
			if self.engine.mode == "BLOCK" and is_shift:
				if self.engine.protect_mode:
					self.special_key_callback("AID", 0x40)
				return

			if self.engine.mode == "BLOCK" and self.engine.protect_mode and getattr(self.engine, "is_tedit", False):
				self.special_key_callback("AID", 0x56)
			else:
				self.send_callback('\r')
		elif key == Qt.Key_Backspace:
			self.clear_selection()
			if self.engine.mode == "BLOCK":
				self.special_key_callback("MOVE", (0, -1, False))
			else:
				self.send_callback('\b')
		elif key == Qt.Key_Escape:
			self.clear_selection()
			self.send_callback('\x1b')
		elif (mods & Qt.ControlModifier) and key == Qt.Key_Y:
			self.clear_selection()
			self.send_callback('\x19')
		elif text and not (mods & Qt.ControlModifier):
			self.clear_selection()
			self.send_callback(text)


class TerminalWidget(QWidget):
	"""Widget contenitore con Canvas + ScrollBar verticale + Status Bar."""
	def __init__(self, engine, send_callback, special_key_callback):
		super().__init__()
		self.engine = engine

		layout = QVBoxLayout(self)
		layout.setContentsMargins(0, 0, 0, 0)
		layout.setSpacing(0)

		main_area = QHBoxLayout()
		main_area.setContentsMargins(0, 0, 0, 0)
		main_area.setSpacing(0)

		self.canvas = TerminalCanvas(engine, send_callback, special_key_callback, self)
		self.scrollbar = QScrollBar(Qt.Vertical)
		self.scrollbar.setMinimum(0)
		self.scrollbar.setMaximum(0)
		self.scrollbar.valueChanged.connect(self.canvas.update)

		main_area.addWidget(self.canvas, stretch=1)
		main_area.addWidget(self.scrollbar)
		layout.addLayout(main_area, stretch=1)
		
		# Popup Command Recall / History con sfondo bianco e scrollbar (stile MR-Win6530)
		self.history_popup = QListWidget(self.canvas)
		self.history_popup.setFocusPolicy(Qt.NoFocus)
		self.history_popup.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
		self.history_popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		self.history_popup.setStyleSheet(f"""
			QListWidget {{
				background-color: {TangoColor.ALUMINIUM_LIGHT.hex};
				color: {TangoColor.SLATE_DARK.hex};
				border: 1px solid {TangoColor.SLATE_MEDIUM.hex};
				padding: 2px;
			}}
			QListWidget::item {{
				padding: 2px 6px;
			}}
			QListWidget::item:selected {{
				background-color: {TangoColor.SKY_BLUE_MEDIUM.hex};
				color: #eeeeec;
			}}
		""")
		self.history_popup.hide()
		self.on_history_item_chosen = None
		self.history_popup.itemClicked.connect(self._on_history_popup_clicked)
		
		self.extra_edit_text = ""
		self.extra_edit_sel_range = None
		self.logical_edit_col = None

		# Barra di stato inferiore
		status_bar = QHBoxLayout()
		status_bar.setContentsMargins(8, 2, 8, 2)
		self.lbl_mode = QLabel("MODE: CONV")
		self.lbl_host_status = QLabel("")
		self.lbl_host_status.setAlignment(Qt.AlignCenter)
		self.lbl_pos = QLabel("ROW: 01  COL: 01")
		self.lbl_size = QLabel("80x24")
		
		status_bar.addWidget(self.lbl_mode)
		status_bar.addWidget(self.lbl_host_status, 1)  # Occupa lo spazio centrale
		status_bar.addWidget(self.lbl_size)
		status_bar.addSpacing(20)
		status_bar.addWidget(self.lbl_pos)
		
		status_container = QWidget()
		status_container.setLayout(status_bar)
		
		layout.addWidget(status_container)
		
		# Timer per evitare sfarfallii su ROW/COL durante aggiornamenti ravvicinati (es. CR/LF + prompt)
		self._status_timer = QTimer(self)
		self._status_timer.setSingleShot(True)
		self._status_timer.setInterval(200)
		self._status_timer.timeout.connect(self._update_status_labels)

	def _on_history_popup_clicked(self, item):
		if self.on_history_item_chosen:
			self.on_history_item_chosen(item.text())
		self.canvas.setFocus()

	def update_history_popup(self, items: list, selected_index: int, prompt_abs_r: int, prompt_c: int, cmd_rows: int = 1):
		"""Mostra e posiziona il popup bianco dello storico comandi filtrato vicino al prompt."""
		if not items:
			self.history_popup.hide()
			return

		self.history_popup.blockSignals(True)
		self.history_popup.clear()
		for cmd in items:
			self.history_popup.addItem(cmd)

		if 0 <= selected_index < len(items):
			self.history_popup.setCurrentRow(selected_index)
		else:
			self.history_popup.clearSelection()
		self.history_popup.blockSignals(False)

		# Calcola posizione e dimensioni del riquadro popup allineate a self.canvas (incluso Scale To Fit)
		top_line = self.scrollbar.value()
		vis_prompt_r = prompt_abs_r - top_line
		char_w = max(1, self.canvas.char_w)
		char_h = max(1, self.canvas.char_h)

		sx = 1.0
		if getattr(self.canvas, "scale_to_fit", False):
			target_w = self.engine.cols * char_w
			if self.canvas.width() > target_w:
				sx = self.canvas.width() / target_w

		eff_w = char_w * sx
		origin = self.canvas.mapTo(self, QPoint(int(round(prompt_c * eff_w)), vis_prompt_r * char_h))
		px = origin.x()
		pw = max(200, int(round((self.canvas.visible_cols - prompt_c) * eff_w)))
		row_h = max(20, self.history_popup.sizeHintForRow(0) if self.history_popup.count() > 0 else 22)
		ph = min(8, len(items)) * row_h + 8

		# Posiziona sotto la riga di comando; se non c'è spazio in basso, posiziona sopra il prompt
		py_below = origin.y() + max(1, cmd_rows) * char_h + 2
		if py_below + ph <= self.canvas.y() + self.canvas.height():
			py = py_below
		else:
			py = max(4, origin.y() - ph - 2)

		self.history_popup.setGeometry(px, py, pw, ph)
		self.history_popup.show()
		self.history_popup.raise_()

	def hide_history_popup(self):
		if self.history_popup.isVisible():
			self.history_popup.hide()

	def copy_selection(self) -> bool:
		text = self.canvas.get_selected_text()
		if not text:
			return False
		
		QApplication.clipboard().setText(text)
		return True

	def paste_clipboard(self) -> bool:
		text = QApplication.clipboard().text()
		if not text:
			return False
		
		# Normalizza i fine riga per Tandem NonStop (\r)
		normalized = text.replace("\r\n", "\r").replace("\n", "\r")
		self.canvas.clear_selection()
		self.canvas.send_callback(normalized)
		return True

	def sync_scrollbar(self, keep_bottom=True):
		total = self.engine.get_total_lines()
		vis = self.canvas.visible_rows
		new_max = max(0, total - vis)

		self.scrollbar.setRange(0, new_max)
		self.scrollbar.setPageStep(vis)
		if keep_bottom:
			self.scrollbar.setValue(new_max)

		self.lbl_size.setText(f"80x{vis}")

	def _update_status_labels(self):
		prot_tag = " [PROT]" if (self.engine.mode == "BLOCK" and self.engine.protect_mode) else ""
		self.lbl_mode.setText(f"MODE: {self.engine.mode}{prot_tag}")
		self.lbl_host_status.setText(getattr(self.engine, "status_line", ""))
		is_fixed_zero = (
			self.engine.mode == "BLOCK"
			and self.engine.protect_mode
			and not self.engine.has_unprotected_fields()
		)
		if is_fixed_zero:
			self.lbl_pos.setText("ROW: 01  COL: 01")
		else:
			buf_row = len(self.engine.scrollback) + self.engine.cursor_r + 1
			disp_col = self.logical_edit_col if self.logical_edit_col is not None else (self.engine.cursor_c + 1)
			self.lbl_pos.setText(f"ROW: {buf_row:02d}  COL: {disp_col:02d}")

	def refresh(self, keep_bottom=True):
		self.sync_scrollbar(keep_bottom=keep_bottom)
		if not self._status_timer.isActive():
			self._status_timer.start()
		self.canvas.update()
	
	def set_scale_to_fit(self, enabled: bool):
		self.canvas.scale_to_fit = enabled
		self.canvas._recalc_font_to_fit()
		self.sync_scrollbar(keep_bottom=True)
		self.canvas.update()
