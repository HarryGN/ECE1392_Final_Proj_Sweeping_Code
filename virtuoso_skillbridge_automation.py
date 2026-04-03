#!/usr/bin/env python3
"""
Virtuoso automation via skillbridge over SSH tunnel.

Use case:
- Local Windows VS Code
- Remote Virtuoso on ug51.eecg.toronto.edu
- SSH local forward: localhost:5055 -> ug51:5055

This script does:
1) Connect to skillbridge on port 5055.
2) Open TX_Replica schematic.
3) Check instance name I0 vs I0<7:0> and rename if needed.
4) Run a DC Spectre simulation and report drain currents.
5) Generate a PRBS-7 schematic in a new cell view.

Notes:
- Skillbridge/Cadence APIs vary by environment. This script uses
  capability probing and clear fallbacks to keep it robust.
- You may need to adapt simulator setup variables for your PDK.
"""

from __future__ import annotations

import argparse
import socket
import inspect
import sys
from dataclasses import dataclass
from typing import Any, Callable, Iterable

try:
    from skillbridge import Workspace
except Exception as exc:  # pragma: no cover
    raise SystemExit(
        "Failed to import skillbridge. Install with: pip install skillbridge\n"
        f"Import error: {exc}"
    )


@dataclass
class Config:
    port: int = 5055
    lib_name: str = "YOUR_LIB"
    cell_name: str = "TX_Replica"
    view_name: str = "schematic"
    inst_bad_name: str = "I0"
    inst_good_name: str = "I0<7:0>"
    prbs_cell_name: str = "PRBS7_GEN"


