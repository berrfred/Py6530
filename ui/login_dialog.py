from PySide6.QtWidgets import (
	QApplication,
	QCheckBox,
	QDialog,
	QFileDialog,
	QFormLayout,
	QHBoxLayout,
	QVBoxLayout,
	QLineEdit,
	QPushButton,
	QStyle
)

from ui.utils import TangoIcon

#-------------------------------------------------------------------------------------------------------------------------------------------
#--- GUI Login Dialog
#-------------------------------------------------------------------------------------------------------------------------------------------
class LoginDialog(QDialog):
	def __init__(self, parent=None):
		super().__init__(parent)
		self.setWindowTitle("NonStop (SSH / TN6530) connection")
		self.setMinimumWidth(640)

		layout = QVBoxLayout(self)
		form = QFormLayout()

		self.host_input = QLineEdit()
		self.host_input.setPlaceholderText("e.g. 10.224.115.105 or svimi6.telecomitalia.local")

		self.port_input = QLineEdit("22")

		self.user_input = QLineEdit()
		self.user_input.setPlaceholderText("e.g. NODE.MGR")

		self.pass_input = QLineEdit()
		self.pass_input.setEchoMode(QLineEdit.Password)
		self.pass_input.setPlaceholderText("Leave empty if using a private key")

		# Selezione chiave SSH
		key_layout = QHBoxLayout()
		self.key_input = QLineEdit()
		self.key_input.setPlaceholderText("Path for private key")
		btn_browse = QPushButton("Select Private Key...")
		btn_browse.setIcon(TangoIcon.get("Tango/unlock", QStyle.SP_FileDialogContentsView, self.style()))
		btn_browse.clicked.connect(self._browse_key)
		key_layout.addWidget(self.key_input)
		key_layout.addWidget(btn_browse)

		# Campo Passphrase per chiave privata protetta
		self.passphrase_input = QLineEdit()
		self.passphrase_input.setEchoMode(QLineEdit.Password)
		self.passphrase_input.setPlaceholderText("Passphrase for protected private key")

		self.dump_checkbox = QCheckBox("Save raw HEX for 6530 protocol debugging")

		form.addRow("Host / IP:", self.host_input)
		form.addRow("SSH Port:", self.port_input)
		form.addRow("Username:", self.user_input)
		form.addRow("Password:", self.pass_input)
		form.addRow("Private Key:", key_layout)
		form.addRow("Passphrase:", self.passphrase_input)
		form.addRow("", self.dump_checkbox)

		layout.addLayout(form)
		
		# Pulsanti Connect e Cancel in basso a destra
		btn_layout = QHBoxLayout()
		btn_layout.addStretch()

		btn_cancel = QPushButton("Cancel")
		btn_cancel.setIcon(TangoIcon.get("Tango/network-disconnect", QStyle.SP_DialogCancelButton, self.style()))
		btn_cancel.clicked.connect(self.reject)
		
		btn_connect = QPushButton("Connect")
		btn_connect.setDefault(True)
		btn_connect.setIcon(TangoIcon.get("Tango/network-connect", QStyle.SP_DialogApplyButton, self.style()))
		btn_connect.clicked.connect(self.accept)

		btn_layout.addWidget(btn_cancel)
		btn_layout.addWidget(btn_connect)
		layout.addLayout(btn_layout)

	def _browse_key(self):
		path, _ = QFileDialog.getOpenFileName(self, "Select Private Key")
		if path:
			self.key_input.setText(path)

	def get_config(self) -> dict:
		try:
			port = int(self.port_input.text().strip() or "22")
		except ValueError:
			port = 22

		return {
			"host": self.host_input.text().strip(),
			"port": port,
			"username": self.user_input.text().strip(),
			"password": self.pass_input.text() or None,
			"key_path": self.key_input.text().strip() or None,
			"passphrase": self.passphrase_input.text() or None,
			"debug_dump": self.dump_checkbox.isChecked(),
		}
