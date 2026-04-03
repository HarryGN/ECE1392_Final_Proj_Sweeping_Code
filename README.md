# Virtuoso Skillbridge Automation (Windows + ug51)

## 0) Start skillbridge server in Virtuoso (ug51 CIW)

In Virtuoso CIW on ug51, run:

```lisp
; Load the skillbridge SKILL server script (adjust path to your remote Python env)
load("/path/to/venv/lib/python3.x/site-packages/skillbridge/server/python_server.il")

; Start server with id "5055" (Linux side creates /tmp/skill-server-5055.sock)
pyStartServer(?id "5055" ?logLevel "INFO")
```

If server is already running:

```lisp
pyKillServer()
pyStartServer(?id "5055" ?logLevel "INFO")
```

## 1) Open SSH tunnel from local TCP 5055 to remote Unix socket

In a new Windows PowerShell terminal:

```powershell
ssh -L 5055:/tmp/skill-server-5055.sock guanhao7@ug51.eecg.toronto.edu
```

Keep this terminal open while running Python automation.

## 2) Install Python package

```powershell
pip install skillbridge==1.2.19
```

## 3) Run automation script

```powershell
python virtuoso_skillbridge_automation.py --lib <YOUR_LIB>
```

Optional arguments:

- `--cell TX_Replica`
- `--view schematic`
- `--port 5055`
- `--prbs-cell PRBS7_GEN`

## What the script does

- Connects to Virtuoso via `Workspace(port=5055)` (with compatibility fallbacks).
- Opens `TX_Replica` and checks instance naming.
- If an instance is named `I0`, it renames it to `I0<7:0>`.
- Attempts a DC Spectre run and prints drain current outputs.
- Creates a PRBS-7 schematic skeleton in a new cell.

## Important notes

- Cadence/skillbridge APIs differ by site and version; this script probes available functions.
- You may need to map symbol/library names for DFF/XOR to your own digital library.
- For exact drain current expression names, run one known-good ADE DC sim once and copy output names.
- If connection opens but first command resets, most likely the remote skillbridge server is not running
	in CIW, or the tunnel is forwarding to the wrong endpoint.
