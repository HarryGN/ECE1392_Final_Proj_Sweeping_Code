#!/usr/bin/env python3
from __future__ import annotations

import math
import re
import socket
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable

try:
    from skillbridge import Workspace
except Exception as exc:
    raise SystemExit(
        "Failed to import skillbridge. Install with: pip install skillbridge\n"
        f"Import error: {exc}"
    )


@dataclass
class Config:
    port: int = 5055
    lib_name: str = "harry_guan_ece1392_2026"
    tx_replica_cell: str = "TX_Replica"
    tb_cell: str = "tb_SBD_top"
    view: str = "schematic"

    r_init_ohm: float = 450.0
    r_step_ohm: float = 10.0
    r_min_ohm: float = 100.0
    r_max_ohm: float = 2000.0

    swing_tol_v: float = 5e-3
    max_iters: int = 80
    sim_wait_s: float = 1.0

    # Current gate: replica should be around 1/8 main and in mA-ish range.
    i_rep_min_a: float = 1e-4
    i_rep_ratio_min: float = 0.08
    i_rep_ratio_max: float = 0.18


class Bridge:
    def __init__(self, port: int):
        self.ws = self._connect(port)

    @staticmethod
    def _connect(port: int) -> Any:
        constructors: list[Callable[[], Any]] = [
            lambda: Workspace.open(str(port), force_tcp=True),
            lambda: Workspace.open(port, force_tcp=True),
            lambda: Workspace.open(port),
            lambda: Workspace.open(str(port)),
            lambda: Workspace.open(),
        ]
        last_err: Exception | None = None
        for ctor in constructors:
            try:
                ws = ctor()
                print(f"[OK] Connected to localhost:{port}")
                return ws
            except Exception as exc:
                last_err = exc
        raise RuntimeError("Cannot connect to skillbridge") from last_err

    def call(self, fn: str, *args: Any) -> Any:
        try:
            return self.ws[fn](*args)
        except (ConnectionResetError, ConnectionAbortedError, socket.error) as exc:
            raise RuntimeError(f"Connection lost during {fn}") from exc

    def eval(self, expr: str) -> Any:
        return self.call("evalstring", expr)