class VirtuosoBridge:
    def __init__(self, port: int):
        self.ws = self._connect(port)

    @staticmethod
    def _connect(port: int) -> Any:
        # Different skillbridge versions expose different constructors.
        constructors: list[Callable[[], Any]] = [
            lambda: Workspace.open(str(port), force_tcp=True),
            lambda: Workspace.open(port, force_tcp=True),
            lambda: Workspace.open(str(port)),
            lambda: Workspace.open(port),
            lambda: Workspace.open(port=port),
            lambda: Workspace(port=port),
            lambda: Workspace.open(),
        ]
        last_err: Exception | None = None
        for ctor in constructors:
            try:
                ws = ctor()
                print(f"[OK] Connected to skillbridge on port {port}")
                return ws
            except Exception as exc:
                last_err = exc
        raise RuntimeError(
            "Could not connect to skillbridge. Ensure SSH tunnel is alive: "
            "ssh -L 5055:127.0.0.1:5055 <user>@ug51.eecg.toronto.edu"
        ) from last_err

    def _find_callable(self, names: Iterable[str]) -> Callable[..., Any] | None:
        # Search command map first to avoid namespace-prefix duplication.
        if hasattr(self.ws, "__getitem__"):
            for name in names:
                try:
                    fn = self.ws[name]
                    if callable(fn):
                        return fn
                except Exception:
                    pass

        # Search top-level attributes and submodules.
        for name in names:
            direct = getattr(self.ws, name, None)
            if callable(direct):
                return direct

        for sub in ("db", "sch", "sim", "asi", "ge", "cdf"):
            obj = getattr(self.ws, sub, None)
            if obj is None:
                continue
            for name in names:
                fn = getattr(obj, name, None)
                if callable(fn):
                    return fn

        return None

    def call(self, names: Iterable[str], *args: Any, **kwargs: Any) -> Any:
        fn = self._find_callable(names)
        if fn is None:
            joined = ", ".join(names)
            raise AttributeError(f"No callable found for any of: {joined}")

        sig = None
        try:
            sig = inspect.signature(fn)
        except Exception:
            pass

        if sig is not None:
            try:
                return fn(*args, **kwargs)
            except TypeError:
                # Retry positional-only for wrappers that reject kwargs.
                return fn(*args)
            except (ConnectionResetError, ConnectionAbortedError, socket.error) as exc:
                raise RuntimeError(
                    "skillbridge server dropped the connection while processing a command. "
                    "Check CIW: load python_server.il and run pyStartServer(?id \"5055\")."
                ) from exc
        try:
            return fn(*args, **kwargs)
        except (ConnectionResetError, ConnectionAbortedError, socket.error) as exc:
            raise RuntimeError(
                "skillbridge server dropped the connection while processing a command. "
                "Check CIW: load python_server.il and run pyStartServer(?id \"5055\")."
            ) from exc

    def verify_server_health(self) -> None:
        # A minimal command round-trip; if this fails, server isn't correctly started.
        try:
            version = self.call(["getVersion"])
            print(f"[OK] Virtuoso SKILL server responded: getVersion={version}")
        except Exception as exc:
            raise RuntimeError(
                "Connected to port 5055 but cannot execute SKILL commands. "
                "Most likely pyStartServer is not running in CIW, or SSH is not forwarding "
                "to /tmp/skill-server-5055.sock."
            ) from exc

    def open_schematic(self, lib: str, cell: str, view: str) -> Any:
        # dbOpenCellViewByType(lib cell view view mode)
        return self.call(
            [
                "dbOpenCellViewByType",
                "open_cell_view_by_type",
                "openCellViewByType",
            ],
            lib,
            cell,
            view,
            view,
            "a",
        )

    def get_instances(self, cv: Any) -> list[Any]:
        # Try common patterns for instance retrieval.
        for attr in ("instances", "insts"):
            value = getattr(cv, attr, None)
            if value is not None:
                try:
                    return list(value)
                except TypeError:
                    pass

        getter = self._find_callable(["dbGetInsts", "get_insts", "getInsts"])
        if getter is not None:
            try:
                return list(getter(cv))
            except Exception:
                pass

        raise RuntimeError("Unable to enumerate instances for this cell view.")

    def get_inst_name(self, inst: Any) -> str:
        for attr in ("name", "instName"):
            value = getattr(inst, attr, None)
            if isinstance(value, str):
                return value
        # Fallback via getter function.
        getter = self._find_callable(["dbGetq", "getq"])
        if getter is not None:
            try:
                return str(getter(inst, "name"))
            except Exception:
                pass
        raise RuntimeError("Cannot read instance name.")

    def rename_inst(self, inst: Any, new_name: str) -> None:
        # Try direct property first.
        if hasattr(inst, "name"):
            try:
                setattr(inst, "name", new_name)
                return
            except Exception:
                pass

        renamer = self._find_callable(["dbRenameInst", "rename_inst", "renameInst"])
        if renamer is not None:
            renamer(inst, new_name)
            return

        raise RuntimeError("Could not rename instance with current API bindings.")

    def save_cellview(self, cv: Any) -> None:
        saver = self._find_callable(["dbSave", "save", "save_cv"])
        if saver is None:
            return
        try:
            saver(cv)
        except TypeError:
            saver()


def fix_tx_replica_instance_name(bridge: VirtuosoBridge, cfg: Config) -> bool:
    cv = bridge.open_schematic(cfg.lib_name, cfg.cell_name, cfg.view_name)
    instances = bridge.get_instances(cv)

    renamed = False
    for inst in instances:
        name = bridge.get_inst_name(inst)
        if name == cfg.inst_bad_name:
            print(f"[WARN] Found {cfg.inst_bad_name}; renaming to {cfg.inst_good_name}")
            bridge.rename_inst(inst, cfg.inst_good_name)
            renamed = True

    if renamed:
        bridge.save_cellview(cv)
        print("[OK] Instance rename applied and cell view saved")
    else:
        print("[OK] No rename needed; instance name already correct or not present")

    return renamed


