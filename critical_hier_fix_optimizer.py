#!/usr/bin/env python3
from __future__ import annotations

import re
import socket
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable

from skillbridge import Workspace


@dataclass
class Config:
    port: int = 5055
    lib_name: str = "harry_guan_ece1392_2026"
    tx_replica_cell: str = "TX_Replica"
    tb_cell: str = "tb_SBD_top"
    view_name: str = "schematic"

    r_var_name: str = "R_load_rep"
    r_inst_name: str = "R0"
    r_init_ohm: float = 450.0
    r_step_ohm: float = 10.0
    r_min_ohm: float = 100.0
    r_max_ohm: float = 2000.0

    swing_tol_v: float = 5e-3
    i_main_min_a: float = 1e-6
    i_rep_min_a: float = 1e-4

    settle_s: float = 1.0
    metric_retries: int = 8
    metric_retry_s: float = 0.6
    max_iters: int = 120


class Bridge:
    def __init__(self, port: int):
        self.port = port
        self.ws = self._connect(port)

    @staticmethod
    def _connect(port: int):
        constructors: list[Callable[[], Any]] = [
            lambda: Workspace.open(str(port), force_tcp=True),
            lambda: Workspace.open(port, force_tcp=True),
            lambda: Workspace.open(str(port)),
            lambda: Workspace.open(port),
            lambda: Workspace.open(port=port),
            lambda: Workspace(port=port),
            lambda: Workspace.open(),
        ]
        last = None
        for ctor in constructors:
            try:
                ws = ctor()
                print(f"[OK] Connected to skillbridge on localhost:{port}")
                return ws
            except Exception as exc:
                last = exc
        raise RuntimeError("Cannot connect to skillbridge") from last

    def reconnect(self):
        self.ws = self._connect(self.port)

    def call(self, fn: str, *args: Any):
        for attempt in range(2):
            try:
                return self.ws[fn](*args)
            except (ConnectionResetError, ConnectionAbortedError, socket.error, OSError):
                if attempt == 0:
                    print(f"[WARN] Connection dropped in {fn}; reconnecting...")
                    self.reconnect()
                    continue
                raise

    def eval(self, expr: str):
        return self.call("evalstring", expr)


def parse_num(v: Any) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("Ohm", "").replace("ohm", "")
    m = re.match(r"^([+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)([fpnumkKMG]?)$", s)
    if m:
        base = float(m.group(1))
        scale = {
            "f": 1e-15,
            "p": 1e-12,
            "n": 1e-9,
            "u": 1e-6,
            "m": 1e-3,
            "k": 1e3,
            "K": 1e3,
            "M": 1e6,
            "G": 1e9,
            "": 1.0,
        }[m.group(2)]
        return base * scale
    m2 = re.search(r"[+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?", s)
    if m2:
        return float(m2.group(0))
    raise ValueError(f"Cannot parse numeric value from {v}")


