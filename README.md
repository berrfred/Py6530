# py6530

The objective of this project is to create a 6530 emulation client to connect to HPE NonStop systems. It should run under either Windows, Linux or macOS operating systems, so Python with a PySide6 GUI seemed to be a good choice.

There is no ambition to re-create a full-fledged client such as ***Comforte MR-Win6530*** or ***CrystalPoint OutsideView***, but instead a lightweight 6530 client application that can run _anywhere_ and connect to NonStop through SSH with either password or private key.  Other terminal types are already addressed by plenty of other free and commercial applications while 6530 is much more difficult to find.

It should however support every feature of a 6530-terminal, in particular both conversational and block modes with a few mandatory BLOCK-mode applications. Any application could potentially be added but here is the currently supported and tested list of BLOCK-mode applications:

- DSM/SCM HPE Maintenance Interface (volume $dsmscm.zdsmscm; run zphihmi)
- EDIT (edit)
- INS Service Control Point (pathcom $scpa; run logon)
- SYSBUSY (sysbusy)
- TEDIT (tedit) ==> *only partially tested since I am not an expert of TEDIT and I definitely prefer EDIT*
- VIEWPOINT (viewpt)
- VIEWSYS (viewsys)

## Function Keys

I made an effort to auto-enable/disable the function keys (F1..F16, SF1..SF16) and adapt the tooltips when presented by an application as a key[=-]value pair in the last 5 rows. Also keep in mind that unavailable physical keys from 13 to 16 are emulated with Ctrl+F3..F6 and Ctrl+Shift+F3..F6, in addition to the provided toolbar.

Only three applications use an hardcoded list of function keys:

- EDIT  

	```ini
		F1  = Page Up (like keyboard physical key)  
		F2  = Page Down (like keyboard physical key)  
		F3  = Back 8 lines  
		F4  = Ahead 8 lines  
		F5  = Insert 1 line  
		F6  = Cut 1 line  
		F7  = Get line  
		F8  = Copy line  
		F9  = Break line  
		F10 = Join line  

		Shift + F1  = BOF  
		Shift + F2  = EOF  
		Shift + F3  = Back 1 line  
		Shift + F4  = Ahead 1 line  
		Shift + F5  = Insert page  
		Shift + F6  = Cut page  
		Shift + F7  = Get page  
		Shift + F8  = Copy page  
		Shift + F12 = Insert col (on all lines of current page)  
		Shift + F16 = Exit  
	```

- SYSBUSY  

	```ini
		F1 = Process  
		F2 = CPU  
		Shift + F16 = exit  
	```

- TEDIT

	```
		F1  = Command
		F2  = End of line
		F3  = Line
		F4  = Mark
		F5  = Goto
		F6  = Window
		F7  = Region
		F8  = Define
		F9  = Note
		F10 = Retrieve
		F11 = Find next
		F12 = Search
		F13 = Tab
		F14 = Undo
		F15 = Help
		F16 = Cancel

		Shft + F1  = Open
		Shft + F2  = Align
		Shft + F3  = Copy
		Shft + F4  = Move
		Shft + F5  = Insert
		Shft + F6  = Delete
		Shft + F7  = Page back
		Shft + F8  = Page forward
		Shft + F9  = Previous
		Shft + F10 = Lowercase
		Shft + F11 = Find previous
		Shft + F12 = Replace
		Shft + F13 = Backtab
		Shft + F14 = Redo
		Shft + F15 = Options
		Shft + F16 = Exit
	```

## Connection Profiles

A .py6530 folder under your home directory might be a good choice to save and load your *Connection profiles* with hostname, username and command history but they can be saved anywhere as independent json files.

## Requirements

The GUI uses the Qt framework for Python (**PySide6**) and the following packages have also been used:

```
 asyncssh
 bcrypt (to handle modern OpenSSH format -----BEGIN OPENSSH PRIVATE KEY-----)
 pynacl (if ppk private key format needs to be handled)
 qasync
 ```

I also tried to stick to the Tango color palette and so far no flexible color management has been introduced ... maybe one day themes could be handled but this is not the priority.

## 📥 Download and Installation

Download the latest version for your operating system from the [Releases](https://github.com/berrfred/py6530/releases/latest) page.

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
1. Download **`py6530-windows-x64.zip`**.
2. **Important:** Right click on file `.zip` and select **Extract all...** (do not run the program from the preview of the compressed file).
3. Open the extracted folder `py6530` and double-click on **`py6530.exe`**.
   * *Advise:* To create an icon on desktop, right click on `py6530.exe` -> **Sent to** -> **Desktop (create link)**.

> **Note on first run (Windows SmartScreen):** Should a blu screen *"PC protetto da Windows"* appear, click on **Further information** and then on **Run anyway**. This alert appears only the first time because the applicazione does not use a commercial certificate.

---

### 🍎 macOS
1. Download **`py6530-macos-universal.zip`** and double-click to extract.
2. Drag **`py6530.app`** inside folder **Applications** of Finder.

> **Note on first run (Apple Gatekeeper):** Should macOS block the opening with a message like *"Cannot open py6530 because the authenticity of developer cannot be verified"*:
> 1. Click on **OK** or **End** to close the alert.
> 2. Open **System settings** -> **Privacy and security**.
> 3. Scroll down until Security section and click on **Open anyway** besides `py6530.app`.
> 4. From now on the app will normally open with a double-click.

---

## 🛠️ Running from source code (Developers)

Should you prefer running the application through your system's Python interpreter:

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

After understanding the **term_type** `TN6530-8` to be used, our connection was initially stuck at **STN82** and debugging has been very useful to understand how to get to **STN44** stage.  Also building the Machine State for BLOCK mode required a lot of debugging and non-regression tests as applications were added to the tested and supported list.

STNCOM (under $system.zssh) and its ability to trace a 6530 dialog combined with GTRED to convert a trace into a human-readable output have revealed unvaluable tools.

Last but not least, Gemini provided a precious help to identify every useful state by analyzing both traces and GUI snapshots.

Below an example of banner that gets printed after successful connection:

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
The generated trace will provide very useful information on the exchanged bytes between client and server.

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