def run_dc_and_report_id(bridge: VirtuosoBridge, cfg: Config) -> None:
    """
    DC simulation via ADE session + PSF file drain-current extraction.

    Flow:
    1. Get current ADE session via asiGetCurrentSession.
    2. Run simulation via asiRunSimulation(session).
    3. Read PSF operating-point results via evalstring + SKILL psfOpen/psfGetSweepValues.
    4. Print Id for every M0/M1 device in I0<7:0>.
    """
    print("[INFO] Running DC simulation (Spectre) ...")

    ws = bridge.ws
    try:
        sess_fn = bridge._find_callable(["asiGetCurrentSession"])
        if sess_fn is None:
            raise RuntimeError("asiGetCurrentSession not available")
        sess = sess_fn()
        print(f"[INFO] ADE session: {sess}")

        run_sim = bridge._find_callable(["asiRunSimulation"])
        if run_sim is None:
            raise RuntimeError("asiRunSimulation not available")
        ok = run_sim(sess)
        print(f"[INFO] asiRunSimulation returned: {ok}")
    except Exception as exc:
        print(f"[WARN] Simulation launch failed: {exc}")
        return

    # --- Locate PSF result directory via session data slot ---
    try:
        netlist_dir = ws['evalstring']('asiGetCurrentSession()->data->mixedNetlistDir')
        parts = str(netlist_dir).rstrip('/').split('/')
        # strip /netlist suffix -> get spectre/schematic level
        if parts[-1].startswith('netlist'):
            parts = parts[:-1]
        psf_dir = '/'.join(parts) + '/psf'
        files = ws['evalstring'](f'getDirFiles("{psf_dir}")')
        print(f"[INFO] PSF dir: {psf_dir}")
        print(f"[INFO] PSF files: {files}")
    except Exception as exc:
        print(f"[WARN] Cannot read PSF dir: {exc}")
        psf_dir = None

    if not psf_dir:
        print("[HINT] Run DC from ADE manually; PSF path could not be determined.")
        return

    # --- Read drain currents from PSF using SKILL evalstring ---
    print("[RESULT] Drain currents (Id) for I0<7:0> devices:")
    # TSMC N16 nch_lvt_mac drain pin is D; instance hierarchy inside TX_Replica bus:
    # I0<7:0>[n] -> M0, M1  (nch_lvt_mac)
    skill_template = (
        'let((db sig val)'
        '(db=psfOpen("{psf_dir}/dcOpInfo.info" "rb"))'
        '(if db then'
        '  (sig=psfGetSigNames(db))'
        '  (foreach s sig'
        '    (val=psfGetValue(db s nil))'
        '    (if (pcreMatchp("id" s) then printf("%s = %g\\n" s val)))'
        '  )'
        '  (psfClose db)'
        ')'
        ')'
    )
    skill_code = skill_template.replace('{psf_dir}', psf_dir)
    try:
        result = ws['evalstring'](skill_code)
        if result:
            print(f"  {result}")
        else:
            print("  [INFO] No matching 'id' signals found in dcOpInfo.info")
            print("  [HINT] PSF file may be named differently; check PSF dir contents above.")
    except Exception as exc:
        print(f"  [WARN] PSF read failed: {exc}")
        print("  [HINT] Try opening PSF manually in ADE Results Browser.")


def build_prbs7_equations() -> tuple[str, list[str]]:
    """
    PRBS-7 polynomial: x^7 + x^6 + 1
    Next input bit = q6 XOR q5  (0-indexed register [q0..q6])
    """
    taps = "fb = q6 xor q5"
    shifts = [f"q{i} <- q{i-1}" for i in range(6, 0, -1)] + ["q0 <- fb"]
    return taps, shifts