class CriticalFixAgent:
    def __init__(self, b: Bridge, cfg: Config):
        self.b = b
        self.cfg = cfg

    @staticmethod
    def parse_num(v: Any) -> float:
        if isinstance(v, (int, float)):
            return float(v)
        s = str(v).strip().replace("Ohm", "").replace("ohm", "")
        units = {
            "f": 1e-15,
            "p": 1e-12,
            "n": 1e-9,
            "u": 1e-6,
            "m": 1e-3,
            "k": 1e3,
            "K": 1e3,
            "M": 1e6,
            "G": 1e9,
        }
        m = re.match(r"^([+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)([fpnumkKMG]?)$", s)
        if m:
            return float(m.group(1)) * units.get(m.group(2), 1.0)
        m2 = re.search(r"[+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?", s)
        if m2:
            return float(m2.group(0))
        raise ValueError(f"Cannot parse numeric value from {v}")

    def _get_metric(self, expr: str, retries: int = 8, delay: float = 0.5) -> float:
        last = None
        for _ in range(retries):
            try:
                val = self.b.eval(expr)
                if val is not None:
                    return self.parse_num(val)
                last = val
            except Exception as exc:
                last = exc
            time.sleep(delay)
        raise RuntimeError(f"Metric failed: {expr}; last={last}")

    def _open(self, cell: str, mode: str = "a") -> Any:
        return self.b.call("dbOpenCellViewByType", self.cfg.lib_name, cell, self.cfg.view, self.cfg.view, mode)

    def step1_fix_hierarchy(self) -> None:
        print("\n=== Step 1: Fix TX_Replica hierarchy root cause ===")
        cv = self._open(self.cfg.tx_replica_cell, "a")
        insts = list(getattr(cv, "instances", []) or [])

        target = None
        for i in insts:
            m = getattr(i, "master", None)
            if m is None:
                continue
            if m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell":
                target = i
                break

        if target is None:
            raise RuntimeError("No tx_unit_cell instance found in TX_Replica")

        old = target.name
        target.name = "I0<7:0>"
        # Force multiplier to 8 so replica is physically parallelized even if prior edits collapsed array semantics.
        self.b.call("dbReplaceProp", target, "m", "string", "8")
        self.b.call("dbSave", cv)
        print(f"[OK] TX_Replica instance renamed {old} -> I0<7:0> and m=8 applied")
        try:
            self.b.call("dbClose", cv)
        except Exception:
            pass

    def step2_reset_top_level(self) -> None:
        print("\n=== Step 2: Reset top-level resistor to 450 ohm ===")
        cv = self._open(self.cfg.tb_cell, "a")

        # Clean temporary probes from prior experiments.
        for i in list(getattr(cv, "instances", []) or []):
            n = str(getattr(i, "name", ""))
            if n.startswith("VSNS_") or n.startswith("TMP_") or n.startswith("PROBE_"):
                try:
                    self.b.call("dbDeleteObject", i)
                except Exception:
                    pass

        nets = {n.name: n for n in list(getattr(cv, "nets", []) or [])}
        for nn in ("VDD_MAIN", "VDD_REP", "gnd!"):
            if nn not in nets:
                nets[nn] = self.b.call("dbCreateNet", cv, nn)

        # Ensure TX main/replica each has a dedicated VDD net for independent current measurement.
        inst_i0 = None
        inst_i1 = None
        inst_v1 = None
        inst_vrep = None
        for i in list(getattr(cv, "instances", []) or []):
            if i.name == "I0":
                inst_i0 = i
            elif i.name == "I1":
                inst_i1 = i
            elif i.name == "V1":
                inst_v1 = i
            elif i.name == "VREP":
                inst_vrep = i

        if inst_i0 is None or inst_i1 is None or inst_v1 is None:
            raise RuntimeError("tb_SBD_top missing required instances I0/I1/V1")

        # Reconnect TX instances to split supplies.
        for it in list(getattr(inst_i0, "inst_terms", None) or []):
            if it.term.name == "VDD":
                it.net = nets["VDD_MAIN"]
        for it in list(getattr(inst_i1, "inst_terms", None) or []):
            if it.term.name == "VDD":
                it.net = nets["VDD_REP"]

        # V1 drives main supply net.
        for it in list(getattr(inst_v1, "inst_terms", None) or []):
            if it.term.name == "PLUS":
                it.net = nets["VDD_MAIN"]
            elif it.term.name == "MINUS":
                it.net = nets["gnd!"]

        # Create/refresh VREP to drive replica supply net.
        if inst_vrep is None:
            inst_vrep = self.b.call("dbCreateInst", cv, inst_v1.master, "VREP", [320, 40], "R0", 1)
        for it in list(getattr(inst_vrep, "inst_terms", None) or []):
            if it.term.name == "PLUS":
                it.net = nets["VDD_REP"]
            elif it.term.name == "MINUS":
                it.net = nets["gnd!"]

        # Mirror V1 DC value to VREP if available; fallback 0.8V.
        vdc_val = "0.8"
        for p in list(getattr(inst_v1, "prop", None) or []):
            if p.name == "dc":
                vdc_val = str(p.value)
                break
        self.b.call("dbReplaceProp", inst_vrep, "dc", "string", vdc_val)

        # Prefer design variable in ADE (used by your flow).
        try:
            self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "R_load_rep" "{self.cfg.r_init_ohm:g}")')
            print("[OK] Set ADE variable R_load_rep=450")
        except Exception as exc:
            print(f"[WARN] Could not set ADE var R_load_rep: {exc}")

        # Also force the local resistor instance property as fallback.
        insts = list(getattr(cv, "instances", []) or [])
        r0 = None
        for i in insts:
            if i.name == "R0" and i.master.lib_name == "analogLib" and i.master.cell_name == "res":
                r0 = i
                break

        if r0 is not None:
            self.b.call("dbReplaceProp", r0, "r", "string", f"{self.cfg.r_init_ohm:g}")
            print("[OK] Set tb_SBD_top/R0.r=450")
        else:
            print("[WARN] R0 resistor instance not found in tb_SBD_top")

        self.b.call("dbSave", cv)
        try:
            self.b.call("dbClose", cv)
        except Exception:
            pass

    def _simulate(self) -> None:
        s = self.b.call("asiGetCurrentSession")
        # Refresh netlist before run to avoid stale cache.
        try:
            self.b.call("asiNetlist", s)
        except Exception:
            pass
        self.b.call("asiRunSimulation", s)
        time.sleep(self.cfg.sim_wait_s)

    def _measure_currents_and_swings(self) -> tuple[float, float, float, float]:
        # Independent current probes: V1 for main, VREP for replica.
        i_main = self._get_metric('average(i("/V1/MINUS" ?result "tran"))')
        i_rep = self._get_metric('average(i("/VREP/MINUS" ?result "tran"))')

        vpp1 = self._get_metric('peakToPeak(v("/net1" ?result "tran"))')
        vpp2 = self._get_metric('peakToPeak(v("/net2" ?result "tran"))')
        return i_main, i_rep, vpp1, vpp2

    def _get_r_load(self) -> float:
        try:
            lst = self.b.eval('asiGetDesignVarList(asiGetCurrentSession())')
            for p in lst:
                if p and p[0] == 'R_load_rep':
                    return self.parse_num(p[1])
        except Exception:
            pass
        # fallback to 450
        return self.cfg.r_init_ohm

    def _set_r_load(self, value: float) -> None:
        v = max(min(value, self.cfg.r_max_ohm), self.cfg.r_min_ohm)
        self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "R_load_rep" "{v:g}")')

    def step3_true_optimization(self) -> None:
        print("\n=== Step 3: True optimization loop ===")
        r = self.cfg.r_init_ohm
        self._set_r_load(r)

        last_err = None
        step = self.cfg.r_step_ohm

        for it in range(1, self.cfg.max_iters + 1):
            self._simulate()
            i_main, i_rep, vpp1, vpp2 = self._measure_currents_and_swings()
            err = vpp1 - vpp2
            ratio = abs(i_rep) / max(abs(i_main), 1e-15)

            print(
                f"[ITER {it}] R={r:.3f} ohm | I_main={i_main:.6e} A | "
                f"I_rep={i_rep:.6e} A | ratio={ratio:.4f} | "
                f"Vpp1={vpp1:.6e} V | Vpp2={vpp2:.6e} V | Error={err:.6e} V"
            )

            # Mandatory guard: replica current must be in expected range.
            if abs(i_rep) < self.cfg.i_rep_min_a:
                raise RuntimeError(
                    f"FATAL: I_rep is too small ({i_rep:.3e} A). Replica path still broken."
                )
            if not (self.cfg.i_rep_ratio_min <= ratio <= self.cfg.i_rep_ratio_max):
                raise RuntimeError(
                    f"FATAL: I_rep/I_main ratio out of range ({ratio:.4f}). Expected ~1/8."
                )

            if abs(err) <= self.cfg.swing_tol_v:
                print("[SUCCESS] |Error| <= 5mV reached")
                return

            # Small-step adjustment only (no k-ohm jumps).
            if err > 0:
                # replica swing too small -> decrease R to increase current/swing
                r -= step
            else:
                r += step

            if last_err is not None and (err > 0) != (last_err > 0):
                step = max(5.0, step / 2.0)

            r = max(min(r, self.cfg.r_max_ohm), self.cfg.r_min_ohm)
            self._set_r_load(r)
            last_err = err

        raise RuntimeError("FATAL: max iterations reached without meeting swing tolerance")


def main() -> int:
    cfg = Config()
    try:
        b = Bridge(cfg.port)
        print("[OK] Version:", b.call("getVersion"))

        agent = CriticalFixAgent(b, cfg)
        agent.step1_fix_hierarchy()
        agent.step2_reset_top_level()
        agent.step3_true_optimization()
        print("[DONE] Critical update flow finished")
        return 0
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