class CriticalFixOptimizer:
    def __init__(self, b: Bridge, cfg: Config):
        self.b = b
        self.cfg = cfg
        self.r_curr = cfg.r_init_ohm

    def _open_cv(self, cell: str, mode: str = "a"):
        return self.b.call(
            "dbOpenCellViewByType",
            self.cfg.lib_name,
            cell,
            self.cfg.view_name,
            self.cfg.view_name,
            mode,
        )

    def _metric(self, expr: str) -> float:
        last = None
        for _ in range(self.cfg.metric_retries):
            try:
                raw = self.b.eval(expr)
                if raw is not None:
                    return parse_num(raw)
                last = raw
            except Exception as exc:
                last = exc
            time.sleep(self.cfg.metric_retry_s)
        raise RuntimeError(f"Metric failed: {expr}; last={last}")

    def _set_design_var(self, name: str, value: float):
        self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value:g}")')

    def _set_res_inst_prop(self, cv: Any, inst_name: str, value: float):
        inst = None
        for i in list(getattr(cv, "instances", []) or []):
            if getattr(i, "name", "") == inst_name:
                inst = i
                break
        if inst is None:
            return False
        self.b.call("dbReplaceProp", inst, "r", "string", f"{value:g}")
        self.b.call("dbReplaceProp", inst, "res", "string", f"{value:g}")
        self.b.call("dbReplaceProp", inst, "resistance", "string", f"{value:g}")
        return True

    def _find_inst(self, cv: Any, name: str):
        for i in list(getattr(cv, "instances", []) or []):
            if getattr(i, "name", "") == name:
                return i
        return None

    def _find_or_make_net(self, cv: Any, name: str):
        for n in list(getattr(cv, "nets", []) or []):
            if getattr(n, "name", "") == name:
                return n
        try:
            return self.b.call("dbCreateNet", cv, name)
        except Exception:
            return self.b.call("dbMakeNet", cv, name)

    def _connect_inst_pin(self, cv: Any, inst: Any, pin_name: str, net_name: str):
        net = self._find_or_make_net(cv, net_name)
        for it in list(getattr(inst, "inst_terms", []) or []):
            if it.term.name == pin_name:
                it.net = net
                return
        # If no instTerm yet, create one.
        term = self.b.call("dbFindTermByName", inst.master, pin_name)
        self.b.call("dbCreateInstTerm", net, inst, term)

    def _ensure_branch_sense(self, cv: Any, tx_inst_name: str, sense_name: str, branch_net: str):
        tx = self._find_inst(cv, tx_inst_name)
        if tx is None:
            raise RuntimeError(f"Cannot find {tx_inst_name} in {self.cfg.tb_cell}")

        # Move branch VDD pin to dedicated branch net.
        self._connect_inst_pin(cv, tx, "VDD", branch_net)

        # Recreate sense source each run for deterministic connectivity.
        old = self._find_inst(cv, sense_name)
        if old is not None:
            try:
                self.b.call("dbDeleteObject", old)
            except Exception:
                pass

        sense = self.b.call(
            "dbCreateParamInstByMasterName",
            cv,
            "analogLib",
            "vdc",
            "symbol",
            sense_name,
            [0, 0],
            "R0",
            1,
            None,
        )
        self.b.call("dbReplaceProp", sense, "dc", "string", "0")
        # PLUS on global VDD, MINUS on branch net.
        self._connect_inst_pin(cv, sense, "PLUS", "VDD")
        self._connect_inst_pin(cv, sense, "MINUS", branch_net)

    def step1_fix_hierarchy(self):
        print("\n[STEP 1] Descend into TX_Replica and force bus instance naming")
        cv = self._open_cv(self.cfg.tx_replica_cell, "a")
        target = None
        for i in list(getattr(cv, "instances", []) or []):
            m = getattr(i, "master", None)
            if m is None:
                continue
            if m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell":
                target = i
                break
        if target is None:
            raise RuntimeError("No tx_unit_cell instance found inside TX_Replica")

        old_name = str(getattr(target, "name", ""))
        if old_name != "I0<7:0>":
            target.name = "I0<7:0>"
            print(f"[FIX] Renamed TX_Replica internal driver {old_name} -> I0<7:0>")
        else:
            print("[OK] TX_Replica internal driver already I0<7:0>")

        # Enforce effective 8x strength even if previous topology rewrites changed array semantics.
        self.b.call("dbReplaceProp", target, "m", "string", "8")
        print("[FIX] Enforced TX_Replica internal driver multiplier m=8")

        self.b.call("dbSave", cv)
        print("[OK] Saved TX_Replica schematic")

    def step2_reset_top(self):
        print("\n[STEP 2] Reset top-level resistor starting point to 450 ohm")
        cv = self._open_cv(self.cfg.tb_cell, "a")

        var_set_ok = False
        try:
            self._set_design_var(self.cfg.r_var_name, self.cfg.r_init_ohm)
            var_set_ok = True
            print(f"[OK] Set ADE design var {self.cfg.r_var_name} = {self.cfg.r_init_ohm:g}")
        except Exception as exc:
            print(f"[WARN] Could not set design var {self.cfg.r_var_name}: {exc}")

        inst_set_ok = self._set_res_inst_prop(cv, self.cfg.r_inst_name, self.cfg.r_init_ohm)
        if inst_set_ok:
            print(f"[OK] Set tb resistor {self.cfg.r_inst_name} properties to {self.cfg.r_init_ohm:g}")
        else:
            print(f"[WARN] Could not find resistor instance {self.cfg.r_inst_name} in {self.cfg.tb_cell}")

        if not var_set_ok and not inst_set_ok:
            raise RuntimeError("Failed to set both design var and instance resistor property")

        # Insert explicit branch current probes so I_main and I_rep are measurable independently.
        self._ensure_branch_sense(cv, "I0", "VMAIN_SENSE", "VDD_MAIN")
        self._ensure_branch_sense(cv, "I1", "VREP_SENSE", "VDD_REP")
        print("[OK] Inserted independent branch current sense sources VMAIN_SENSE/VREP_SENSE")

        self.b.call("dbSave", cv)
        self.r_curr = self.cfg.r_init_ohm
        print("[OK] Saved top-level testbench")

    def _run_sim(self):
        s = self.b.call("asiGetCurrentSession")
        if not s:
            raise RuntimeError("No active ADE session")
        try:
            self.b.call("asiNetlist", s)
        except Exception:
            pass
        self.b.call("asiRunSimulation", s)
        time.sleep(self.cfg.settle_s)

    def _extract_metrics(self):
        i_main = self._metric('average(i("/VMAIN_SENSE/MINUS" ?result "tran"))')
        i_rep = self._metric('average(i("/VREP_SENSE/MINUS" ?result "tran"))')
        vpp_main = self._metric('peakToPeak(v("/net1" ?result "tran"))')
        vpp_rep = self._metric('peakToPeak(v("/net2" ?result "tran"))')
        return i_main, i_rep, vpp_main, vpp_rep

    def _apply_r(self, value: float):
        value = max(min(value, self.cfg.r_max_ohm), self.cfg.r_min_ohm)
        self.r_curr = value
        try:
            self._set_design_var(self.cfg.r_var_name, value)
        except Exception:
            pass
        cv = self._open_cv(self.cfg.tb_cell, "a")
        self._set_res_inst_prop(cv, self.cfg.r_inst_name, value)
        self.b.call("dbSave", cv)

    def step3_true_loop(self):
        print("\n[STEP 3] True optimization loop (small-step resistor tuning)")
        for it in range(1, self.cfg.max_iters + 1):
            self._run_sim()
            i_main, i_rep, vpp_main, vpp_rep = self._extract_metrics()
            err = vpp_main - vpp_rep
            ratio = (i_rep / i_main) if i_main != 0 else 0.0

            print(
                f"[ITER {it}] I_main={i_main:.6e} A, I_rep={i_rep:.6e} A, "
                f"I_rep/I_main={ratio:.4f}, Vpp1={vpp_main:.6e} V, "
                f"Vpp2={vpp_rep:.6e} V, Error={err:.6e} V, R={self.r_curr:.1f}"
            )

            if abs(i_main) < self.cfg.i_main_min_a:
                raise RuntimeError("FATAL: I_main is in nA/uA range")
            if abs(i_rep) < self.cfg.i_rep_min_a:
                raise RuntimeError(
                    "FATAL: I_rep still in uA/nA range; TX_Replica parallelization not effective"
                )

            if abs(err) <= self.cfg.swing_tol_v:
                print("[SUCCESS] |Vpp(net1)-Vpp(net2)| <= 5mV")
                return

            # small-step tuning only
            if err > 0:
                new_r = self.r_curr + self.cfg.r_step_ohm
            else:
                new_r = self.r_curr - self.cfg.r_step_ohm
            self._apply_r(new_r)
            print(f"[TUNE] Set resistor toward {self.r_curr:.1f} ohm")

        raise RuntimeError("Reached max iterations without meeting 5mV target")

    def run(self):
        self.step1_fix_hierarchy()
        self.step2_reset_top()
        self.step3_true_loop()


def main() -> int:
    cfg = Config()
    try:
        b = Bridge(cfg.port)
        # Keep default library per user's hard requirement.
        print(f"[INFO] Working lib: {cfg.lib_name}")
        opt = CriticalFixOptimizer(b, cfg)
        opt.run()
        print("[DONE] Critical hierarchical fix and optimization complete")
        return 0
    except KeyboardInterrupt:
        print("\n[STOP] Interrupted")
        return 130
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
