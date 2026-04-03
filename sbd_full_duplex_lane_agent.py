#!/usr/bin/env python3
from __future__ import annotations

import os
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
    lib_name: str = ""
    tb_cell: str = "tb_SBD_top"
    tx_replica_cell: str = "TX_Replica"
    tx_main_cell: str = "TX_Main"
    view_name: str = "schematic"

    s2p_path: str = "d:/ECE1392/Final_Proj/ece1392_SBD_channel.s2p"
    report_path: str = "d:/ECE1392/Final_Proj/sbd_lane_run_report.txt"

    r_var_name: str = "R_load_rep"
    swing_tol_v: float = 5e-3
    i_main_min_a: float = 1e-6
    max_iters: int = 20
    apply_legacy_array_name_fix: bool = False
    metric_retries: int = 8
    retry_delay_s: float = 0.6
    sim_wait_s: float = 1.0
    data_rate_bps: float = 112e9
    prbs_seed_a: int = 11
    prbs_seed_b: int = 23
    logic_high_v: float = 0.8
    logic_low_v: float = 0.0


class Bridge:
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
            return self.ws[name](*args)
        except (ConnectionResetError, ConnectionAbortedError, socket.error) as exc:
            raise RuntimeError(f"Connection dropped during {name}") from exc

    def eval(self, expr: str) -> Any:
        return self.call("evalstring", expr)