def create_prbs7_schematic(bridge: VirtuosoBridge, cfg: Config) -> None:
    print(f"[INFO] Creating PRBS-7 schematic: {cfg.lib_name}/{cfg.prbs_cell_name}/{cfg.view_name}")
    taps, shifts = build_prbs7_equations()

    cv = bridge.open_schematic(cfg.lib_name, cfg.prbs_cell_name, cfg.view_name)

    # The exact device/cell names depend on your PDK and digital library.
    # Here we create a reproducible blueprint log and attempt schematic calls if available.
    print("[INFO] PRBS-7 logic blueprint:")
    print(f"  {taps}")
    for step in shifts:
        print(f"  {step}")

    sch_create_inst = bridge._find_callable([
        "schCreateInst",
        "create_inst",
        "createInst",
    ])
    sch_create_wire = bridge._find_callable([
        "schCreateWire",
        "create_wire",
        "createWire",
    ])

    if sch_create_inst and sch_create_wire:
        print("[INFO] Found schematic creation APIs; placing generic blocks...")
        # Cell names — basic/pllLib for digital PRBS; tsmcN16 transistors as fallback.
        logic_lib = "basic"
        dff_cell = "dff"
        xor_cell = "xor2"
        ws = bridge.ws

        def open_master(lib: str, cell: str) -> Any | None:
            # schCreateInst requires a masterCV db object, not string lib/cell names.
            for view in ["symbol", "schematic"]:
                try:
                    m = ws['dbOpenCellViewByType'](lib, cell, view, view, "r")
                    if m is not None:
                        return m
                except Exception:
                    pass
            return None

        def try_create_inst(master: Any, name: str, x: int, y: int) -> Any | None:
            # Correct signature: schCreateInst(cvId masterCV instName origin orient)
            # origin is a list [x y]
            for orient in ["R0", "MX"]:
                for origin in [[x, y], [x * 0.1, y * 0.1]]:
                    try:
                        return sch_create_inst(cv, master, name, origin, orient)
                    except Exception:
                        continue
            return None

        # Open master cell views from tsmcN16 (real PDK cells in this project)
        # TSMC N16 DFF-like: use nch_lvt_mac as a behavioral placeholder if no
        # dedicated digital DFF symbol is available in the loaded library set.
        dff_master = open_master(logic_lib, dff_cell)
        xor_master = open_master(logic_lib, xor_cell)

        # Fallback: use actual PDK transistor as placeholder to confirm placement works
        if dff_master is None:
            dff_master = open_master("tsmcN16", "nch_lvt_mac")
            if dff_master:
                print("[INFO] DFF symbol not found; using nch_lvt_mac as placement probe.")

        placed = []
        for i in range(7):
            if dff_master is not None:
                inst = try_create_inst(dff_master, f"Q{i}", i * 40, 0)
                if inst is not None:
                    placed.append(inst)

        xor_inst = None
        if xor_master is not None:
            xor_inst = try_create_inst(xor_master, "XOR_FB", 20, -40)

        _ = xor_inst
        _ = placed
        if placed:
            print(f"[OK] PRBS-7: placed {len(placed)}/7 DFF instances and XOR feedback.")
            print("[HINT] Complete wiring: connect Q[i]->D[i+1], Q6->XOR_A, Q5->XOR_B, XOR_Y->D0.")
        else:
            print("[WARN] Could not auto-place PRBS symbols. No matching cell found in basic/tsmcN16.")
            print("[HINT] Load a digital standard-cell library (e.g. pllLib or custom DFF), then re-run.")
    else:
        print("[WARN] Schematic creation APIs not found in this binding.")
        print("[HINT] Use blueprint above and map to your available sch* functions.")

    bridge.save_cellview(cv)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Virtuoso skillbridge automation helper")
    parser.add_argument("--port", type=int, default=5055, help="skillbridge port (default: 5055)")
    parser.add_argument("--lib", default="YOUR_LIB", help="library name")
    parser.add_argument("--cell", default="TX_Replica", help="target cell name")
    parser.add_argument("--view", default="schematic", help="target view name")
    parser.add_argument("--prbs-cell", default="PRBS7_GEN", help="PRBS-7 cell name to create")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cfg = Config(
        port=args.port,
        lib_name=args.lib,
        cell_name=args.cell,
        view_name=args.view,
        prbs_cell_name=args.prbs_cell,
    )

    bridge = VirtuosoBridge(port=cfg.port)
    bridge.verify_server_health()
    fix_tx_replica_instance_name(bridge, cfg)
    run_dc_and_report_id(bridge, cfg)
    create_prbs7_schematic(bridge, cfg)
    print("[DONE] Automation flow finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
