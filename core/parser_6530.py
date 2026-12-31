import copy
from collections import deque
from dataclasses import dataclass

@dataclass
class Cell:
	char: str = ' '
	is_field_start: bool = False
	is_protected: bool = False
	modified: bool = False			# MDT (Modified Data Tag) per campi Block Mode
	video_attr: int = 0				# Bitmask video_attr, see VIDEO_ATTR_*

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- 6530 State Machine
#-------------------------------------------------------------------------------------------------------------------------------------------
class Engine6530:
	
	# Stati della State Machine per il parsing del protocollo Tandem 6530 / STN
	STATE_NORMAL = 0			# Lettura normale caratteri stampabili e codici di controllo a 1 byte
	STATE_ESC = 1				# Ricevuto 0x1B (ESC), attende il codice comando
	STATE_ESC_6 = 2				# Attende 1 byte attributo video dopo ESC 6
	STATE_ESC_7 = 3				# Attende 1 byte attributo secondario dopo ESC 7
	STATE_ESC_P_NUM = 4			# Attende 1 byte numero pagine dopo ESC p (es. '1'..'7')
	STATE_ESC_V_DATA = 5		# Legge stringa parametri/status dopo ESC v fino a \r (0x0D)
	STATE_ESC_D_ROW = 6			# Attende byte riga dopo ESC d
	STATE_ESC_D_COL = 7			# Attende byte colonna dopo ESC d + row
	STATE_DC1_ROW = 8			# Attende byte riga dopo DC1 (0x11)
	STATE_DC1_COL = 9			# Attende byte colonna dopo DC1 + row
	STATE_GS_ATTR1 = 10			# Attende byte 1 descrittore campo dopo GS (0x1D)
	STATE_GS_ATTR2 = 11			# Attende byte 2 descrittore campo dopo GS + attr1
	STATE_STN_SOH = 12			# Ricevuto 0x04 (EOT), attende 0x01 (SOH) del frame STN
	STATE_STN_CMD = 13			# Ricevuto 0x04 0x01, legge il byte comando STN (es. 'C', 'B')
	STATE_STN_ETX = 14			# Attende 0x03 (ETX) di chiusura frame STN
	STATE_STN_NUL = 15			# Attende 0x00 (NUL) finale del frame STN
	STATE_DC3_B1 = 16
	STATE_DC3_B2 = 17
	STATE_ESC_O_DATA = 18		# Legge stringa status/messaggio dopo ESC o fino a \r (0x0D)
	STATE_ESC_EQ = 19			# Legge 4 byte parametri dopo ESC = (0x1B 0x3D)
	STATE_SKIP_1_BYTE = 20		# Consuma 1 byte parametro (es. ESC ; <p>, ESC : <p>)
	STATE_ESC_COLON = 21		# Attende byte numero pagina dopo ESC : (es. 0x21 = Pagina 1, 0x22 = Pagina 2)
	STATE_ESC_I_RECT = 22		# Clear screenn senza coordinate oppure area rettangolare
	STATE_ESC_MINUS_PARAM = 23	# Risponde con 0x04 (TEDIT exit)
	STATE_DC2_COUNT = 24		# Attende count dopo 0x12 (DC2 Repeat Char)
	STATE_DC2_CHAR = 25			# Attende carattere da ripetere dopo 0x12 <count>
	STATE_DC4_CHAR = 26			# Attende carattere dopo 0x14 (DC4 Write Without Advance)
	STATE_FS_B1 = 27			# Attende attr1 dopo 0x1C (FS Extended Start Field)
	STATE_FS_B2 = 28			# Attende attr2 dopo 0x1C <attr1>
	STATE_FS_B3 = 29			# Attende attr3 dopo 0x1C <attr1> <attr2>
	
	# Bitmask attributi video standard Tandem 6530 (ESC 6 <0x20 + mask>)
	VIDEO_ATTR_DIM = 1			# 0x01: Low intensity / Dim
	VIDEO_ATTR_BLINK = 2		# 0x02: Blinking
	VIDEO_ATTR_REVERSE = 4		# 0x04: Reverse video
	VIDEO_ATTR_INVISIBLE = 8	# 0x08: Invisible / Non-display (password)
	VIDEO_ATTR_UNDERLINE = 16	# 0x10: Underscore
	VIDEO_ATTR_CMD_RECALL = 32	# 0x20: Flag interno Command Recall / Line Editor

	def __init__(self, rows=24, cols=80, max_pages=1000):
		self.rows = rows
		self.cols = cols
		self.max_pages = max_pages
		self.num_pages = 1
		self.status_line = ""
		self.is_tedit = False
		self.mode = "CONV"  # Modalità attiva: "CONV" (Conversational) o "BLOCK"
		self.protect_mode = False
		self.cursor_r = 0
		self.cursor_c = 0

		self.current_video_attr = 0
		self.current_protected = False
		self._state = self.STATE_NORMAL
		self._has_gs_unprotected = False
		self._has_fs_fields = False
		self._temp_row = 0
		self._stn_cmd = 0
		self._esc_i_buf = []
		self._esc_o_buf = []
		self._esc_v_buffer = []
		self._last_aid = 0x6F
		self._esc_eq_params = []
		self._esc6_since_dc1 = False
		self._esc_p_received = False

		# Linea di stato e linea messaggi (popolate da ESC v S... e ESC v M...)
		self.status_line = " " * cols
		self.message_line = " " * cols

		# Griglia attiva (24x80 oggetti Cell)
		self.grid = self._make_empty_grid()
		# Buffer storico a pagine (fino a max_pages * rows righe)
		self.scrollback = deque(maxlen=max_pages * rows)

		# Callback verso la UI (ridisegno) e verso SSH (invio risposte automatiche)
		self.on_update_callback = None
		self.on_send_response_callback = None
		
		# Callback per il suono BELL (0x07)
		self.on_bell_callback = None
		
		# Callback per status line ESC o
		self.on_status_line_callback = None
		
		# Gestione pagine (es. VIEWPT)
		self.pages = {}
		self.current_page = 1

	def _make_empty_row(self):
		return [Cell() for _ in range(self.cols)]

	def _make_empty_grid(self):
		return [self._make_empty_row() for _ in range(self.rows)]

	def feed(self, data: str):
		"""Processa il flusso caratteri dal server attraverso la State Machine 6530."""
		for ch in data:
			code = ord(ch)

			# --- FRAME DI CONTROLLO STN: 0x04 (EOT) 0x01 (SOH) <CMD> 0x03 (ETX) 0x00 (NUL) ---
			if self._state == self.STATE_STN_SOH:
				if code == 0x01:
					self._state = self.STATE_STN_CMD
					continue
				elif code == 0x04:
					continue
				else:
					self._state = self.STATE_NORMAL
					# Non fare continue: processa subito il byte corrente (es. 0x1B dopo 0x04)

			if self._state == self.STATE_STN_CMD:
				self._stn_cmd = code
				self._state = self.STATE_STN_ETX
				continue

			if self._state == self.STATE_STN_ETX:
				if code == 0x03:
					self._state = self.STATE_STN_NUL
				else:
					self._state = self.STATE_NORMAL
				continue

			if self._state == self.STATE_STN_NUL:
				self._handle_stn_frame(self._stn_cmd)
				self._state = self.STATE_NORMAL
				if code == 0x00:
					continue

			# --- STATO: DOPO ESC (0x1B) ---
			if self._state == self.STATE_ESC:
				self._handle_esc_command(ch, code)
				continue

			# --- STATO: ATTESA PARAMETRO ATTRIBUTO VIDEO (ESC 6 <attr>) ---
			if self._state == self.STATE_ESC_6:
				self.current_video_attr = self._decode_video_attr(code)
				self._esc6_since_dc1 = True

				if self.protect_mode:
					# Nel 6530 ESC 6 cambia solo l'attributo corrente (non occupa celle sulla griglia)
					if self.cursor_c == 0 or all(
						self.grid[self.cursor_r][k].char == ' '
						for k in range(self.cursor_c, self.cols)
					):
						for fill_c in range(self.cursor_c, self.cols):
							self.grid[self.cursor_r][fill_c].video_attr = self.current_video_attr
					if self.cursor_c == 0:
						self.cursor_c = 1
				else:
					if self.current_video_attr != 0 and self.cursor_c > 0:
						prev_cell = self.grid[self.cursor_r][self.cursor_c - 1]
						if prev_cell.char == ' ' and prev_cell.video_attr == 0:
							prev_cell.video_attr = self.current_video_attr

				self._state = self.STATE_NORMAL
				continue

			# --- STATO: ATTESA PARAMETRO SECONDARIO (ESC 7 <attr>) ---
			if self._state == self.STATE_ESC_7:
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: SALTA 1 BYTE PARAMETRO (es. ESC ; <p>, ESC : <p>) ---
			if self._state == self.STATE_SKIP_1_BYTE:
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: CAMBIO PAGINA VIDEO (ESC : <0x20 + page>) ---
			if self._state == self.STATE_ESC_COLON:
				target_page = max(1, code - 0x20)
				if target_page != self.current_page:
					self.pages[self.current_page] = (copy.deepcopy(self.grid), self._has_fs_fields)
					self.current_page = target_page
					if target_page in self.pages:
						saved_grid, saved_fs = self.pages[target_page]
						self.grid = copy.deepcopy(saved_grid)
						self._has_fs_fields = saved_fs
					else:
						self.grid = self._make_empty_grid()
						self._has_fs_fields = False
						if self.protect_mode:
							for r in range(self.rows):
								for c in range(self.cols):
									self.grid[r][c].is_protected = True
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: COORDINATE RETTANGOLO DOPO ESC I (<r1><c1><r2><c2>) ---
			if self._state == self.STATE_ESC_I_RECT:
				if 0x20 <= code <= 0x6F and len(self._esc_i_buf) < 4:
					self._esc_i_buf.append(code)
					if len(self._esc_i_buf) == 4:
						r1 = max(0, min(self.rows - 1, self._esc_i_buf[0] - 0x20))
						c1 = max(0, min(self.cols - 1, self._esc_i_buf[1] - 0x20))
						r2 = max(r1, min(self.rows - 1, self._esc_i_buf[2] - 0x20))
						c2 = max(c1, min(self.cols - 1, self._esc_i_buf[3] - 0x20))
						is_full_screen = (r1 == 0 and c1 == 0 and r2 >= self.rows - 1)
						for r in range(r1, r2 + 1):
							for c in range(c1, c2 + 1):
								if is_full_screen:
									self.grid[r][c] = Cell(is_protected=True)
								else:
									old = self.grid[r][c]
									self.grid[r][c] = Cell(
										video_attr=old.video_attr,
										is_protected=old.is_protected,
									)
						if is_full_screen:
							self._has_gs_unprotected = False
							self._has_fs_fields = False
						self._esc_i_buf.clear()
						self._state = self.STATE_NORMAL
					continue
				else:
					# ESC I senza parametri (seguito da comando controllo es. DC1): pulisce l'intero schermo
					pending = [chr(b) for b in self._esc_i_buf]
					self._esc_i_buf.clear()
					self._state = self.STATE_NORMAL
					self.grid = self._make_empty_grid()
					for r in range(self.rows):
						for c in range(self.cols):
							self.grid[r][c].is_protected = True
					self.cursor_r = 0
					self.cursor_c = 0
					self.current_video_attr = 0
					self._has_gs_unprotected = False
					self._has_fs_fields = False
					if pending:
						self.feed("".join(pending))
					# Continua a processare il byte corrente ch!

			# --- STATO: ATTESA NUMERO PAGINE (ESC p <n>) ---
			if self._state == self.STATE_ESC_P_NUM:
				if ch.isdigit():
					self.num_pages = max(1, min(self.max_pages, int(ch)))
					self._esc_p_received = True
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: LETTURA PAYLOAD ESC v <dati> \r ---
			if self._state == self.STATE_ESC_V_DATA:
				if code == 0x0D:  # CR terminatore di ESC v
					payload = "".join(self._esc_v_buffer)
					self._handle_esc_v_payload(payload)
					self._esc_v_buffer.clear()
					self._state = self.STATE_NORMAL
				else:
					self._esc_v_buffer.append(ch)
				continue

			# --- STATO: POSIZIONAMENTO CURSORE ESC d (<row> <col>) ---
			if self._state == self.STATE_ESC_D_ROW:
				self._temp_row = max(0, min(self.rows - 1, code - 0x20))
				self._state = self.STATE_ESC_D_COL
				continue

			if self._state == self.STATE_ESC_D_COL:
				self.cursor_r = self._temp_row
				self.cursor_c = max(0, min(self.cols - 1, code - 0x20))
				if self.protect_mode:
					self.current_protected = True
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: POSIZIONAMENTO CURSORE DC1 (0x11 <row> <col>) ---
			if self._state == self.STATE_DC1_ROW:
				self._temp_row = max(0, min(self.rows - 1, code - 0x20))
				self._state = self.STATE_DC1_COL
				continue

			if self._state == self.STATE_DC1_COL:
				self.cursor_r = self._temp_row
				self.cursor_c = max(0, min(self.cols - 1, code - 0x20))
				self._esc6_since_dc1 = False
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: POSIZIONAMENTO CURSORE DC3 (0x13 <row> <col>) ---
			if self._state == self.STATE_DC3_B1:
				if code >= 0x20:
					self._temp_row = max(0, min(self.rows - 1, code - 0x20))
					self._state = self.STATE_DC3_B2
				else:
					self._state = self.STATE_NORMAL
				continue

			if self._state == self.STATE_DC3_B2:
				if code >= 0x20:
					if self.protect_mode and not self.has_unprotected_fields():
						self.cursor_r = 0
						self.cursor_c = 0
					else:
						self.cursor_r = self._temp_row
						self.cursor_c = max(0, min(self.cols - 1, code - 0x20))
						if self.protect_mode and self.grid[self.cursor_r][self.cursor_c].is_protected:
							self.tab_next_field(backwards=False)
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: DEFINIZIONE CAMPO START FIELD (GS <attr1> <attr2>) ---
			if self._state == self.STATE_GS_ATTR1:
				self.current_video_attr = self._decode_video_attr(code)
				self._esc6_since_dc1 = True
				self._state = self.STATE_GS_ATTR2
				continue

			if self._state == self.STATE_GS_ATTR2:
				# Nel 6530 Protect Mode: bit 0x20 = Protected (0x60/0x70=Prot, 0x40/0x50=Unprot).
				# Un GS sull'ultima colonna (col 79) è sempre un terminatore di chiusura riga protetto.
				is_prot = True if self.cursor_c == self.cols - 1 else bool(code & 0x20)
				if not is_prot:
					self._has_gs_unprotected = True
					self.current_protected = False
				else:
					self.current_protected = True
					# Se GS 0x70 (marker riga evento) arriva a col 1 e col 0 non ha un proprio GS (come in VIEWPT),
					# la col 0 precedente è la cella di selezione riga
					if code == 0x70 and self.cursor_c == 1 and not self._has_fs_fields and not self.grid[self.cursor_r][0].is_field_start:
						self.grid[self.cursor_r][0].is_protected = False
						self._has_gs_unprotected = True

				# La cella delimitatore GS mantiene lo sfondo solo se Reverse (es. VIEWPT);
				# altrimenti è uno spazio scuro (es. Password / New Password in INS)
				has_bg_attr = bool(self.current_video_attr & (self.VIDEO_ATTR_REVERSE | self.VIDEO_ATTR_DIM))
				is_input_style = bool(self.current_video_attr & (self.VIDEO_ATTR_UNDERLINE | self.VIDEO_ATTR_INVISIBLE))
				delim_attr = (
					self.current_video_attr
					if (has_bg_attr and not is_input_style)
					else 0
				)
				self.grid[self.cursor_r][self.cursor_c] = Cell(
					char=' ',
					video_attr=delim_attr,
					is_protected=True,
					is_field_start=True
				)
				for fill_c in range(self.cursor_c + 1, self.cols):
					if self.grid[self.cursor_r][fill_c].is_field_start:
						break
					self.grid[self.cursor_r][fill_c].video_attr = self.current_video_attr
					self.grid[self.cursor_r][fill_c].is_protected = self.current_protected
				self.cursor_c = min(self.cols - 1, self.cursor_c + 1)
				self._state = self.STATE_NORMAL
				continue
			
			# --- STATO: REPEAT CHARACTER DC2 (0x12 <count> <char>) ---
			if self._state == self.STATE_DC2_COUNT:
				self._dc2_count = max(0, code - 0x20)
				self._state = self.STATE_DC2_CHAR
				continue

			if self._state == self.STATE_DC2_CHAR:
				for _ in range(self._dc2_count):
					existing_cell = self.grid[self.cursor_r][self.cursor_c]
					cell_attr = self.current_video_attr if self._esc6_since_dc1 else existing_cell.video_attr
					cell_prot = existing_cell.is_protected if self.protect_mode else self.current_protected
					self.grid[self.cursor_r][self.cursor_c] = Cell(
						char=ch,
						video_attr=cell_attr,
						is_protected=cell_prot,
						modified=False
					)
					if self.cursor_c < self.cols - 1:
						self.cursor_c += 1
					else:
						break
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: DC4 (0x14 <char> = fine campo / riempimento spazi fino al prossimo delimitatore) ---
			if self._state == self.STATE_DC4_CHAR:
				if self.protect_mode:
					for c in range(self.cursor_c, self.cols):
						if self.grid[self.cursor_r][c].is_field_start:
							break
						self.grid[self.cursor_r][c].char = ' '
						self.grid[self.cursor_r][c].modified = False
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: EXTENDED START FIELD FS (0x1C <row> <col> <attr>) ---
			if self._state == self.STATE_FS_B1:
				if code >= 0x20:
					self.cursor_r = max(0, min(self.rows - 1, code - 0x20))
				self._state = self.STATE_FS_B2
				continue

			if self._state == self.STATE_FS_B2:
				if code >= 0x20:
					self.cursor_c = max(0, min(self.cols - 1, code - 0x20))
				self._state = self.STATE_FS_B3
				continue

			if self._state == self.STATE_FS_B3:
				# Se col 0 non ha un proprio delimitatore di inizio campo, in Protect Mode è sempre protetta
				if self.cursor_c > 0 and not self.grid[self.cursor_r][0].is_field_start:
					self.grid[self.cursor_r][0].is_protected = True

				# Byte 3: 0x6C ('l') e 0x50 ('P') = Unprotected field; 0x44 ('D') / 0x4C ('L') / 0x54 ('T') / 0x64 ('d') = Protected
				is_prot = True if (self.cursor_c == self.cols - 1 or code not in (0x6C, 0x50)) else False
				self.current_protected = is_prot
				if not is_prot:
					self._has_gs_unprotected = True
					self._has_fs_fields = True
					self.current_video_attr = (self.VIDEO_ATTR_DIM | self.VIDEO_ATTR_UNDERLINE) if code == 0x6C else 0
				else:
					self.current_video_attr = 0

				self.grid[self.cursor_r][self.cursor_c] = Cell(
					char=' ',
					video_attr=0,
					is_protected=True,
					is_field_start=True
				)
				for fill_c in range(self.cursor_c + 1, self.cols):
					if self.grid[self.cursor_r][fill_c].is_field_start:
						break
					self.grid[self.cursor_r][fill_c].video_attr = self.current_video_attr
					self.grid[self.cursor_r][fill_c].is_protected = self.current_protected
				self.cursor_c = min(self.cols - 1, self.cursor_c + 1)
				self._state = self.STATE_NORMAL
				continue

			# --- STATO: DATI ESC o ... CR (Write Status / Message Line) ---
			if self._state == self.STATE_ESC_O_DATA:
				if code == 0x0D:
					self._state = self.STATE_NORMAL
					self._esc_o_skip = 0
					self.status_line = "".join(self._esc_o_buf).strip()
					if "(BOF)" in self.status_line or "(EOF)" in self.status_line:
						self.is_tedit = True
					if self.on_status_line_callback:
						self.on_status_line_callback(self.status_line)
					self._esc_o_buf.clear()
				elif code == 0x1B:
					# Ignora sequenze attributo interne alla status line (es. ESC 6 <attr>)
					self._esc_o_skip = 2
				elif getattr(self, "_esc_o_skip", 0) > 0:
					self._esc_o_skip -= 1
				elif code >= 0x20:
					self._esc_o_buf.append(ch)
				continue
			
			# --- STATO: PARAMETRI ESC = <r1> <c1> <r2> <c2> (Read Screen Block) ---
			if self._state == self.STATE_ESC_EQ:
				self._esc_eq_params.append(code)
				if len(self._esc_eq_params) >= 4:
					r1, c1, r2, c2 = self._esc_eq_params[:4]
					self._esc_eq_params.clear()
					self._state = self.STATE_NORMAL
					self._reply_read_screen_eq(r1, c1, r2, c2)
				continue

			# 2. Dentro feed(), stato STATE_ESC_MINUS_PARAM:
			if self._state == self.STATE_ESC_MINUS_PARAM:
				self._state = self.STATE_NORMAL
				pending = getattr(self, "_pending_tedit_fields", "")
				if pending:
					self._pending_tedit_fields = ""
					self._send_reply(pending)
				else:
					self._send_reply("\x04")
				continue

			# --- STATO NORMALE ---
			if code == 0x04:    # EOT -> Possibile inizio frame di controllo STN (04 01 <cmd> 03 00)
				if self.cursor_r == 0 and self.cursor_c == 4:
					# Rimuove eventuali 4 byte di stato pagina/AID prima del frame STN 04 01 'C'
					for c in range(4):
						self.grid[0][c] = Cell()
					self.cursor_c = 0
				self._state = self.STATE_STN_SOH
				continue
			elif code == 0x11:  # DC1 -> Set Cursor Address (<row> <col>)
				self._state = self.STATE_DC1_ROW
			elif code == 0x12:  # DC2 -> Repeat Character (<count> <char>)
				self._state = self.STATE_DC2_COUNT
			elif code == 0x13:  # DC3 -> Sequenza di controllo 6530 a 3 byte (0x13 <b1> <b2>)
				self._state = self.STATE_DC3_B1
			elif code == 0x14:  # DC4 -> Write Character Without Advancing Cursor (<char>)
				self._state = self.STATE_DC4_CHAR	
			elif code == 0x1B:  # ESC -> Inizio sequenza di controllo 6530
				self._state = self.STATE_ESC
			elif code == 0x1C:  # FS -> Extended Start Field (<attr1> <attr2> <attr3>)
				self._state = self.STATE_FS_B1
			elif code == 0x1D:  # GS -> Start Field (definizione campo in Block Mode)
				self._state = self.STATE_GS_ATTR1
			elif code in (0x00, 0x01, 0x02, 0x03):
				# In Unprotected Block Mode (EDIT / ESC N), 0x00 è padding e non occupa celle.
				# In Protect Mode (SYSBUSY, TEDIT), 0x00..0x03 occupano 1 cella con l'attributo video attivo.
				if self.mode == "BLOCK" and not self.protect_mode:
					continue
				if self.protect_mode:
					existing_attr = self.grid[self.cursor_r][self.cursor_c].video_attr
					cell_attr = self.current_video_attr if self._esc6_since_dc1 else existing_attr
					self.grid[self.cursor_r][self.cursor_c] = Cell(
						char=' ',
						video_attr=cell_attr,
						is_protected=self.current_protected
					)
					self.cursor_c += 1
					if self.cursor_c >= self.cols:
						self.cursor_c = self.cols - 1
				elif code == 0x00:
					self.grid[self.cursor_r][self.cursor_c] = Cell(
						char=' ',
						video_attr=self.current_video_attr,
						is_protected=self.current_protected
					)
					self.cursor_c += 1
					if self.cursor_c >= self.cols:
						self._newline()
			elif code == 0x07:    # BEL -> segnala segnale acustico all'interfaccia
				if self.on_bell_callback:
					self.on_bell_callback()
				continue
			elif code in (0x0E, 0x0F):  # SO / SI
				pass
			elif ch == '\n':
				self._newline()
			elif ch == '\r':
				self.cursor_c = 0
			elif ch == '\b':
				if self.cursor_c > 0:
					self.cursor_c -= 1
				elif self.cursor_r > 0:
					self.cursor_r -= 1
					self.cursor_c = self.cols - 1
			elif code >= 0x20:
				existing_cell = self.grid[self.cursor_r][self.cursor_c]
				existing_attr = existing_cell.video_attr
				cell_attr = self.current_video_attr if self._esc6_since_dc1 else existing_attr
				cell_prot = existing_cell.is_protected if self.protect_mode else self.current_protected

				self.grid[self.cursor_r][self.cursor_c] = Cell(
					char=ch,
					video_attr=cell_attr,
					is_protected=cell_prot,
					modified=False
				)
				self.cursor_c += 1
				if self.cursor_c >= self.cols:
					if self.protect_mode or self.mode == "BLOCK":
						if self.cursor_r < self.rows - 1:
							self.cursor_r += 1
							self.cursor_c = 0
						else:
							# Sull'ultima cella (23, 79) in Page/Block mode non esegue scroll dello storico
							self.cursor_c = self.cols - 1
					else:
						self._newline()

		if self.on_update_callback:
			self.on_update_callback()

	def _handle_stn_frame(self, cmd: int):
		"""Gestisce i pacchetti di controllo STN (04 01 <cmd> 03 00)."""
		if cmd == 0x42:    # 'B' -> Switch to Block Mode
			self.mode = "BLOCK"
		elif cmd == 0x43:  # 'C' -> Switch to Conversational Mode
			self._esc_p_received = False
			self._has_fs_fields = False
			self.is_tedit = False
			self.pages.clear()
			self.status_line = ""
			self.current_page = 1
			was_block = (self.mode == "BLOCK")
			self.mode = "CONV"
			self.protect_mode = False
			self.current_protected = False
			self.current_video_attr = 0
			if was_block:
				self.grid = [[Cell() for _ in range(self.cols)] for _ in range(self.rows)]
				self.cursor_r = 0
				self.cursor_c = 0
		else:
			print(f"[STN CONTROL FRAME]: cmd=0x{cmd:02X} ({chr(cmd)})")

	def _handle_esc_v_payload(self, payload: str):
		"""Gestisce il contenuto di ESC v <payload> \\r (status line / message line / config)."""
		if payload.startswith("S"):
			self.status_line = payload[2:].ljust(self.cols)[:self.cols]
		elif payload.startswith("M"):
			self.message_line = payload[2:].ljust(self.cols)[:self.cols]
		else:
			print(f"[6530 ESC v PARAM]: {repr(payload)}")

	def _handle_esc_command(self, ch: str, code: int):
		"""Decodifica il comando che segue ESC (0x1B)."""
		self._state = self.STATE_NORMAL

		if ch == '6':
			# ESC 6 <attr>: Set Video Attributes
			self._state = self.STATE_ESC_6
		elif ch == '7':
			# ESC 7 <attr>: Set Secondary Attributes
			self._state = self.STATE_ESC_7
		elif ch == '^':
			# ESC ^: Terminal Configuration Query
			if self.mode == "BLOCK":
				# Framing Block Mode (ETX NUL) per app già testate in BLOCK
				page_char = str(self.num_pages) if getattr(self, "_esc_p_received", False) else "N"
				reply = f"\x01?AFG{page_char}^@\x03\x00"
				print(f"[6530 QUERY ESC ^ BLOCK] -> Invio risposta ?AFG{page_char}^@")
			else:
				# Framing Conversational Mode (CR NUL -> 01 3f 41 46 47 0d 00) per TEDIT
				page_char = str(self.num_pages) if getattr(self, "_esc_p_received", False) else ""
				reply = f"\x01?AFG{page_char}\x0d"
				print(f"[6530 QUERY ESC ^ CONV] -> Invio risposta ?AFG{page_char}")
			self._send_reply(reply)
		elif ch == '?':
			# ESC ?: Read Terminal Capability Table
			if self.mode == "BLOCK":
				# Framing Block Mode (ETX NUL) per app già testate in BLOCK
				reply = "\x01!A 3B 1C 0D 0E 0F 0G 0H 0I 3J 0K 0L 0M 0N 0O 0Q 0S 0T 0U 0V 1W 0e 1f 0\x03\x00"
				print("[6530 QUERY ESC ? BLOCK] -> Invio tabella capability")
			else:
				# Framing Conversational Mode (CR NUL -> termina con 0d 00) per TEDIT
				reply = "\x01!A 3B 1C 0D 0E 0F23G 0H 0I 3J 0K 0L 0M 0N 0O 0Q 0S 0T 0U 0V 1W 0e 1f 0\x0d"
				print("[6530 QUERY ESC ? CONV] -> Invio tabella capability")
			self._send_reply(reply)
		elif ch == '>':
			# ESC >: Reset Modified Data Tags (MDT) su tutta la pagina
			for r in range(self.rows):
				for c in range(self.cols):
					self.grid[r][c].modified = False
		elif ch == '_':
			# ESC _: Read Terminal Status / Cursor (TEDIT)
			print("[6530 QUERY ESC _] -> Invio risposta status #G21T0G21")
			self._send_reply("\x01#G21T0G21\x0d")
		elif ch == 'o':
			# ESC o <dati> \r: Write to Status / Message Line
			self._state = self.STATE_ESC_O_DATA
		elif ch == '=':
			# ESC = <r1> <c1> <r2> <c2>: Read Screen Block
			self._esc_eq_params.clear()
			self._state = self.STATE_ESC_EQ
		elif ch == 'p':
			# ESC p <n>: Set Max Page Number (es. ESC p 7 in TEDIT)
			self._state = self.STATE_ESC_P_NUM
		elif ch == 'q':
			# ESC q: Reset / Clear All Pages (pulisce griglia e buffer storico come MR-Win6530)
			self.scrollback.clear()
			self.grid = self._make_empty_grid()
			self.cursor_r = 0
			self.cursor_c = 0
			self.current_video_attr = 0
			self.current_protected = False
		elif ch == 'v':
			# ESC v <dati> \r: Write Status Line / Message Line / Terminal Params
			self._esc_v_buffer.clear()
			self._state = self.STATE_ESC_V_DATA
		elif ch == 'a':
			# ESC a: Read Cursor Address -> risponde con \x01 <row+0x20> <col+0x20> \x03\x00 (come MR-Win6530 #3013)
			reply = f"\x01{chr(self.cursor_r + 0x20)}{chr(self.cursor_c + 0x20)}\x03\x00"
			if self.on_send_response_callback:
				self.on_send_response_callback(reply)
		elif ch == 'b':
			# ESC b: Unlock Keyboard (fine aggiornamento frame)
			if self.protect_mode:
				self.current_video_attr = 0
		elif ch == 'd':
			# ESC d <row> <col>: Set Cursor Address
			self._state = self.STATE_ESC_D_ROW
		elif ch == 'e':
			# ESC e: Read Cursor Address
			resp = f"\x01e{chr(self.cursor_r + 0x20)}{chr(self.cursor_c + 0x20)}\r"
			self._send_reply(resp)
		elif ch == 'H':
			# ESC H: Home (porta il cursore a riga 0, colonna 0)
			self.cursor_r = 0
			self.cursor_c = 0
		elif ch == 'I':
			# ESC I: Clear Screen (se non seguito da coordinate) oppure Erase Rectangular Area <r1><c1><r2><c2>
			if self.protect_mode:
				self._esc_i_buf.clear()
				self._state = self.STATE_ESC_I_RECT
			else:
				self.scrollback.clear()
				self.grid = self._make_empty_grid()
				self.cursor_r = 0
				self.cursor_c = 0
				self.current_video_attr = 0
				self._has_gs_unprotected = False
				self._has_fs_fields = False
		elif ch == 'J':
			# ESC J: Erase to End of Page
			# In Protect Mode azzera i vecchi campi non protetti riportandoli a protetti,
			# preservando le etichette fisse già protette sulla pagina
			if self.protect_mode:
				for c in range(self.cursor_c, self.cols):
					cell = self.grid[self.cursor_r][c]
					if not cell.is_protected:
						cell.char = ' '
						cell.modified = False
				for r in range(self.cursor_r + 1, self.rows):
					for c in range(self.cols):
						cell = self.grid[r][c]
						if not cell.is_protected:
							cell.char = ' '
							cell.modified = False
			else:
				for c in range(self.cursor_c, self.cols):
					self.grid[self.cursor_r][c] = Cell()
				for r in range(self.cursor_r + 1, self.rows):
					self.grid[r] = self._make_empty_row()
		elif ch == 'K':
			# ESC K: Erase to End of Line (in Protect Mode si ferma al prossimo delimitatore GS della riga)
			for c in range(self.cursor_c, self.cols):
				if self.protect_mode:
					if c > self.cursor_c and self.grid[self.cursor_r][c].is_field_start:
						break
					self.grid[self.cursor_r][c].char = ' '
					self.grid[self.cursor_r][c].modified = False
				else:
					self.grid[self.cursor_r][c] = Cell(is_protected=self.current_protected)
		elif ch == 'L':
			# ESC L: Insert Line
			self.grid.insert(self.cursor_r, self._make_empty_row())
			self.grid.pop()
		elif ch == 'M':
			# ESC M: Delete Line
			self.grid.pop(self.cursor_r)
			self.grid.append(self._make_empty_row())
		elif ch == 'N':
			# ESC N: Enter Unprotected Block Mode (usato da EDIT ...; xvs f)
			self.mode = "BLOCK"
			self.protect_mode = False
			self.current_protected = False
			self.current_video_attr = 0
			self.cursor_r = 0
			self.cursor_c = 0
		elif ch == 'O':
			# ESC O (0x1B 0x4F): Insert Space (inserisce 1 spazio alla posizione del cursore slittando a destra)
			self.insert_block_space(mark_modified=False)
		elif ch == 'P':
			# ESC P: Delete Character
			row = self.grid[self.cursor_r]
			row.pop(self.cursor_c)
			row.append(Cell())
		elif ch == 'T':
			# ESC T: Clear Tab
			pass
		elif ch == 'W':
			# ESC W: Enter Protect Mode & Clear Unprotected / Reset Screen
			self.protect_mode = True
			self.mode = "BLOCK"
			self.scrollback.clear()
			self.pages.clear()
			self.current_page = 1
			self._esc_p_received = False
			self.grid = self._make_empty_grid()
			for r in range(self.rows):
				for c in range(self.cols):
					self.grid[r][c].is_protected = True
			self.cursor_r = 0
			self.cursor_c = 0
			self.current_video_attr = 0
			self.current_protected = True
			self._has_gs_unprotected = False
			self._has_fs_fields = False
		elif ch == 'X':
			# ESC X: Exit Protect Mode
			self.protect_mode = False
			self.mode = "CONV"
			self.current_protected = False
			self.current_video_attr = 0
		elif ch == ';':
			self._state = self.STATE_SKIP_1_BYTE
		elif ch == '-':
			# ESC - <param>: Beep / Tone (es. 1b 2d 4a in TEDIT) -> consuma 1 byte e risponde con EOT (0x04)
			if self.on_bell_callback:
				self.on_bell_callback()
			self._state = self.STATE_ESC_MINUS_PARAM
		elif ch == ':':
			self._state = self.STATE_ESC_COLON
		elif ch in ('b', 'c', '0', '1', '2', '3', '4', '5'):
			# Comandi di controllo/sblocco tastiera 6530 (es. ESC b = Unlock Keyboard)
			pass
		else:
			# Logga eventuali sequenze ESC non ancora mappate per ispezione
			print(f"[6530 UNHANDLED ESC]: ESC {repr(ch)} (0x{code:02X})")

	def _reply_read_screen_eq(self, r1_code: int, c1_code: int, r2_code: int, c2_code: int):
		"""
		Risponde al comando 6530 ESC = <r1> <c1> <r2> <c2>:
		- In Protect Mode (VIEWPT / TEDIT / INS): invia solo eventuali campi modificati + EOT (0x04),
		  oppure il solo EOT (0x04) se nulla è stato modificato (come MR-Win6530 #1069).
		- In Unprotected Block Mode (EDIT ...; xvs f): invia tutte le righe r1..r2 + EOT (0x04).
		"""
		r1 = max(0, min(self.rows - 1, r1_code - 0x20))
		c1 = max(0, min(self.cols - 1, c1_code - 0x20))
		r2 = max(r1, min(self.rows - 1, r2_code - 0x20))
		c2 = max(c1, min(self.cols - 1, c2_code - 0x20))

		out = []
		if self.protect_mode:
			for r in range(r1, r2 + 1):
				c = c1
				while c <= c2:
					cell = self.grid[r][c]
					if not cell.is_protected:
						start_c = c
						chars = []
						is_mod = False
						while c <= c2 and not self.grid[r][c].is_protected:
							fc = self.grid[r][c]
							chars.append(fc.char)
							if fc.modified:
								is_mod = True
							c += 1
						text = "".join(chars).rstrip(' ')
						if is_mod and text:
							out.append(f"\x11{chr(r + 0x20)}{chr(start_c + 0x20)}{text}")
					else:
						c += 1
		else:
			for r in range(r1, r2 + 1):
				text = "".join(fc.char for fc in self.grid[r]).rstrip(' ')
				out.append(text)
				out.append("\r")
		
		out.append("\x04")
		if self.on_send_response_callback:
			self.on_send_response_callback("".join(out))

	def _send_reply(self, payload: str):
		"""Invia una risposta di controllo 6530 all'host tramite il callback registrato."""
		if self.on_send_response_callback:
			self.on_send_response_callback(payload)

	def _decode_video_attr(self, code: int) -> int:
		"""Decodifica il byte attributo video 6530 (0x20..0x3F):
		bit 0 (0x01): Dim
		bit 1 (0x02): Blink
		bit 2 (0x04): Reverse
		bit 3 (0x08): Invisible / Blank (es. 0x28 campi nascosti, 0x38 Password)
		bit 4 (0x10): Underline (es. 0x30 titoli sottolineati, 0x38 Password)
		"""
		val = max(0, code - 0x20)
		attr = 0
		if val & 0x01:
			attr |= self.VIDEO_ATTR_DIM
		if val & 0x02:
			attr |= self.VIDEO_ATTR_BLINK
		if val & 0x04:
			attr |= self.VIDEO_ATTR_REVERSE
		if val & 0x08:
			attr |= self.VIDEO_ATTR_INVISIBLE
		if val & 0x10:
			attr |= self.VIDEO_ATTR_UNDERLINE
		return attr

	def delete_block_char(self):
		"""
		Tasto Canc (6530 Delete Character): elimina il carattere nella posizione corrente del cursore,
		facendo scorrere verso sinistra il testo della riga (o del campo in Protect Mode) e inserendo
		uno spazio in coda, mantenendo fermo il cursore.
		"""
		r, c = self.cursor_r, self.cursor_c
		row = self.grid[r]
		if row[c].is_protected:
			return

		if self.protect_mode:
			# Trova la fine del campo non protetto corrente
			end_c = c
			while end_c + 1 < self.cols and not row[end_c + 1].is_protected:
				end_c += 1
			for col in range(c, end_c):
				row[col].char = row[col + 1].char
				row[col].modified = True
			row[end_c].char = ' '
			row[end_c].modified = True
		else:
			# Unprotected Block Mode (ESC N): slitta tutta la riga da c a cols-1 verso sinistra
			for col in range(c, self.cols - 1):
				row[col].char = row[col + 1].char
				row[col].modified = True
			row[self.cols - 1].char = ' '
			row[self.cols - 1].modified = True

	def delete_block_line(self):
		"""Shift+Del in Block Mode: elimina la riga cursor_r facendo risalire le sottostanti."""
		if self.mode != "BLOCK":
			return
		if self.protect_mode:
			for r in range(self.cursor_r, self.rows - 1):
				for c in range(1, self.cols):
					if not self.grid[r][c].is_protected and not self.grid[r + 1][c].is_protected:
						self.grid[r][c].char = self.grid[r + 1][c].char
						self.grid[r][c].modified = True
			for c in range(1, self.cols):
				if not self.grid[self.rows - 1][c].is_protected:
					self.grid[self.rows - 1][c].char = ' '
					self.grid[self.rows - 1][c].modified = True
		else:
			self.grid.pop(self.cursor_r)
			new_row = self._make_empty_row()
			new_row[0].modified = True
			self.grid.append(new_row)
			for r in range(self.cursor_r, self.rows):
				self.grid[r][0].modified = True

	def insert_block_line(self):
		"""Shift+Ins in Block Mode: inserisce una riga vuota a cursor_r facendo slittare le sottostanti."""
		if self.mode != "BLOCK":
			return
		if self.protect_mode:
			# In TEDIT / Protect Mode slitta il contenuto dei campi editabili (col >= 1) preservando i GS in col 0
			for r in range(self.rows - 1, self.cursor_r, -1):
				for c in range(1, self.cols):
					if not self.grid[r][c].is_protected and not self.grid[r - 1][c].is_protected:
						self.grid[r][c].char = self.grid[r - 1][c].char
						self.grid[r][c].modified = True
			for c in range(1, self.cols):
				if not self.grid[self.cursor_r][c].is_protected:
					self.grid[self.cursor_r][c].char = ' '
					self.grid[self.cursor_r][c].modified = True
		else:
			self.grid.pop()
			new_row = self._make_empty_row()
			new_row[0].modified = True
			self.grid.insert(self.cursor_r, new_row)
			for r in range(self.cursor_r, self.rows):
				self.grid[r][0].modified = True

	def insert_block_space(self, mark_modified: bool = True):
		"""
		Tasto Ins (6530 Insert Character): inserisce uno spazio alla posizione corrente del cursore,
		facendo scorrere verso destra il testo della riga (o del campo in Protect Mode) e scartando
		il carattere che esce a destra, mantenendo fermo il cursore.
		"""
		r, c = self.cursor_r, self.cursor_c
		row = self.grid[r]
		if row[c].is_protected:
			return

		if self.protect_mode:
			# Trova la fine del campo non protetto corrente
			end_c = c
			while end_c + 1 < self.cols and not row[end_c + 1].is_protected:
				end_c += 1
			for col in range(end_c, c, -1):
				row[col].char = row[col - 1].char
				row[col].modified = mark_modified
			row[c].char = ' '
			row[c].modified = mark_modified
		else:
			# Unprotected Block Mode (ESC N): slitta tutta la riga da c a cols-1
			for col in range(self.cols - 1, c, -1):
				row[col].char = row[col - 1].char
				row[col].modified = mark_modified
			row[c].char = ' '
			row[c].modified = mark_modified

	def _newline(self):
		"""Gestisce il ritorno a capo e lo scorrimento verso lo scrollback (solo in CONV)."""
		self.cursor_c = 0
		self.cursor_r += 1
		if self.cursor_r >= self.rows:
			if self.mode == "CONV":
				# Salva la riga più vecchia nello scrollback prima di eliminarla
				oldest_row = self.grid.pop(0)
				self.scrollback.append(oldest_row)
				self.grid.append(self._make_empty_row())
			self.cursor_r = self.rows - 1

	def get_total_lines(self) -> int:
		"""Restituisce il numero totale di righe nel buffer (storico + schermo attivo)."""
		return len(self.scrollback) + self.rows

	def get_visible_rows(self, top_line_index: int, num_rows: int) -> list:
		"""Restituisce 'num_rows' righe da disegnare a partire da top_line_index."""
		all_lines = list(self.scrollback) + self.grid
		return all_lines[top_line_index : top_line_index + num_rows]

	def move_cursor(self, dr: int, dc: int):
		"""Muove il cursore nella griglia 80x24:
		- In Protect Mode (ESC W): vincola il cursore alle sole celle non protette (is_protected == False).
		- In Unprotected Block Mode (EDIT): wrap-around libero su tutta la griglia.
		"""
		if self.protect_mode:
			if not self.has_unprotected_fields():
				self.cursor_r = 0
				self.cursor_c = 0
				return

			if dr != 0:
				# Cerca la prima cella non protetta nella riga successiva/precedente nella direzione dr
				for step in range(1, self.rows + 1):
					cand_r = (self.cursor_r + dr * step) % self.rows
					# Preferisce la stessa colonna se non protetta, altrimenti la prima non protetta della riga
					if not self.grid[cand_r][self.cursor_c].is_protected:
						self.cursor_r = cand_r
						return
					for cand_c in range(self.cols):
						if not self.grid[cand_r][cand_c].is_protected:
							self.cursor_r = cand_r
							self.cursor_c = cand_c
							return

			if dc != 0:
				cand_c = self.cursor_c + dc
				if 0 <= cand_c < self.cols and not self.grid[self.cursor_r][cand_c].is_protected:
					self.cursor_c = cand_c
			return

		# Unprotected Block Mode (EDIT ...; xvs f)
		if dr != 0:
			self.cursor_r = (self.cursor_r + dr) % self.rows
		if dc != 0:
			total_idx = (self.cursor_r * self.cols + self.cursor_c + dc) % (self.rows * self.cols)
			self.cursor_r = total_idx // self.cols
			self.cursor_c = total_idx % self.cols

	def tab_next_field(self, backwards: bool = False):
		"""Salta al prossimo (o precedente) campo non protetto in Block Mode."""
		if self.protect_mode and not self.has_unprotected_fields():
			self.cursor_r = 0
			self.cursor_c = 0
			return
		
		starts = []
		for r in range(self.rows):
			for c in range(self.cols):
				cell = self.grid[r][c]
				prev_prot = True if c == 0 else self.grid[r][c - 1].is_protected
				if not cell.is_protected and prev_prot:
					starts.append((r, c))
		#print(f"[TAB DEBUG page={getattr(self, 'current_page', 1)}]: starts={starts} | r3c0={self.grid[3][0]} | r4c0={self.grid[4][0]}")

		if not starts:
			return

		cur = (self.cursor_r, self.cursor_c)
		if not backwards:
			for pos in starts:
				if pos > cur:
					self.cursor_r, self.cursor_c = pos
					break
			else:
				self.cursor_r, self.cursor_c = starts[0]
		else:
			for pos in reversed(starts):
				if pos < cur:
					self.cursor_r, self.cursor_c = pos
					break
			else:
				self.cursor_r, self.cursor_c = starts[-1]

		if self.on_update_callback:
			self.on_update_callback()

	def write_block_char(self, ch: str):
		"""Scrive un carattere in BLOCK mode (rispettando i campi protetti in Protect Mode)."""
		if self.protect_mode:
			if self.grid[self.cursor_r][self.cursor_c].is_protected:
				# Se la cella corrente è protetta, salta al prossimo campo non protetto
				self.tab_next_field(backwards=False)
				if self.grid[self.cursor_r][self.cursor_c].is_protected:
					return
			self.grid[self.cursor_r][self.cursor_c].char = ch
			self.grid[self.cursor_r][self.cursor_c].modified = True
			# Se la cella successiva è protetta (campo di selezione a 1 carattere come in VIEWPT),
			# sposta il cursore direttamente alla riga/campo successivo
			if self.cursor_c + 1 >= self.cols or self.grid[self.cursor_r][self.cursor_c + 1].is_protected:
				self.tab_next_field(backwards=False)
			else:
				self.cursor_c += 1
			return
		
		# ... resta invariato il ramo Unprotected Block Mode (EDIT) ...
		cell = self.grid[self.cursor_r][self.cursor_c]
		if cell.is_protected:
			return
		cell.char = ch
		if self.cursor_c + 1 < self.cols and not self.grid[self.cursor_r][self.cursor_c + 1].is_protected:
			self.cursor_c += 1
		else:
			self.tab_next_field(backwards=False)
		if self.on_update_callback:
			self.on_update_callback()

	def backspace_block_char(self):
		"""Cancella il carattere precedente in Block Mode se editabile."""
		if self.cursor_c > 0 and not self.grid[self.cursor_r][self.cursor_c - 1].is_protected:
			self.cursor_c -= 1
			self.grid[self.cursor_r][self.cursor_c].char = ' '
		elif not self.grid[self.cursor_r][self.cursor_c].is_protected:
			self.grid[self.cursor_r][self.cursor_c].char = ' '
		if self.on_update_callback:
			self.on_update_callback()

	def has_unprotected_fields(self) -> bool:
		"""Restituisce True se nella pagina corrente esiste almeno una cella non protetta."""
		if not self.protect_mode:
			return True
		for r in range(self.rows):
			for c in range(self.cols):
				if not self.grid[r][c].is_protected:
					return True
		return False

	def build_block_submit(self, aid_code: int = 0x40) -> str:
		"""
		Costruisce il pacchetto di risposta 6530 Block Mode:
		- In Protect Mode (ESC W, self.protect_mode == True):
		  SOH (0x01) + AID + Page + Cursor_Row + Cursor_Col + ETX + NUL (0x03 0x00),
		  lasciando all'host la lettura dei campi modificati via ESC = (_reply_read_screen_eq).
		- In Unprotected Block Mode (ESC N, self.protect_mode == False):
		  SOH (0x01) + AID + Page (0x21) + Cursor_Row + Cursor_Col + [DC1 + Row + Col + dati righe modificate] + ETX + NUL (0x03 0x00).
		"""
		self._last_aid = aid_code
		if self.protect_mode:
			page_byte = chr(0x20 + getattr(self, "current_page", 1))
			header = (
				f"\x01{chr(aid_code)}{page_byte}"
				f"{chr(self.cursor_r + 0x20)}{chr(self.cursor_c + 0x20)}\x03\x00"
			)
			# In TEDIT, qualsiasi AID (Enter 0x56, F1..F16, SF1..SF16) accoda i campi modificati
			# da inviare in risposta a ESC - J (1b 2d 4a)
			if self.is_tedit:
				fields_out = []
				for r in range(self.rows):
					c = 0
					while c < self.cols:
						if not self.grid[r][c].is_protected:
							field_start_c = c
							chars = []
							any_mod = False
							while c < self.cols and not self.grid[r][c].is_protected:
								if self.grid[r][c].modified:
									any_mod = True
									self.grid[r][c].modified = False
								chars.append(self.grid[r][c].char)
								c += 1
							if any_mod:
								text = "".join(chars).rstrip(' ')
								fields_out.append(f"\x11{chr(r + 0x20)}{chr(field_start_c + 0x20)}{text}")
						else:
							c += 1
				self._pending_tedit_fields = ("".join(fields_out) + "\x04") if fields_out else ""
			else:
				self._pending_tedit_fields = ""
			return header
		else:
			# Unprotected Block Mode (ESC N, es. EDIT ...; xvs f):
			# SOH (0x01) + AID + Page (0x21) + Cursor_Row + Cursor_Col + [DC1 + R + C + testo] + ETX + NUL (0x03 0x00)
			out = [
				"\x01",
				chr(aid_code),
				chr(0x21),  # Page 1 (0x20 + 1)
				chr(self.cursor_r + 0x20),
				chr(self.cursor_c + 0x20),
			]
			for r in range(self.rows):
				row_cells = self.grid[r]
				has_mod = any(fc.modified for fc in row_cells)
				if has_mod:
					for fc in row_cells:
						fc.modified = False
					text = "".join(fc.char for fc in row_cells).rstrip(' ')
					out.append("\x11")  # DC1
					out.append(chr(r + 0x20))
					out.append(chr(0x20))
					out.append(text)

			out.append("\x03\x00")
			return "".join(out)