class SBDAgent:
    def __init__(self, bridge: Bridge, cfg: Config):
        self.b = bridge
        self.cfg = cfg
        self.lines: list[str] = []
        self.r_lo = 100.0
        self.r_hi = 50000.0
        self.r_cur = 15000.0

    def log(self, msg: str) -> None:
        print(msg)
        self.lines.append(msg)

    @staticmethod
    def parse_num(x: Any) -> float:
        if isinstance(x, (int, float)):
            return float(x)
        s = str(x).strip().replace("Ohm", "").replace("ohm", "")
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
        raise ValueError(f"Cannot parse numeric value from {x}")

    def get_metric(self, expr: str) -> float:
        last = None
        for _ in range(self.cfg.metric_retries):
            try:
                v = self.b.eval(expr)
                if v is not None:
                    return self.parse_num(v)
                last = v
            except Exception as exc:
                last = exc
            time.sleep(self.cfg.retry_delay_s)
        raise RuntimeError(f"Metric eval failed: {expr}; last={last}")

    def verify(self) -> None:
        version = self.b.call("getVersion")
        self.log(f"[OK] Virtuoso: {version}")

        s = self.b.call("asiGetCurrentSession")
        if not s:
            raise RuntimeError("No active ADE session")
        sname = self.b.eval('let((x) x=asiGetCurrentSession() if(x then x->name else "<nil>"))')
        self.log(f"[OK] ADE session: {sname}")

        # Prefer checking nport's actual bound dataFile property.
        try:
            data_file = self.b.eval(
                f'let((cv i v) '
                f'cv=dbOpenCellViewByType("{self.cfg.lib_name}" "{self.cfg.tb_cell}" '
                f'"{self.cfg.view_name}" "{self.cfg.view_name}" "r") '
                f'i=car(setof(x cv~>instances x~>name=="NPORT0")) '
                f'v=nil foreach(p i~>prop when(p~>name=="dataFile" v=p~>value)) v)'
            )
            if data_file:
                self.log(f"[OK] NPORT0 dataFile: {data_file}")
            else:
                self.log("[WARN] NPORT0 dataFile is empty")
        except Exception as exc:
            self.log(f"[WARN] Cannot read NPORT0 dataFile: {exc}")

        # Keep fallback local file check for convenience.
        if os.path.exists(self.cfg.s2p_path):
            self.log(f"[OK] Local S2P exists: {self.cfg.s2p_path}")
        else:
            self.log(f"[WARN] Local S2P missing: {self.cfg.s2p_path}")

    def _open_tb(self, mode: str = "a") -> Any:
        return self.b.call(
            "dbOpenCellViewByType",
            self.cfg.lib_name,
            self.cfg.tb_cell,
            self.cfg.view_name,
            self.cfg.view_name,
            mode,
        )

    def _find_inst(self, cv: Any, name: str) -> Any | None:
        for i in list(getattr(cv, "instances", []) or []):
            if getattr(i, "name", "") == name:
                return i
        return None

    def _find_or_make_net(self, cv: Any, name: str) -> Any:
        for n in list(getattr(cv, "nets", []) or []):
            if getattr(n, "name", "") == name:
                return n
        try:
            return self.b.call("dbCreateNet", cv, name)
        except Exception:
            return self.b.call("dbMakeNet", cv, name)

    def _connect_inst_pin(self, cv: Any, inst: Any, pin_name: str, net_name: str) -> None:
        net = self._find_or_make_net(cv, net_name)
        term = self.b.call("dbFindTermByName", inst.master, pin_name)
        # dbCreateInstTerm signature here is (net, inst, term)
        self.b.call("dbCreateInstTerm", net, inst, term)

    def phase_replace_prbs_sources_and_checkers(self) -> None:
        self.log("[INFO] Replacing ideal PRBS sources with ahdlLib rand_bit_stream and adding checkers")
        cv = self._open_tb("a")

        # Remove legacy ideal sources / old generated blocks.
        remove_names = ["V2", "V3", "PRBS_SRC_A", "PRBS_SRC_B", "BER_A", "BER_B"]
        for i in list(getattr(cv, "instances", []) or []):
            n = getattr(i, "name", "")
            if n in remove_names or n.startswith("TMP_") or n.startswith("PROBE_"):
                try:
                    self.b.call("dbDeleteObject", i)
                except Exception:
                    pass

        ui = 1.0 / self.cfg.data_rate_bps
        tperiod = f"{ui:.12g}"

        src_a = self.b.call(
            "dbCreateParamInstByMasterName",
            cv,
            "ahdlLib",
            "rand_bit_stream",
            "symbol",
            "PRBS_SRC_A",
            [20, 20],
            "R0",
            1,
            None,
        )
        src_b = self.b.call(
            "dbCreateParamInstByMasterName",
            cv,
            "ahdlLib",
            "rand_bit_stream",
            "symbol",
            "PRBS_SRC_B",
            [20, 0],
            "R0",
            1,
            None,
        )

        for inst, seed in ((src_a, self.cfg.prbs_seed_a), (src_b, self.cfg.prbs_seed_b)):
            self.b.call("dbReplaceProp", inst, "tperiod", "string", tperiod)
            self.b.call("dbReplaceProp", inst, "seed", "string", str(seed))
            self.b.call("dbReplaceProp", inst, "vlogic_high", "string", f"{self.cfg.logic_high_v}")
            self.b.call("dbReplaceProp", inst, "vlogic_low", "string", f"{self.cfg.logic_low_v}")
            self.b.call("dbReplaceProp", inst, "tdel", "string", "0")
            self.b.call("dbReplaceProp", inst, "trise", "string", "1p")
            self.b.call("dbReplaceProp", inst, "tfall", "string", "1p")

        self._connect_inst_pin(cv, src_a, "vout", "PRBS")
        # Use second seed as opposite transceiver stimulus at far-end channel node.
        self._connect_inst_pin(cv, src_b, "vout", "net3")

        ber_a = self.b.call(
            "dbCreateParamInstByMasterName",
            cv,
            "ahdlLib",
            "bit_error_rate",
            "symbol",
            "BER_A",
            [40, 20],
            "R0",
            1,
            None,
        )
        ber_b = self.b.call(
            "dbCreateParamInstByMasterName",
            cv,
            "ahdlLib",
            "bit_error_rate",
            "symbol",
            "BER_B",
            [40, 0],
            "R0",
            1,
            None,
        )

        tstart = f"{20.0 * ui:.12g}"
        for inst in (ber_a, ber_b):
            self.b.call("dbReplaceProp", inst, "tstart", "string", tstart)
            self.b.call("dbReplaceProp", inst, "tperiod", "string", tperiod)
            self.b.call("dbReplaceProp", inst, "vtrans", "string", f"{0.5 * self.cfg.logic_high_v}")

        # BER_A compares TX-A source vs channel far-end node.
        self._connect_inst_pin(cv, ber_a, "vin1", "PRBS")
        self._connect_inst_pin(cv, ber_a, "vin2", "net3")
        # BER_B compares opposite-end source (net3) vs local receive node.
        self._connect_inst_pin(cv, ber_b, "vin1", "net3")
        self._connect_inst_pin(cv, ber_b, "vin2", "net1")

        self.b.call("dbSave", cv)
        self.log(
            f"[OK] Inserted PRBS sources/checkers with seeds {self.cfg.prbs_seed_a}/{self.cfg.prbs_seed_b}"
        )

    def _replace_array_inst_with_lumped(self, cell_name: str, m_value: int) -> None:
        cv = self.b.call(
            "dbOpenCellViewByType",
            self.cfg.lib_name,
            cell_name,
            self.cfg.view_name,
            self.cfg.view_name,
            "a",
        )

        insts = list(getattr(cv, "instances", []) or [])
        target = None
        for i in insts:
            n = str(getattr(i, "name", ""))
            m = getattr(i, "master", None)
            if m is None:
                continue
            if m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell" and "<" in n:
                target = i
                break

        if target is None:
            self.log(f"[WARN] No arrayed tx_unit_cell found in {cell_name}; skip lumped rebuild")
            return

        # Preserve existing terminal-net connectivity by pin name.
        conn_map: dict[str, Any] = {}
        for it in list(getattr(target, "inst_terms", None) or []):
            tname = it.term.name
            conn_map[tname] = it.net

        master = target.master
        try:
            self.b.call("dbDeleteObject", target)
        except Exception:
            pass

        new_inst = self.b.call("dbCreateInst", cv, master, "I0", [0, 0], "R0", 1)

        for it in list(getattr(new_inst, "inst_terms", None) or []):
            net_obj = conn_map.get(it.term.name)
            if net_obj is not None:
                it.net = net_obj

        # Use multiplier instead of large explicit parallel arrays.
        self.b.call("dbReplaceProp", new_inst, "m", "string", str(m_value))
        self.b.call("dbSave", cv)
        self.log(f"[OK] Rebuilt {cell_name} as lumped I0 with m={m_value}")

    def phase_rebuild_lumped_tx(self) -> None:
        self.log("[INFO] Rebuilding TX main/replica to lumped single-instance style")
        try:
            self._replace_array_inst_with_lumped(self.cfg.tx_main_cell, 8)
        except Exception as exc:
            self.log(f"[WARN] TX_Main lumped rebuild failed: {exc}")
        try:
            self._replace_array_inst_with_lumped(self.cfg.tx_replica_cell, 1)
        except Exception as exc:
            self.log(f"[WARN] TX_Replica lumped rebuild failed: {exc}")

    def phase_tx_replica_check(self) -> None:
        if self.cfg.apply_legacy_array_name_fix:
            skill = (
                f'let((cv inst) '
                f'cv=dbOpenCellViewByType("{self.cfg.lib_name}" "{self.cfg.tx_replica_cell}" '
                f'"{self.cfg.view_name}" "{self.cfg.view_name}" "a") '
                f'inst=car(setof(i cv~>instances i~>name=="I0")) '
                f'if(inst then progn(inst~>name="I0<7:0>" dbSave(cv) t) else nil))'
            )
            try:
                changed = self.b.eval(skill)
                if changed:
                    self.log("[FIX] TX_Replica renamed I0 to I0<7:0>")
                else:
                    self.log("[OK] TX_Replica naming already correct")
            except Exception as exc:
                self.log(f"[WARN] TX_Replica rename check failed: {exc}")
        else:
            self.log("[OK] Legacy I0->I0<7:0> rename is disabled for lumped topology")

        try:
            cv = self.b.call(
                "dbOpenCellViewByType",
                self.cfg.lib_name,
                self.cfg.tb_cell,
                self.cfg.view_name,
                self.cfg.view_name,
                "r",
            )
            insts = list(getattr(cv, "instances", []) or [])
            self.log(f"[INFO] {self.cfg.tb_cell} instance count: {len(insts)}")
            for i in insts:
                m = getattr(i, "master", None)
                if m is not None:
                    self.log(f"  {i.name}: {m.lib_name}/{m.cell_name}/{m.view_name}")
        except Exception as exc:
            self.log(f"[WARN] Could not inspect {self.cfg.tb_cell}: {exc}")

    def phase_prbs_status(self) -> None:
        self.log("[INFO] PRBS source/checker status scan")
        try:
            cv = self.b.call(
                "dbOpenCellViewByType",
                self.cfg.lib_name,
                self.cfg.tb_cell,
                self.cfg.view_name,
                self.cfg.view_name,
                "r",
            )
            insts = list(getattr(cv, "instances", []) or [])
            names = []
            for i in insts:
                m = getattr(i, "master", None)
                if m is None:
                    continue
                names.append(f"{i.name}|{m.lib_name}|{m.cell_name}")

            has_prbs = any("rand_bit_stream" in x or "d_ff" in x for x in names)
            has_checker = any("bit_error_rate" in x or "checker" in x.lower() for x in names)

            if has_prbs:
                self.log("[OK] Found digital PRBS-related blocks in testbench")
            else:
                self.log("[WARN] No explicit PRBS digital blocks found in testbench")

            if has_checker:
                self.log("[OK] Found PRBS checker-like block")
            else:
                self.log("[WARN] PRBS checker block not detected by name scan")

        except Exception as exc:
            self.log(f"[WARN] PRBS scan failed: {exc}")

    def set_r_var(self, r_ohm: float) -> None:
        txt = f"{r_ohm:g}"
        self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "{self.cfg.r_var_name}" "{txt}")')

    def get_r_var(self) -> float:
        pairs = self.b.eval("asiGetDesignVarList(asiGetCurrentSession())")
        for p in pairs:
            if p and p[0] == self.cfg.r_var_name:
                return self.parse_num(p[1])
        raise RuntimeError(f"Design variable {self.cfg.r_var_name} not found")

    def run_sim(self) -> None:
        s = self.b.call("asiGetCurrentSession")
        self.b.call("asiRunSimulation", s)
        time.sleep(self.cfg.sim_wait_s)

    def phase_optimize(self) -> None:
        self.log("[INFO] Start autonomous optimization")
        self.r_cur = self.get_r_var()
        self.log(f"[INFO] Initial {self.cfg.r_var_name}={self.r_cur:.6g} ohm")

        for it in range(1, self.cfg.max_iters + 1):
            self.run_sim()

            i_main = self.get_metric('average(i("/V1/MINUS" ?result "tran"))')
            swing = self.get_metric('peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')
            self.log(
                f"[ITER {it}] I_main={i_main:.6e} A, V_swing_diff={swing:.6e} V, "
                f"{self.cfg.r_var_name}={self.r_cur:.6g}"
            )

            if abs(i_main) < self.cfg.i_main_min_a:
                raise RuntimeError("I_main in nA/uA range, replica bias disconnected")

            if abs(swing) <= self.cfg.swing_tol_v:
                self.log("[OK] Swing target reached")
                return

            if swing > self.cfg.swing_tol_v:
                self.r_hi = min(self.r_hi, self.r_cur)
                self.r_cur = 0.5 * (self.r_lo + self.r_cur)
            else:
                self.r_lo = max(self.r_lo, self.r_cur)
                self.r_cur = 0.5 * (self.r_cur + self.r_hi)

            self.r_cur = max(min(self.r_cur, 50000.0), 100.0)
            self.set_r_var(self.r_cur)
            self.log(f"[TUNE] Set {self.cfg.r_var_name} to {self.r_cur:.6g} ohm")

        raise RuntimeError("Max iterations reached without meeting swing target")

    def phase_eq_response(self) -> None:
        self.log("[INFO] Equalizer frequency-response probe")
        # Try to enable AC analysis in current session before querying.
        try:
            s = self.b.call("asiGetCurrentSession")
            ac = self.b.call("asiGetAnalysis", s, "ac")
            if ac is not None:
                try:
                    ac.enable = True
                    self.log("[INFO] AC analysis enabled for this run")
                except Exception:
                    pass
                self.run_sim()
        except Exception as exc:
            self.log(f"[WARN] Could not enable AC analysis automatically: {exc}")

        freqs = [1e9, 5e9, 10e9, 20e9, 28e9, 40e9, 56e9]
        for f in freqs:
            expr = (
                'value(db20(v("/net2" ?result "ac")/v("/net1" ?result "ac")) '
                f'{f})'
            )
            try:
                g = self.get_metric(expr)
                self.log(f"  AC gain @ {f:.3e} Hz: {g:.3f} dB")
            except Exception:
                self.log(f"  AC gain @ {f:.3e} Hz: N/A (configure ac analysis/results)")

    def phase_wave_eye_bathtub(self) -> None:
        self.log("[INFO] Full-duplex transient waveform and eye/bathtub probe")
        self.run_sim()
        try:
            pp_main = self.get_metric('peakToPeak(v("/net1" ?result "tran"))')
            pp_rep = self.get_metric('peakToPeak(v("/net2" ?result "tran"))')
            pp_res = self.get_metric('peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')
            self.log(f"  Vpp(net1)={pp_main:.6e} V")
            self.log(f"  Vpp(net2)={pp_rep:.6e} V")
            self.log(f"  Vpp(residual)={pp_res:.6e} V")
        except Exception as exc:
            self.log(f"[WARN] Transient waveform extraction failed: {exc}")

        # Best-effort eye plot command.
        try:
            self.b.eval(
                'let((w) w=v("/net1" ?result "tran")-v("/net2" ?result "tran") '
                'awvPlotWaveform(nil w))'
            )
            self.log("[OK] Residual waveform plotted in ViVA")
            try:
                has_eye = self.b.eval("boundp('awvCreateEyeDiagram)")
                if has_eye:
                    self.b.eval(
                        'let((w) w=v("/net1" ?result "tran")-v("/net2" ?result "tran") '
                        'awvCreateEyeDiagram(nil w))'
                    )
                    self.log("[OK] Eye diagram command issued in ViVA")
                else:
                    self.log("[INFO] awvCreateEyeDiagram not available; use ViVA Eye tool manually")
            except Exception:
                self.log("[INFO] Eye diagram auto-call unavailable; use ViVA Eye tool manually")
        except Exception as exc:
            self.log(f"[WARN] Eye diagram auto-plot failed: {exc}")

        self.log("[INFO] Bathtub plot: use ViVA eye tool or BER analyzer on residual waveform")

    def _time_span_from_wave(self, net_name: str) -> tuple[float, float]:
        xvec_expr = f'drGetWaveformXVec(v("/{net_name}" ?result "tran"))'
        n = int(self.get_metric(f"drVectorLength({xvec_expr})"))
        t0 = self.get_metric(f"drGetElem({xvec_expr} 0)")
        t1 = self.get_metric(f"drGetElem({xvec_expr} {max(n - 1, 0)})")
        return t0, t1

    def _estimate_ber(self, src_net: str, dst_net: str) -> tuple[int, int, float]:
        ui = 1.0 / self.cfg.data_rate_bps
        try:
            t0, t1 = self._time_span_from_wave(dst_net)
        except Exception:
            t0, t1 = 0.0, 0.0

        duration = max(t1 - t0, 0.0)
        start = t0 + 20.0 * ui
        if duration <= 0 or t1 <= start:
            return 0, 0, duration

        nbits = int((t1 - start) / ui)
        if nbits <= 0:
            return 0, 0, duration

        src_th = 0.5 * (
            self.get_metric(f'ymax(v("/{src_net}" ?result "tran"))')
            + self.get_metric(f'ymin(v("/{src_net}" ?result "tran"))')
        )
        dst_th = 0.5 * (
            self.get_metric(f'ymax(v("/{dst_net}" ?result "tran"))')
            + self.get_metric(f'ymin(v("/{dst_net}" ?result "tran"))')
        )

        errs = 0
        for k in range(nbits):
            t = start + (k + 0.5) * ui
            s = self.get_metric(f'value(v("/{src_net}" ?result "tran") {t:.12g})')
            d = self.get_metric(f'value(v("/{dst_net}" ?result "tran") {t:.12g})')
            sb = 1 if s > src_th else 0
            db = 1 if d > dst_th else 0
            if sb != db:
                errs += 1

        return errs, nbits, duration

    def phase_prbs_checker_report(self) -> None:
        self.log("[INFO] PRBS checker report (Python sampled BER estimate)")
        self.run_sim()
        ui = 1.0 / self.cfg.data_rate_bps
        self.log(f"  UI={ui:.6e} s @ {self.cfg.data_rate_bps:.3e} bps")

        try:
            e1, n1, dur1 = self._estimate_ber("PRBS", "net3")
            self.log(f"  TX-A->RX-B errors={e1} over {n1} bits, duration={dur1/ui:.2f} UI")
        except Exception as exc:
            self.log(f"  TX-A->RX-B BER estimate failed: {exc}")

        try:
            e2, n2, dur2 = self._estimate_ber("net3", "net1")
            self.log(f"  TX-B->RX-A errors={e2} over {n2} bits, duration={dur2/ui:.2f} UI")
        except Exception as exc:
            self.log(f"  TX-B->RX-A BER estimate failed on net3/net1: {exc}")
            try:
                e2b, n2b, dur2b = self._estimate_ber("PRBS", "net1")
                self.log(
                    f"  TX-B->RX-A fallback errors={e2b} over {n2b} bits, "
                    f"duration={dur2b/ui:.2f} UI"
                )
            except Exception as exc2:
                self.log(f"  TX-B->RX-A fallback BER estimate failed: {exc2}")

    def save_report(self) -> None:
        with open(self.cfg.report_path, "w", encoding="utf-8") as f:
            for ln in self.lines:
                f.write(ln + "\n")
        self.log(f"[OK] Saved run report: {self.cfg.report_path}")

    def run_all(self) -> None:
        self.verify()
        self.phase_rebuild_lumped_tx()
        self.phase_replace_prbs_sources_and_checkers()
        self.phase_tx_replica_check()
        self.phase_prbs_status()
        self.phase_optimize()
        self.phase_eq_response()
        self.phase_wave_eye_bathtub()
        self.phase_prbs_checker_report()
        self.save_report()


def main() -> int:
    print("SBD Full-Duplex Lane Agent")
    print("--------------------------")

    try:
        lib = input("Enter working Virtuoso library name: ").strip()
        if not lib:
            raise ValueError("Library name is required")

        cfg = Config(lib_name=lib)
        agent = SBDAgent(Bridge(cfg.port), cfg)
        agent.run_all()

        print("[DONE] SBD flow finished")
        return 0
    except KeyboardInterrupt:
        print("\n[STOP] Interrupted by user")
        return 130
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
