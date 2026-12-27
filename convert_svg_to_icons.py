from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from PIL import Image
import io

app = QApplication([])
pixmap = QIcon("ui/logo.svg").pixmap(512, 512)
buffer = io.BytesIO()
pixmap.toImage().save("ui/logo.png", "PNG")

img = Image.open("ui/logo.png")
img.save("ui/logo.ico", format="ICO", sizes=[(16,16), (32,32), (48,48), (64,64), (128,128), (256,256)])
img.save("ui/logo.icns", format="ICNS")
print("Icone create con successo in ui/!")
