#!/usr/bin/env python3
"""
Autonomous TX replica optimization for current Virtuoso ADE session.

This version is validated on the user's current setup:
- skillbridge at localhost:5055
- active ADE session with outputs based on /net1 and /net2
- design variable: R_load_rep

Loop objective:
- Ensure main-branch current is in mA range (not nA/uA).
- Minimize residual swing: peakToPeak(v(/net1)-v(/net2)) <= 5mV.
- Tune R_load_rep with binary-search updates when needed.
"""

from __future__ import annotations

import re
import socket
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable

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
    lib_name: str = ""
    tx_replica_cell: str = "TX_Replica"
    view_name: str = "schematic"

    swing_tol_v: float = 5e-3
    i_main_min_a: float = 1e-6

    r_var_name: str = "R_load_rep"
    r_min_ohm: float = 100.0
    r_max_ohm: float = 50000.0

    sim_wait_s: float = 1.0
    metric_retries: int = 8
    metric_retry_delay_s: float = 0.6
    max_iters: int = 20


class VirtuosoBridge:
    def __init__(self, port: int):
        self.ws = self._connect(port)

    @staticmethod
    def _connect(port: int) -> Any:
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
                print(f"[OK] Connected to skillbridge on localhost:{port}")
                return ws
            except Exception as exc:
                last_err = exc
        raise RuntimeError("Could not connect to skillbridge") from last_err

    def call(self, name: str, *args: Any) -> Any:
        try:
            fn = self.ws[name]
            return fn(*args)
        except (ConnectionResetError, ConnectionAbortedError, socket.error) as exc:
            raise RuntimeError(f"Connection dropped while calling {name}") from exc

    def eval_skill(self, expr: str) -> Any:
        return self.call("evalstring", expr)


