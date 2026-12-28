from enum import Enum
from PySide6.QtGui import QColor

class TangoColor(Enum):
	# --- PALETTE UFFICIALE TANGO (27 colori) ---

	# Butter (Giallo)
	BUTTER_LIGHT = "#fce94f"
	BUTTER_MEDIUM = "#edd400"
	BUTTER_DARK = "#c4a000"

	# Orange (Arancione)
	ORANGE_LIGHT = "#fcaf3e"
	ORANGE_MEDIUM = "#f57900"
	ORANGE_DARK = "#ce5c00"

	# Chocolate (Marrone)
	CHOCOLATE_LIGHT = "#e9b96e"
	CHOCOLATE_MEDIUM = "#c17d11"
	CHOCOLATE_DARK = "#8f5902"

	# Chameleon (Verde brillante)
	CHAMELEON_LIGHT = "#8ae234"
	CHAMELEON_MEDIUM = "#73d216"
	CHAMELEON_DARK = "#4e9a06"

	# Sky Blue (Azzurro / Blu)
	SKY_BLUE_LIGHT = "#729fcf"
	SKY_BLUE_MEDIUM = "#3465a4"
	SKY_BLUE_DARK = "#204a87"

	# Plum (Viola / Prugna)
	PLUM_LIGHT = "#ad7fa8"
	PLUM_MEDIUM = "#75507b"
	PLUM_DARK = "#5c3566"

	# Scarlet Red (Rosso)
	SCARLET_RED_LIGHT = "#ef2929"
	SCARLET_RED_MEDIUM = "#cc0000"
	SCARLET_RED_DARK = "#a40000"

	# Aluminium Light (Grigi chiari / Bianchi)
	ALUMINIUM_1_LIGHT = "#eeeeec"
	ALUMINIUM_1_MEDIUM = "#d3d7cf"
	ALUMINIUM_1_DARK = "#babdb6"

	# Aluminium Dark (Grigi scuri / Neri)
	ALUMINIUM_2_LIGHT = "#888a85"
	ALUMINIUM_2_MEDIUM = "#555753"
	ALUMINIUM_2_DARK = "#2e3436"

	# --- ESTENSIONE WIKIMEDIA / GRAPHIC LAB (6 colori) ---

	# Wp BioGreen (Verde naturale)
	WP_BIOGREEN_LIGHT = "#b8e356"	#30e030				
	WP_BIOGREEN_MEDIUM = "#8bb82d"	#32cc32
	WP_BIOGREEN_DARK = "#5c7a1e"	#00b000

	# Wp FocusRed (Rosso cremisi)
	WP_FOCUSRED_LIGHT = "#ff5c8a"	#f07568
	WP_FOCUSRED_MEDIUM = "#d92659"	#e0584e
	WP_FOCUSRED_DARK = "#99143a"	#b00000

	@property
	def hex(self) -> str:
		"""Restituisce la stringa esadecimale (utile per QSS)."""
		return self.value

	@property
	def qcolor(self) -> QColor:
		"""Restituisce un'istanza QColor pronta all'uso."""
		return QColor(self.value)

	def with_alpha(self, alpha: int) -> QColor:
		"""Restituisce un QColor con trasparenza (0-255)."""
		color = QColor(self.value)
		color.setAlpha(alpha)
		return color
