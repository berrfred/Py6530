# py6530

The objective of this project is to create a 6530 emulation client to connect to HPE NonStop systems. It should run under either Windows, Linux or macOS operating systems, so Python with a PySide6 GUI seemed to be a good choice.

There is no ambition to re-create a full-fledged client such as Comforte MR-Win6530 or CrystalPoint OutsideView, but instead a limited 6530 client application that can run anywhere and connect to NonStop through SSH with either password or private key.

It should however support both conversational and block modes with a few mandatory BLOCK-mode applications supported, so far here is the tested list of BLOCK-mode applications:

- DSM/SCM HPE Maintenance Interface (volume $dsmscm.zdsmscm; run zphihmi)
- EDIT (edit)
- INS Service Control Point (pathcom $scpa; run logon)
- SYSBUSY (sysbusy)
- TEDIT (tedit)
- VIEWPOINT (viewpt)

## Function Keys

I made an effort to auto enable/disable the function keys (F1..F16, SF1..SF16) and adapt the tooltips when presented by an application as a key[=-]value pair in the last 5 rows. Also note that unavailable physical keys from 13 to 16 are emulated with Ctrl+F3..F6 and Ctrl+Shift+F3..F6.

Only two applications use an harcoded list of function keys:

- EDIT  

	- F1  = Page Up (like keyboard physical key)  
	- F2  = Page Down (like keyboard physical key)  
	- F3  = Back 8 lines  
	- F4  = Ahead 8 lines  
	- F5  = Insert 1 line  
	- F6  = Cut 1 line  
	- F7  = Get line  
	- F8  = Copy line  
	- F9  = Break line  
	- F10 = Join line  
	- 
	- Shift + F1  = BOF  
	- Shift + F2  = EOF  
	- Shift + F3  = Back 1 line  
	- Shift + F4  = Ahead 1 line  
	- Shift + F5  = Insert page  
	- Shift + F6  = Cut page  
	- Shift + F7  = Get page  
	- Shift + F8  = Copy page  
	- Shift + F12 = Insert col (on all lines of current page)  
	- Shift + F16 = Exit  

- SYSBUSY  

	- F1 = Process  
	- F2 = CPU  
	- Shift + F16 = exit  

## Connection Profiles

A .py6530 folder under your home directory might be a good choice to save and load your *Connection profiles* with command history but they can be saved anywhere as independent json files.

## Requirements

The GUI uses the Qt framework for Python (**PySide6**) and the following packages have also been used:
```
 asyncssh
 bcrypt (to handle modern OpenSSH format -----BEGIN OPENSSH PRIVATE KEY-----)
 pynacl (if ppk private key format needs to be handled)
 qasync
 ```

I also tried to stick to the Tango color palette, so far no flexible color management has been introduced ... maybe one day.

## 📥 Download and Installation

Download the latest version for your operating system from the [Releases](https://github.com<TUO_USERNAME>/py6530/releases/latest) page.

---

### 🐧 Linux
1. Download **`py6530-linux-x64.tar.gz`**.
2. Open the terminal in the folder where you have downloaded the file and extract it:
   ```bash
   tar -xzvf py6530-linux-x64.tar.gz
   cd py6530
   ```
3. Run the installation script (no admin rights required):
   ```bash
   ./install.sh
   ```
4. The application will be installed under `~/.local/opt/py6530` e will automatically appear in the **application menu** of your system.

---

### 🪟 Windows
1. Scarica il file **`py6530-windows-x64.zip`**.
2. **Importante:** Fai clic destro sul file `.zip` e seleziona **Estrai tutto...** (non avviare il programma dall'anteprima del file compresso).
3. Apri la cartella estratta `py6530` e fai doppio clic su **`py6530.exe`**.
   * *Consiglio:* Per creare un'icona sul desktop, fai clic destro su `py6530.exe` -> **Invia a** -> **Desktop (crea collegamento)**.

> **Nota al primo avvio (Windows SmartScreen):** Se compare la schermata blu *"PC protetto da Windows"*, clicca su **Ulteriori informazioni** e poi su **Esegui comunque**. Questo avviso compare solo la prima volta perché l'applicazione non utilizza un certificato commerciale a pagamento.

---

### 🍎 macOS
1. Scarica il file **`py6530-macos-universal.zip`** e fai doppio clic per estrarlo.
2. Trascina **`py6530.app`** dentro la cartella **Applicazioni** del Finder.

> **Nota al primo avvio (Apple Gatekeeper):** Se macOS blocca l'apertura con l'avviso *"Impossibile aprire py6530 perché lo sviluppatore non può essere verificato"*:
> 1. Fai clic su **OK** o **Fine** per chiudere l'avviso.
> 2. Apri **Impostazioni di Sistema** -> **Privacy e sicurezza**.
> 3. Scorri verso il basso fino alla sezione Sicurezza e clicca su **Apri comunque** accanto al messaggio relativo a `py6530.app`.
> 4. Dalla volta successiva l'app si aprirà normalmente con un doppio clic.

---

## 🛠️ Running from source code (Developers)

Should you prefer running the application through the Python interpreter:

```bash
git clone https://github.com/berrfred/py6530.git
cd py6530
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Addendum

The application was not built following a strict technical specification but it is the result of many debugging sessions to check and compare with MR-Win6530 exchanged TX/RX packets.

After understanding the **term_type** `TN6530-8` to be used, our connection was initially stuck at **STN82** and debugging has been very useful to understand how to get to **STN44** stage.  Also building the Machine State for BLOCK mode required a lot of debugging and non-regression tests as applications were added to the tested and supported list.  Also Gemini proved as a good help to identify every useful state by analyzing both traces and snapshots.

```
STN00 Connected to STN B55 2026/12/06 08:34 \SVIMI6.$ZPTY.#ZWN1065
STN46 Secure SSH session: TN6530-8 password aes256-ctr hmac-sha2-256
STN81 Client IP address: 10.127.64.37 port 33089
STN82 SSH external user NODE.MGR, Guardian system user NODE.MGR

STN44 Application $Y3FB  has connected to this window

TACL (T9205H01 - 29MAR2024), Operating System L06, Release L24.08.02
(C) Copyright 2005-2016 Hewlett Packard Enterprise Development LP
```

### Generating an STN trace (binary file)

Enable STN tracing:

```
$SYSTEM.ZSSH.STNCOM
OPEN $ZPTY
TRACE ON $dsmscm.tr6530.TR6530xy
```

Open another TACL session through a working client such as MR-Win6530 and take note of the session number, e.g. $ZPTY.#ZWN1065.
The generated trace will provide very useful information on the exchanged bytes between client and server ...

Stop STN tracing:

```
$SYSTEM.ZSSH.STNCOM
OPEN $ZPTY
TRACE OFF
```

### Formatting an STN trace (readable file)

Run the following command - e.g. with active capture logging under MR-Win6530 - so you should obtain a readable file on your local computer.

```
$SYSTEM.ZSSH.GTRED /IN $dsmscm.tr6530.TR6530xy/
```