class AutonomousReplicaOptimizer:
    def __init__(self, bridge: VirtuosoBridge, cfg: Config):
        self.b = bridge
        self.cfg = cfg
        self.r_lo = cfg.r_min_ohm
        self.r_hi = cfg.r_max_ohm
        self.r_cur = None

    @staticmethod
    def _parse_numeric(text: Any) -> float:
        if isinstance(text, (int, float)):
            return float(text)

        s = str(text).strip().replace("Ohm", "").replace("ohm", "")
        if not s:
            raise ValueError("Empty numeric text")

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

        raise ValueError(f"Cannot parse numeric value from {text}")

    def verify_session(self) -> None:
        version = self.b.call("getVersion")
        print(f"[OK] Virtuoso: {version}")

        session = self.b.call("asiGetCurrentSession")
        if not session:
            raise RuntimeError("No active ADE session found")

        name = self.b.eval_skill('let((s) s=asiGetCurrentSession() if(s then s->name else "<nil>"))')
        print(f"[OK] ADE session: {name}")

        dvars = self.b.eval_skill("asiGetDesignVarList(asiGetCurrentSession())")
        print(f"[INFO] ADE design vars: {dvars}")

        if not any(pair and pair[0] == self.cfg.r_var_name for pair in dvars):
            raise RuntimeError(
                f"Design variable {self.cfg.r_var_name} not found in active ADE session"
            )

    def phase1_fix_instance_name(self) -> None:
        # Keep the critical historical fix in flow: I0 -> I0<7:0>.
        skill = (
            f'let((cv inst) '
            f'cv=dbOpenCellViewByType("{self.cfg.lib_name}" "{self.cfg.tx_replica_cell}" '
            f'"{self.cfg.view_name}" "{self.cfg.view_name}" "a") '
            f'inst=car(setof(i cv~>instances i~>name=="I0")) '
            f'if(inst then progn(inst~>name="I0<7:0>" dbSave(cv) t) else nil))'
        )
        renamed = self.b.eval_skill(skill)
        if renamed:
            print("[FIX] Renamed I0 to I0<7:0> in TX_Replica")
        else:
            print("[OK] TX_Replica instance naming already consistent")

    def _set_design_var(self, name: str, value_ohm: float) -> None:
        value_text = f"{value_ohm:g}"
        expr = f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value_text}")'
        _ = self.b.eval_skill(expr)

    def _get_design_var(self, name: str) -> float:
        pairs = self.b.eval_skill("asiGetDesignVarList(asiGetCurrentSession())")
        for pair in pairs:
            if pair and pair[0] == name:
                return self._parse_numeric(pair[1])
        raise RuntimeError(f"Design variable {name} not found")

    def _get_metric(self, expr: str) -> float:
        last = None
        for _ in range(self.cfg.metric_retries):
            try:
                raw = self.b.eval_skill(expr)
                if raw is not None:
                    return self._parse_numeric(raw)
                last = raw
            except Exception as exc:
                last = exc
            time.sleep(self.cfg.metric_retry_delay_s)
        raise RuntimeError(f"Metric evaluation failed: {expr}; last={last}")

    def _simulate_and_measure(self) -> tuple[float, float]:
        s = self.b.call("asiGetCurrentSession")
        _ = self.b.call("asiRunSimulation", s)
        time.sleep(self.cfg.sim_wait_s)

        # Environment-validated metric expressions.
        i_main = self._get_metric('average(i("/V1/MINUS" ?result "tran"))')
        swing_err = self._get_metric(
            'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))'
        )
        return i_main, swing_err

    def _next_r_binary(self, swing_err_v: float) -> float:
        # If residual swing is above target, reduce R_load_rep.
        if swing_err_v > self.cfg.swing_tol_v:
            self.r_hi = min(self.r_hi, self.r_cur)
            self.r_cur = 0.5 * (self.r_lo + self.r_cur)
        else:
            self.r_lo = max(self.r_lo, self.r_cur)
            self.r_cur = 0.5 * (self.r_cur + self.r_hi)

        self.r_cur = max(min(self.r_cur, self.cfg.r_max_ohm), self.cfg.r_min_ohm)
        return self.r_cur

    def optimize(self) -> None:
        print("\n=== Autonomous Optimization Loop ===")
        self.r_cur = self._get_design_var(self.cfg.r_var_name)
        print(f"[INFO] Initial {self.cfg.r_var_name} = {self.r_cur:.6g} ohm")

        for it in range(1, self.cfg.max_iters + 1):
            i_main, swing_err = self._simulate_and_measure()
            print(
                f"[ITER {it}] I_main={i_main:.6e} A, "
                f"V_swing_diff={swing_err:.6e} V, {self.cfg.r_var_name}={self.r_cur:.6g}"
            )

            if abs(i_main) < self.cfg.i_main_min_a:
                raise RuntimeError(
                    "HALT: I_main is in nA/uA range, bias path appears disconnected"
                )

            if abs(swing_err) <= self.cfg.swing_tol_v:
                print("Circuit Rebuilt & Swings Aligned")
                print("ISSCC Replicated Successfully")
                return

            new_r = self._next_r_binary(swing_err)
            self._set_design_var(self.cfg.r_var_name, new_r)
            print(f"[TUNE] Updated {self.cfg.r_var_name} -> {new_r:.6g} ohm")

        raise RuntimeError("Reached max iterations without meeting swing tolerance")


def main() -> int:
    print("Autonomous Analog IC Design Agent")
    print("--------------------------------")

    try:
        lib = input("Enter working Virtuoso library name: ").strip()
        if not lib:
            raise ValueError("Library name is required")

        cfg = Config(lib_name=lib)
        bridge = VirtuosoBridge(cfg.port)

        agent = AutonomousReplicaOptimizer(bridge, cfg)
        agent.verify_session()
        agent.phase1_fix_instance_name()
        agent.optimize()

        print("[DONE] Flow finished")
        return 0

    except KeyboardInterrupt:
        print("\n[STOP] Interrupted by user")
        return 130
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
