#!/usr/bin/env python3
from __future__ import annotations

import re
import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path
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
    tb_cell: str = "tb_SBD_top"
    view_name: str = "schematic"
    report_file: str = "d:/ECE1392/Final_Proj/sbd_lane_run_report.txt"

    r_start: float = 450.0
    r_min: float = 350.0
    r_max: float = 600.0
    step_start: float = 10.0
    step_min: float = 5.0
    max_iters: int = 100
    sim_wait_s: float = 1.0

    ratio_min: float = 7.6
    ratio_max: float = 8.4
    swing_tol_v: float = 5e-3
    slew_tol_s: float = 2e-12
    residual_tol_v: float = 10e-3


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
                return ctor()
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


class ResistorOnlyOptimizer:
    def __init__(self, bridge: Bridge, cfg: Config):
        self.b = bridge
        self.cfg = cfg

    @staticmethod
    def parse_num(value: Any) -> float:
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().replace("Ohm", "").replace("ohm", "")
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
        match = re.match(r"^([+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?)([fpnumkKMG]?)$", text)
        if match:
            return float(match.group(1)) * units.get(match.group(2), 1.0)
        fallback = re.search(r"[+-]?[0-9]*\.?[0-9]+(?:[eE][+-]?[0-9]+)?", text)
        if fallback:
            return float(fallback.group(0))
        raise ValueError(f"Cannot parse numeric value from {value}")

    def _open_tb(self) -> Any:
        return self.b.call(
            "dbOpenCellViewByType",
            self.cfg.lib_name,
            self.cfg.tb_cell,
            self.cfg.view_name,
            self.cfg.view_name,
            "a",
        )

    def find_resistor_instance(self, cv: Any) -> Any:
        preferred = None
        for inst in list(getattr(cv, "instances", []) or []):
            master = getattr(inst, "master", None)
            if master is None:
                continue
            if master.lib_name == "analogLib" and master.cell_name == "res":
                if inst.name == "R0":
                    return inst
                if preferred is None:
                    preferred = inst
        if preferred is None:
            raise RuntimeError("No analogLib/res instance found in tb_SBD_top")
        return preferred

    def set_resistance(self, resistor_inst: Any, value_ohm: float) -> None:
        clamped = max(self.cfg.r_min, min(self.cfg.r_max, value_ohm))
        self.b.call("dbReplaceProp", resistor_inst, "r", "string", f"{clamped:g}")

    def run_simulation(self) -> None:
        session = self.b.call("asiGetCurrentSession")
        try:
            self.b.call("asiNetlist", session)
        except Exception:
            pass
        self.b.call("asiRunSimulation", session)
        time.sleep(self.cfg.sim_wait_s)

    def get_metric(self, exprs: list[str], retries: int = 6, delay_s: float = 0.4) -> float:
        last: Any = None
        for expr in exprs:
            for _ in range(retries):
                try:
                    value = self.b.eval(expr)
                    if value is not None and str(value).strip().lower() not in {"nil", "none", ""}:
                        return self.parse_num(value)
                    last = value
                except Exception as exc:
                    last = exc
                time.sleep(delay_s)
        raise RuntimeError(f"Metric unavailable: {exprs}; last={last}")

    def measure(self) -> dict[str, float | bool]:
        i_main = self.get_metric([
            'average(i("/V1/PLUS" ?result "tran"))',
            'average(i("/V1/MINUS" ?result "tran"))',
        ])
        i_rep = self.get_metric([
            'average(i("/VREP/PLUS" ?result "tran"))',
            'average(i("/VREP/MINUS" ?result "tran"))',
        ])

        ratio = abs(i_main) / max(abs(i_rep), 1e-18)

        vpp_main = self.get_metric([
            'peakToPeak(v("/net1" ?result "tran"))',
        ])
        vpp_rep = self.get_metric([
            'peakToPeak(v("/net2" ?result "tran"))',
        ])
        swing_err = abs(vpp_main - vpp_rep)

        tr_main = self.get_metric([
            'riseTime(v("/net1" ?result "tran") 10 90)',
            'risetime(v("/net1" ?result "tran") 10 90)',
        ])
        tr_rep = self.get_metric([
            'riseTime(v("/net2" ?result "tran") 10 90)',
            'risetime(v("/net2" ?result "tran") 10 90)',
        ])
        slew_err = abs(tr_main - tr_rep)

        residual_pp = self.get_metric([
            'peakToPeak(v("/net1" "/net2" ?result "tran"))',
            'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))',
        ])

        ratio_ok = self.cfg.ratio_min < ratio < self.cfg.ratio_max
        swing_ok = swing_err < self.cfg.swing_tol_v
        slew_ok = slew_err < self.cfg.slew_tol_s
        residual_ok = residual_pp < self.cfg.residual_tol_v

        return {
            "i_main": i_main,
            "i_rep": i_rep,
            "ratio": ratio,
            "vpp_main": vpp_main,
            "vpp_rep": vpp_rep,
            "swing_err": swing_err,
            "tr_main": tr_main,
            "tr_rep": tr_rep,
            "slew_err": slew_err,
            "residual_pp": residual_pp,
            "ratio_ok": ratio_ok,
            "swing_ok": swing_ok,
            "slew_ok": slew_ok,
            "residual_ok": residual_ok,
        }

    def append_report(self, final_r: float, metrics: dict[str, float | bool]) -> None:
        report_path = Path(self.cfg.report_file)
        lines = [
            "",
            "[INFO] 2026-03-31 resistor-only optimization result",
            f"  Final R_load_rep = {final_r:.3f} ohm",
            f"  I_main = {metrics['i_main']:.6e} A",
            f"  I_rep = {metrics['i_rep']:.6e} A",
            f"  Ratio = {metrics['ratio']:.6f}",
            f"  Swing error = {metrics['swing_err']:.6e} V",
            f"  Slew error = {metrics['slew_err']:.6e} s",
            f"  Residual pp = {metrics['residual_pp']:.6e} V",
            f"  Ratio PASS = {metrics['ratio_ok']}",
            f"  Swing PASS = {metrics['swing_ok']}",
            f"  Slew PASS = {metrics['slew_ok']}",
            f"  Residual PASS = {metrics['residual_ok']}",
        ]
        report_path.write_text(report_path.read_text(encoding="utf-8") + "\n".join(lines) + "\n", encoding="utf-8")

    def optimize(self) -> tuple[float, dict[str, float | bool]]:
        cv = self._open_tb()
        resistor = self.find_resistor_instance(cv)
        print(f"[INFO] Using resistor instance: {resistor.name}")

        current_r = self.cfg.r_start
        step = self.cfg.step_start
        last_signed_err: float | None = None
        best: tuple[float, float, dict[str, float | bool]] | None = None
        iteration = 0

        while True:
            iteration += 1
            if iteration > self.cfg.max_iters:
                raise RuntimeError("Max iterations reached without satisfying all 4 metrics")

            current_r = max(self.cfg.r_min, min(self.cfg.r_max, current_r))
            self.set_resistance(resistor, current_r)
            self.run_simulation()
            metrics = self.measure()

            score = sum(
                int(bool(metrics[key]))
                for key in ("ratio_ok", "swing_ok", "slew_ok", "residual_ok")
            )
            if best is None or score > best[0]:
                best = (score, current_r, metrics)

            print(
                f"[ITER {iteration}] R={current_r:.1f} ohm | "
                f"I_main={metrics['i_main']:.6e} A | "
                f"I_rep={metrics['i_rep']:.6e} A | "
                f"ratio={metrics['ratio']:.4f} ({'PASS' if metrics['ratio_ok'] else 'FAIL'}) | "
                f"dVpp={metrics['swing_err']:.6e} V ({'PASS' if metrics['swing_ok'] else 'FAIL'}) | "
                f"dTr={metrics['slew_err']:.6e} s ({'PASS' if metrics['slew_ok'] else 'FAIL'}) | "
                f"Residual={metrics['residual_pp']:.6e} V ({'PASS' if metrics['residual_ok'] else 'FAIL'})"
            )

            if metrics["ratio_ok"] and metrics["swing_ok"] and metrics["slew_ok"] and metrics["residual_ok"]:
                self.append_report(current_r, metrics)
                return current_r, metrics

            signed_err = float(metrics["vpp_main"]) - float(metrics["vpp_rep"])
            if metrics["ratio_ok"]:
                current_r = current_r - step if signed_err > 0 else current_r + step
            else:
                current_r = current_r - step if float(metrics["ratio"]) > self.cfg.ratio_max else current_r + step

            if last_signed_err is not None and (signed_err > 0) != (last_signed_err > 0):
                step = max(self.cfg.step_min, step / 2.0)
            last_signed_err = signed_err

            if current_r <= self.cfg.r_min and signed_err > 0:
                raise RuntimeError("Hit lower resistance bound before convergence")
            if current_r >= self.cfg.r_max and signed_err <= 0:
                raise RuntimeError("Hit upper resistance bound before convergence")


def main() -> int:
    cfg = Config()
    try:
        bridge = Bridge(cfg.port)
        print("[OK] Virtuoso:", bridge.call("getVersion"))
        optimizer = ResistorOnlyOptimizer(bridge, cfg)
        final_r, metrics = optimizer.optimize()
        print(f"[SUCCESS] Final resistance = {final_r:.3f} ohm")
        print(
            f"[SUCCESS] ratio={metrics['ratio']:.6f}, "
            f"dVpp={metrics['swing_err']:.6e} V, "
            f"dTr={metrics['slew_err']:.6e} s, "
            f"residual={metrics['residual_pp']:.6e} V"
        )
        return 0
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
