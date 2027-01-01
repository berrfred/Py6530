import asyncio
import asyncssh
import sys
from datetime import datetime

from PySide6.QtCore import QThread

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- SSH Connection
#-------------------------------------------------------------------------------------------------------------------------------------------

class _SSHWorkerThread(QThread):
	def __init__(self, target_fn, args):
		super().__init__()
		self._target_fn = target_fn
		self._args = args

	def run(self):
		self._target_fn(*self._args)


class NonStopSSHClient:
	def __init__(self, on_data_callback, on_status_callback=None, debug_dump=False):
		self.on_data_callback = on_data_callback
		self.on_status_callback = on_status_callback
		self.debug_dump = debug_dump
		self.conn = None
		self.process = None
		self._loop = None
		self._thread = None
		self._telnet_buf = bytearray()
		self.remote_echo = False
		self._initial_proactive_sent = False
		self._linemode_mask = 0x05

	def start(self, host, port, username, password=None, key_path=None, passphrase=None):
		self._telnet_buf.clear()
		self.remote_echo = False
		self._initial_proactive_sent = False
		self._linemode_mask = 0x05
		self._thread = _SSHWorkerThread(
			self._run_loop,
			(host, port, username, password, key_path, passphrase)
		)
		self._thread.start()

	def _run_loop(self, host, port, username, password, key_path, passphrase):
		if sys.platform == "win32":
			self._loop = asyncio.SelectorEventLoop()
		else:
			self._loop = asyncio.new_event_loop()
		asyncio.set_event_loop(self._loop)
		try:
			self._loop.run_until_complete(
				self._connect_and_read(host, port, username, password, key_path, passphrase)
			)
		finally:
			self._loop.close()

	async def _connect_and_read(self, host, port, username, password, key_path, passphrase):
		log_file = None
		had_error = False
		try:
			connect_kwargs = {
				"host": host,
				"port": port,
				"username": username,
				"known_hosts": None,
				"agent_path": None,		# Disable automatic use of system ssh-agent
			}

			if key_path:
				connect_kwargs["client_keys"] = [key_path]
				if passphrase:
					connect_kwargs["passphrase"] = passphrase
			else:
				connect_kwargs["client_keys"] = []	# Prevent automatic read of ~/.ssh/*
			
			if password:
				connect_kwargs["password"] = password

			self.conn = await asyncssh.connect(**connect_kwargs)

			self.process = await self.conn.create_process(
				encoding=None,
				term_size=(80, 24),
				term_type="TN6530-8"
			)

			if self.on_status_callback:
				self.on_status_callback("CONNECTED", "")

			if self.debug_dump:
				fname = f"dump_6530_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
				log_file = open(fname, "wb")

			while not self.process.stdout.at_eof():
				data = await self.process.stdout.read(4096)
				if not data:
					break

				if log_file:
					log_file.write(b"\n--- RX ---\n" + data)
					log_file.flush()

				print("RX:", data.hex(' '))

				clean_str = await self._handle_telnet_iac(data)
				if clean_str and self.on_data_callback:
					self.on_data_callback(clean_str)

		except Exception as e:
			had_error = True
			if self.on_data_callback:
				self.on_data_callback(f"\r\n[ERRORE CONNESSIONE SSH]: {e}\r\n")
			if self.on_status_callback:
				self.on_status_callback("ERROR", str(e))
		finally:
			if log_file:
				log_file.close()
			self.process = None
			self.conn = None
			if not had_error and self.on_status_callback:
				self.on_status_callback("DISCONNECTED", "")

	def _write_telnet(self, payload: bytes) -> bool:
		"""Invia una sequenza di negoziazione Telnet IAC a STN e la stampa su console."""
		if self.process and not self.process.stdin.is_closing():
			print("TX TELNET:", payload.hex(' '))
			self.process.stdin.write(payload)
			return True
		return False

	async def _handle_telnet_iac(self, data: bytes) -> str:
		IAC         = 255 # 0xFF
		DONT        = 254 # 0xFE
		DO          = 253 # 0xFD
		WONT        = 252 # 0xFC
		WILL        = 251 # 0xFB
		SB          = 250 # 0xFA
		SE          = 240 # 0xF0

		BINARY      = 0   # 0x00
		ECHO        = 1   # 0x01
		SGA         = 3   # 0x03
		TTYPE       = 24  # 0x18
		EOR         = 25  # 0x19
		NAWS        = 31  # 0x1F
		LINEMODE    = 34  # 0x22
		NEW_ENVIRON = 39  # 0x27

		self._telnet_buf.extend(data)
		buf = self._telnet_buf
		out = bytearray()
		i = 0
		n = len(buf)
		wrote = False

		while i < n:
			if buf[i] == IAC:
				if i + 1 >= n:
					break

				cmd = buf[i + 1]
				if cmd == IAC:
					out.append(IAC)
					i += 2
					continue

				if cmd in (DO, DONT, WILL, WONT):
					if i + 2 >= n:
						break
					opt = buf[i + 2]

					if cmd == DO:
						if opt == BINARY:
							wrote |= self._write_telnet(bytes([IAC, WILL, BINARY]))
						elif opt == TTYPE:
							wrote |= self._write_telnet(bytes([IAC, WILL, TTYPE]))
						elif opt == EOR:
							wrote |= self._write_telnet(bytes([IAC, WILL, EOR]))
						elif opt == LINEMODE:
							wrote |= self._write_telnet(bytes([IAC, WILL, LINEMODE]))
							wrote |= self._write_telnet(bytes([IAC, SB, LINEMODE, 1, 1, IAC, SE]))
							self.remote_echo = False
						elif opt == NAWS:
							wrote |= self._write_telnet(bytes([IAC, WILL, NAWS]))
							wrote |= self._write_telnet(bytes([IAC, SB, NAWS, 0, 80, 0, 24, IAC, SE]))
						elif opt == SGA:
							wrote |= self._write_telnet(bytes([IAC, WILL, SGA]))
						elif opt == NEW_ENVIRON:
							wrote |= self._write_telnet(bytes([IAC, WILL, NEW_ENVIRON]))
							wrote |= self._write_telnet(bytes([IAC, SB, NEW_ENVIRON, 0, IAC, SE]))
						else:
							wrote |= self._write_telnet(bytes([IAC, WONT, opt]))

					elif cmd == WILL:
						if opt == BINARY:
							wrote |= self._write_telnet(bytes([IAC, DO, BINARY]))
						elif opt == ECHO:
							wrote |= self._write_telnet(bytes([IAC, DO, ECHO]))
							if self._initial_proactive_sent:
								self.remote_echo = True
						elif opt == SGA:
							wrote |= self._write_telnet(bytes([IAC, DO, SGA]))
						elif opt == EOR:
							wrote |= self._write_telnet(bytes([IAC, DO, EOR]))
						else:
							wrote |= self._write_telnet(bytes([IAC, DONT, opt]))

					elif cmd == WONT:
						if opt == ECHO:
							wrote |= self._write_telnet(bytes([IAC, DONT, ECHO]))
							self.remote_echo = False

					i += 3
					continue

				elif cmd == SB:
					end_sb = buf.find(bytes([IAC, SE]), i + 2)
					if end_sb == -1:
						break
					opt = buf[i + 2] if i + 2 < end_sb else None
					if opt == TTYPE and i + 3 < end_sb and buf[i + 3] == 1:
						resp = bytes([IAC, SB, TTYPE, 0]) + b"TN6530-8" + bytes([IAC, SE])
						wrote |= self._write_telnet(resp)
					elif opt == LINEMODE and i + 3 < end_sb:
						sub_cmd = buf[i + 3]
						if sub_cmd == 1 and i + 4 < end_sb:
							# LINEMODE MODE -> usa MODE_EDIT (0x01) | MODE_ACK (0x02) = 0x03 (senza TRAPSIG 0x04)
							self._linemode_mask = 0x01
							ack_mode = bytes([IAC, SB, LINEMODE, 1, 0x03, IAC, SE])
							wrote |= self._write_telnet(ack_mode)
					i = end_sb + 2
					continue

				else:
					# Altri comandi Telnet a 2 byte (es. IAC EOR = 0xFF 0xEF, IAC NOP = 0xFF 0xF1)
					i += 2
					continue

			out.append(buf[i])
			i += 1

		del self._telnet_buf[:i]
		
		# Quando STN entra in Block Mode (04 01 'B'), invia LINEMODE MODE 0x00 (RFC 1184)
		# per disabilitare il line-editing su STN senza alterare i byte del pacchetto 6530
		if b"\x04\x01\x42\x03\x00" in out:
			wrote |= self._write_telnet(bytes([IAC, SB, LINEMODE, 1, 0x00, IAC, SE]))
		elif b"\x04\x01\x43\x03\x00" in out:
			wrote |= self._write_telnet(bytes([IAC, SB, LINEMODE, 1, 0x05, IAC, SE]))

		if not self._initial_proactive_sent and wrote:
			self._initial_proactive_sent = True
			proactive = bytes([
				IAC, WILL, TTYPE,
				IAC, WILL, LINEMODE,
			])
			wrote |= self._write_telnet(proactive)

		if wrote:
			await self.process.stdin.drain()

		return out.decode('latin-1', errors='replace')

	def send(self, data: str):
		if self.process and self._loop and not self.process.stdin.is_closing():
			raw = data.encode('latin-1', errors='replace')
			if not raw.endswith(b'\x03\x00'):
				raw = raw.replace(b'\r', b'\r\x00')
			if self.debug_dump:
				print("TX:", raw.hex(' '))
			self._loop.call_soon_threadsafe(self.process.stdin.write, raw)

	def close(self):
		if self._loop and self.conn:
			self._loop.call_soon_threadsafe(self.conn.close)
