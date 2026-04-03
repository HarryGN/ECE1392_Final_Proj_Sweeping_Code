#!/usr/bin/env python3
from __future__ import annotations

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

    # Optimization bounds (user request)
    r_init_ohm: float = 450.0
    r_step_ohm: float = 10.0
    r_min_ohm: float = 350.0
    r_max_ohm: float = 600.0
    max_iters: int = 100
    sim_wait_s: float = 1.0

    # Fitness targets (user request)
    ratio_min: float = 7.6
    ratio_max: float = 8.4
    swing_tol_v: float = 5e-3
    trise_tol_s: float = 2e-12
    residual_tol_vpp: float = 10e-3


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


def build_replica_schematic(
    ws: Any,
    size: int,
    lib_name: str = "harry_guan_ece1392_2026",
    tx_replica_cell: str = "TX_Replica",
) -> None:
    if size <= 0:
        raise ValueError("size must be > 0")

    cv_rep = ws["dbOpenCellViewByType"](lib_name, tx_replica_cell, "schematic", "schematic", "a")

    # Reuse the exact tx_unit_cell master object already proven valid in TX_Main.
    cv_main = ws["dbOpenCellViewByType"](lib_name, "TX_Main", "schematic", "schematic", "r")
    tx_master = None
    for ii in list(getattr(cv_main, "instances", []) or []):
        m = getattr(ii, "master", None)
        if m is not None and m.lib_name == lib_name and m.cell_name == "tx_unit_cell":
            tx_master = m
            break
    if tx_master is None:
        raise RuntimeError("Cannot find tx_unit_cell master from TX_Main")

    # Ensure scalar nets and top-level schematic terminals exist.
    nets = {n.name: n for n in list(getattr(cv_rep, "nets", []) or [])}
    for nn in ["VDD", "VSS", "OUT_REP", "VBIAS", "IN_P"]:
        if nn not in nets:
            nets[nn] = ws["dbCreateNet"](cv_rep, nn)

    terms = {t.name: t for t in list(getattr(cv_rep, "terminals", []) or [])}
    dir_map = {
        "VDD": "input",
        "VSS": "input",
        "OUT_REP": "output",
        "VBIAS": "input",
        "IN_P": "input",
    }
    for nn in ["VDD", "VSS", "OUT_REP", "VBIAS", "IN_P"]:
        if nn not in terms:
            ws["dbCreateTerm"](nets[nn], nn, dir_map[nn])

    # Delete all existing tx_unit_cell instances first.
    for ii in list(getattr(cv_rep, "instances", []) or []):
        m = getattr(ii, "master", None)
        if m is not None and m.lib_name == lib_name and m.cell_name == "tx_unit_cell":
            ws["dbDeleteObject"](ii)

    term_to_net = {
        "VDD": "VDD",
        "VSS": "VSS",
        "TX_OUT": "OUT_REP",
        "BIAS_N": "VBIAS",
        "DATA_P": "IN_P",
    }

    # Programmatic sizing: instantiate N scalar slices with valid instTerms.
    for k in range(size):
        x = float(k * 20)
        y = 0.0
        inst = ws["schCreateInst"](cv_rep, tx_master, f"I0_{k}", [x, y], "R0")

        inst_terms = list(getattr(inst, "inst_terms", None) or [])
        if not inst_terms:
            raise RuntimeError(f"I0_{k} has empty inst_terms after schCreateInst")

        for it in inst_terms:
            tn = str(it.term.name)
            if tn in term_to_net:
                it.net = nets[term_to_net[tn]]

        # Optional visual labels (safe best-effort, netlist correctness does not depend on them).
        for label in ["VDD", "VSS", "OUT_REP", "VBIAS", "IN_P"]:
            try:
                ws["schCreateWireLabel"](
                    cv_rep,
                    [x, y],
                    label,
                    "drawing",
                    "R0",
                    "fixed",
                    0.0625,
                    False,
                    "centerCenter",
                )
            except Exception:
                pass

    ws["schCheck"](cv_rep)
    ws["dbSave"](cv_rep)

    # Keep symbol interface consistent so top-level I1 can be instantiated/reconnected.
    cv_sym = ws["dbOpenCellViewByType"](lib_name, tx_replica_cell, "symbol", "schematicSymbol", "a")
    sym_nets = {n.name: n for n in list(getattr(cv_sym, "nets", []) or [])}
    for nn in ["VDD", "VSS", "OUT_REP", "VBIAS", "IN_P"]:
        if nn not in sym_nets:
            sym_nets[nn] = ws["dbCreateNet"](cv_sym, nn)
    sym_terms = {t.name: t for t in list(getattr(cv_sym, "terms", []) or [])}
    sym_dir_map = {
        "VDD": "input",
        "VSS": "input",
        "OUT_REP": "output",
        "VBIAS": "input",
        "IN_P": "input",
    }
    for nn in ["VDD", "VSS", "OUT_REP", "VBIAS", "IN_P"]:
        if nn not in sym_terms:
            ws["dbCreateTerm"](sym_nets[nn], nn, sym_dir_map[nn])
    ws["dbSave"](cv_sym)


class Option2Agent:
    def __init__(self, bridge: Bridge, cfg: Config):
        self.b = bridge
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

    def _get_metric(self, exprs: list[str], retries: int = 6, delay: float = 0.4) -> float:
        last: Any = None
        for expr in exprs:
            for _ in range(retries):
                try:
                    val = self.b.eval(expr)
                    if val is not None and str(val).strip().lower() not in {"nil", "none", ""}:
                        return self.parse_num(val)
                    last = val
                except Exception as exc:
                    last = exc
                time.sleep(delay)
        raise RuntimeError(f"Metric unavailable after fallbacks: {exprs}; last={last}")

    def _open(self, cell: str, mode: str = "a") -> Any:
        return self.b.call(
            "dbOpenCellViewByType",
            self.cfg.lib_name,
            cell,
            self.cfg.view,
            self.cfg.view,
            mode,
        )

    def _open_master(self, lib: str, cell: str) -> Any:
        for v in ("schematic", "symbol"):
            try:
                m = self.b.call("dbOpenCellViewByType", lib, cell, v, v, "r")
                if m is not None:
                    return m
            except Exception:
                pass
        raise RuntimeError(f"Cannot open master {lib}/{cell}")

    def _sch_create_pin(self, cv: Any, name: str, direction: str, x: float, y: float) -> None:
        # This Virtuoso has signature:
        # schCreatePin(cv master name direct offSheetP origin orient @optional ...)
        # If pin-master lookup fails, fallback to db terms so netlisting remains valid.
        last: Exception | None = None
        pin_masters: list[Any] = []
        for lib, cell in (("basic", "iopin"), ("basic", "ipin"), ("basic", "opin")):
            try:
                pin_masters.append(self._open_master(lib, cell))
            except Exception:
                pass

        for pm in pin_masters:
            for direct in (direction, "inputOutput", "input", "output"):
                try:
                    self.b.call("schCreatePin", cv, pm, name, direct, False, [x, y], "R0")
                    return
                except Exception as exc:
                    last = exc

        # Fallback: create net+term when sch pin API is not resolvable in current library setup.
        try:
            nets = {n.name: n for n in list(getattr(cv, "nets", []) or [])}
            net = nets.get(name) or self.b.call("dbCreateNet", cv, name)
            self.b.call("dbCreateTerm", net, name, direction)
            return
        except Exception as exc:
            last = exc
        raise RuntimeError(f"Pin creation failed for {name}: {last}")

    def _sch_create_inst(self, cv: Any, inst_name: str, x: float, y: float) -> Any:
        master = None
        # Most reliable: borrow the exact bound master object from TX_Main.
        try:
            cv_main = self._open("TX_Main", "r")
            for ii in list(getattr(cv_main, "instances", []) or []):
                m = getattr(ii, "master", None)
                if m is not None and m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell":
                    master = m
                    break
        except Exception:
            pass
        if master is None:
            master = self._open_master(self.cfg.lib_name, "tx_unit_cell")
        # schCreateInst expects a masterCV object, not lib/cell strings.
        candidates: list[tuple[Any, ...]] = [
            (cv, master, inst_name, [x, y], "R0"),
            (cv, master, inst_name, [x, y], "R0", 1),
        ]
        last: Exception | None = None
        for args in candidates:
            try:
                return self.b.call("schCreateInst", *args)
            except Exception as exc:
                last = exc
        raise RuntimeError(f"schCreateInst failed for {inst_name}: {last}")

    def step1_dynamic_replica_build(self, size: int) -> None:
        print("\n=== Step 1: Dynamic replica generator (no m parameter) ===")
        build_replica_schematic(self.b.ws, size, self.cfg.lib_name, self.cfg.tx_replica_cell)

        # Verify expected number of scalar slices and connectivity.
        cv_ro = self._open(self.cfg.tx_replica_cell, "r")
        count = 0
        disconnected: list[str] = []
        for ii in list(getattr(cv_ro, "instances", []) or []):
            m = getattr(ii, "master", None)
            if m is not None and m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell":
                count += 1
                for it in list(getattr(ii, "inst_terms", None) or []):
                    if getattr(it, "net", None) is None:
                        disconnected.append(f"{ii.name}/{it.term.name}")

        if count != size:
            raise RuntimeError(f"Replica build mismatch: expected {size}, found {count}")
        if disconnected:
            raise RuntimeError(f"Replica build has disconnected terms: {disconnected[:8]}")

        print(f"[OK] TX_Replica rebuilt dynamically with {size} slices and valid instTerms")

    def step2_prepare_tb_dual_supply(self) -> None:
        print("\n=== Step 2: Prepare tb_SBD_top dual independent supplies and R init ===")
        cv = self._open(self.cfg.tb_cell, "a")

        def get_tx_unit_master_from_replica() -> Any:
            cv_rep = self._open(self.cfg.tx_replica_cell, "r")
            for ii in list(getattr(cv_rep, "instances", []) or []):
                m = getattr(ii, "master", None)
                if m is not None and m.lib_name == self.cfg.lib_name and m.cell_name == "tx_unit_cell":
                    return m
            raise RuntimeError("Cannot find tx_unit_cell master in TX_Replica schematic")

        def inject_replica_bank_in_tb(size: int = 8) -> None:
            # Remove previous injected replicas.
            for ii in list(getattr(cv, "instances", []) or []):
                if str(getattr(ii, "name", "")).startswith("REP_"):
                    self.b.call("dbDeleteObject", ii)

            tx_master = get_tx_unit_master_from_replica()
            nets_local = {n.name: n for n in list(getattr(cv, "nets", []) or [])}
            for nn in ["VDD_REP", "gnd!", "net2", "VBIAS", "PRBS"]:
                if nn not in nets_local:
                    nets_local[nn] = self.b.call("dbCreateNet", cv, nn)

            term_to_net = {
                "VDD": "VDD_REP",
                "VSS": "gnd!",
                "TX_OUT": "net2",
                "BIAS_N": "VBIAS",
                "DATA_P": "PRBS",
            }

            for k in range(size):
                inst = self.b.call("schCreateInst", cv, tx_master, f"REP_{k}", [260 + 20 * k, -80], "R0")
                its = list(getattr(inst, "inst_terms", None) or [])
                if not its:
                    raise RuntimeError(f"Injected REP_{k} has empty inst_terms")
                for it in its:
                    tn = str(it.term.name)
                    if tn in term_to_net:
                        it.net = nets_local[term_to_net[tn]]

            print(f"[OK] Injected fallback replica bank REP_0..REP_{size-1} in tb_SBD_top")

        def connect_term(inst: Any, term_name: str, net_name: str) -> None:
            nets_local = {n.name: n for n in list(getattr(cv, "nets", []) or [])}
            net = nets_local.get(net_name) or self.b.call("dbCreateNet", cv, net_name)
            terms = [
                it
                for it in list(getattr(inst, "inst_terms", None) or [])
                if it is not None and getattr(it, "term", None) is not None and it.term.name == term_name
            ]

            if terms:
                for it in terms:
                    try:
                        it.net = net
                    except Exception:
                        pass

            # Verify assignment; some schematic bindings require reconnect by recreating instTerm.
            verified = False
            for it in list(getattr(inst, "inst_terms", None) or []):
                if it is not None and getattr(it, "term", None) is not None and it.term.name == term_name:
                    if getattr(it, "net", None) is not None and it.net.name == net_name:
                        verified = True
                        break

            if not verified:
                # Remove stale bindings and recreate explicit instTerm-to-net connection.
                for it in list(getattr(inst, "inst_terms", None) or []):
                    try:
                        if it is not None and getattr(it, "term", None) is not None and it.term.name == term_name:
                            self.b.call("dbDeleteObject", it)
                    except Exception:
                        pass

                mterms = {
                    t.name: t
                    for t in list(getattr(inst.master, "terms", None) or [])
                    if t is not None and getattr(t, "name", None) is not None
                }
                if term_name not in mterms:
                    raise RuntimeError(f"Missing term {inst.name}/{term_name}")
                self.b.call("dbCreateInstTerm", inst, mterms[term_name], net)

            # Final verify.
            for it in list(getattr(inst, "inst_terms", None) or []):
                if it is not None and getattr(it, "term", None) is not None and it.term.name == term_name:
                    if getattr(it, "net", None) is not None and it.net.name == net_name:
                        return
            raise RuntimeError(f"Failed to reconnect {inst.name}/{term_name} -> {net_name}")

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

        if inst_i0 is None or inst_v1 is None:
            raise RuntimeError("tb_SBD_top missing I0 or V1")

        # Recreate I1 if missing, using TX_Replica symbol master.
        if inst_i1 is None:
            rep_master = self.b.call(
                "dbOpenCellViewByType",
                self.cfg.lib_name,
                self.cfg.tx_replica_cell,
                "symbol",
                "schematicSymbol",
                "r",
            )
            inst_i1 = self.b.call("dbCreateInst", cv, rep_master, "I1", [140, 0], "R0", 1)
            print("[OK] Recreated missing I1 instance from TX_Replica symbol")

        # Always use direct replica-bank topology in tb for deterministic dynamic sizing.
        i1_terms = list(getattr(inst_i1, "inst_terms", None) or []) if inst_i1 is not None else []
        use_tb_fallback = True
        if use_tb_fallback:
            print("[INFO] Using direct replica-bank fallback in tb")
            if inst_i1 is not None:
                try:
                    self.b.call("dbDeleteObject", inst_i1)
                    inst_i1 = None
                    print("[OK] Removed hierarchical I1 instance")
                except Exception:
                    pass
            inject_replica_bank_in_tb(8)

        # TX main/replica VDD split.
        connect_term(inst_i0, "VDD", "VDD_MAIN")
        if not use_tb_fallback:
            connect_term(inst_i1, "VDD", "VDD_REP")
            connect_term(inst_i1, "VSS", "gnd!")
            connect_term(inst_i1, "OUT_REP", "net2")
            connect_term(inst_i1, "VBIAS", "VBIAS")
            connect_term(inst_i1, "IN_P", "PRBS")

        # V1 -> main supply.
        connect_term(inst_v1, "PLUS", "VDD_MAIN")
        connect_term(inst_v1, "MINUS", "gnd!")

        # VREP source creation/refresh.
        if inst_vrep is None:
            inst_vrep = self.b.call("dbCreateInst", cv, inst_v1.master, "VREP", [320, 40], "R0", 1)
        connect_term(inst_vrep, "PLUS", "VDD_REP")
        connect_term(inst_vrep, "MINUS", "gnd!")

        # Dedicated, clean replica driver for reliable branch current measurement.
        inst_vrep_drv = None
        for i in list(getattr(cv, "instances", []) or []):
            if i.name == "VREP_DRV":
                inst_vrep_drv = i
                break
        if inst_vrep_drv is None:
            inst_vrep_drv = self.b.call("dbCreateInst", cv, inst_v1.master, "VREP_DRV", [360, 80], "R0", 1)
        connect_term(inst_vrep_drv, "PLUS", "VDD_REP")
        connect_term(inst_vrep_drv, "MINUS", "gnd!")

        # Mirror V1 DC to VREP.
        vdc_val = "0.8"
        for p in list(getattr(inst_v1, "prop", None) or []):
            if p.name == "dc":
                vdc_val = str(p.value)
                break
        self.b.call("dbReplaceProp", inst_vrep, "dc", "string", vdc_val)
        self.b.call("dbReplaceProp", inst_vrep_drv, "dc", "string", vdc_val)

        # Reset R_load_rep to 450 at both ADE var and local R0 fallback.
        try:
            self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "R_load_rep" "{self.cfg.r_init_ohm:g}")')
            print("[OK] ADE R_load_rep=450")
        except Exception as exc:
            print(f"[WARN] ADE var set failed: {exc}")

        r0 = None
        for i in list(getattr(cv, "instances", []) or []):
            m = getattr(i, "master", None)
            if i.name == "R0" and m is not None and m.lib_name == "analogLib" and m.cell_name == "res":
                r0 = i
                break
        if r0 is not None:
            self.b.call("dbReplaceProp", r0, "r", "string", f"{self.cfg.r_init_ohm:g}")
            print("[OK] tb_SBD_top/R0.r=450")

        self.b.call("schCheck", cv)
        self.b.call("dbSave", cv)

        # Read-back verification to prevent silent miswires.
        cv_chk = self._open(self.cfg.tb_cell, "r")
        for n in ["I0", "I1", "V1", "VREP", "VREP_DRV"]:
            for ii in list(getattr(cv_chk, "instances", []) or []):
                if ii.name == n:
                    pairs = [(it.term.name, it.net.name if it.net else None) for it in list(getattr(ii, "inst_terms", None) or [])]
                    print(f"[CHK] {n}: {pairs}")
                    break
        if use_tb_fallback:
            rep_cnt = 0
            for ii in list(getattr(cv_chk, "instances", []) or []):
                if str(getattr(ii, "name", "")).startswith("REP_"):
                    rep_cnt += 1
            print(f"[CHK] fallback replica count in tb: {rep_cnt}")
        try:
            self.b.call("dbClose", cv)
        except Exception:
            pass

    def _simulate(self) -> None:
        s = self.b.call("asiGetCurrentSession")
        try:
            self.b.call("asiNetlist", s)
        except Exception:
            pass
        self.b.call("asiRunSimulation", s)
        time.sleep(self.cfg.sim_wait_s)

    def _measure_fitness(self) -> tuple[float, float, float, float, float, float, float, float, float]:
        # 1) Current sanity gate
        i_main = self._get_metric([
            'average(i("/V1/MINUS" ?result "tran"))',
            'average(i("/V1/PLUS" ?result "tran"))',
        ])
        i_rep = self._get_metric([
            'average(i("/VREP_DRV/MINUS" ?result "tran"))',
            'average(i("/VREP_DRV/PLUS" ?result "tran"))',
            'average(i("/VREP/MINUS" ?result "tran"))',
            'average(i("/VREP/PLUS" ?result "tran"))',
        ])

        # Use absolute ratio of magnitudes: I_main / I_rep
        ratio = abs(i_main) / max(abs(i_rep), 1e-18)

        # 2) Low-frequency swing matching
        vpp_main = self._get_metric([
            'peakToPeak(v("/net1" ?result "tran"))',
            'peakToPeak(v("/PRBS" ?result "tran"))',
        ])
        vpp_rep = self._get_metric([
            'peakToPeak(v("/net2" ?result "tran"))',
            'peakToPeak(v("/net3" ?result "tran"))',
        ])
        swing_err = abs(vpp_main - vpp_rep)

        # 3) High-frequency slew/rise matching
        tr_main = self._get_metric([
            'riseTime(v("/net1" ?result "tran") 10 90)',
            'risetime(v("/net1" ?result "tran") 10 90)',
        ])
        tr_rep = self._get_metric([
            'riseTime(v("/net2" ?result "tran") 10 90)',
            'risetime(v("/net2" ?result "tran") 10 90)',
        ])
        tr_err = abs(tr_main - tr_rep)

        # 4) Residual noise target (V_main - V_rep)
        residual_vpp = self._get_metric([
            'peakToPeak(v("/net1" "/net2" ?result "tran"))',
            'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))',
        ])

        pass_ratio = self.cfg.ratio_min <= ratio <= self.cfg.ratio_max
        pass_swing = swing_err < self.cfg.swing_tol_v
        pass_tr = tr_err < self.cfg.trise_tol_s
        pass_res = residual_vpp < self.cfg.residual_tol_vpp

        score = float(pass_ratio) + float(pass_swing) + float(pass_tr) + float(pass_res)
        return (
            i_main,
            i_rep,
            ratio,
            vpp_main,
            vpp_rep,
            swing_err,
            tr_err,
            residual_vpp,
            score,
        )

    def _set_r_load(self, value: float) -> float:
        v = max(min(value, self.cfg.r_max_ohm), self.cfg.r_min_ohm)
        self.b.eval(f'asiSetDesignVarVal(asiGetCurrentSession() "R_load_rep" "{v:g}")')
        return v

    def step3_multidim_optimize(self) -> None:
        print("\n=== Step 3: Multi-dimensional optimization loop (350..600, step 5..10) ===")
        r = self._set_r_load(self.cfg.r_init_ohm)
        step = self.cfg.r_step_ohm
        last_signed_err: float | None = None

        best: tuple[float, tuple[Any, ...]] | None = None

        for it in range(1, self.cfg.max_iters + 1):
            self._simulate()
            (
                i_main,
                i_rep,
                ratio,
                vpp_main,
                vpp_rep,
                swing_err,
                tr_err,
                residual_vpp,
                score,
            ) = self._measure_fitness()

            pass_ratio = self.cfg.ratio_min <= ratio <= self.cfg.ratio_max
            pass_swing = swing_err < self.cfg.swing_tol_v
            pass_tr = tr_err < self.cfg.trise_tol_s
            pass_res = residual_vpp < self.cfg.residual_tol_vpp

            print(
                f"[ITER {it}] R={r:.1f} ohm | I_main={i_main:.6e} A | I_rep={i_rep:.6e} A | "
                f"ratio={ratio:.4f} ({'PASS' if pass_ratio else 'FAIL'}) | "
                f"Vpp_main={vpp_main:.6e} V | Vpp_rep={vpp_rep:.6e} V | "
                f"dVpp={swing_err:.6e} V ({'PASS' if pass_swing else 'FAIL'}) | "
                f"dTr={tr_err:.6e} s ({'PASS' if pass_tr else 'FAIL'}) | "
                f"Residual_pp={residual_vpp:.6e} V ({'PASS' if pass_res else 'FAIL'})"
            )

            if best is None or score > best[0]:
                best = (score, (r, i_main, i_rep, ratio, swing_err, tr_err, residual_vpp))

            if pass_ratio and pass_swing and pass_tr and pass_res:
                print("[SUCCESS] All 4 fitness metrics passed")
                return

            # Immediate rejection gate for ratio failure; still continue search in bounded range.
            signed_err = vpp_main - vpp_rep
            if pass_ratio:
                # ratio good: do normal swing-guided adjustment
                if signed_err > 0:
                    r -= step
                else:
                    r += step
            else:
                # ratio bad: nudge toward balancing replica strength via R
                # if I_rep too small (ratio too high), decrease R; else increase R.
                if ratio > self.cfg.ratio_max:
                    r -= step
                else:
                    r += step

            if last_signed_err is not None and (signed_err > 0) != (last_signed_err > 0):
                step = max(5.0, step / 2.0)

            r = self._set_r_load(r)
            last_signed_err = signed_err

        if best is not None:
            r_b, i_m_b, i_r_b, ratio_b, dsw_b, dtr_b, res_b = best[1]
            raise RuntimeError(
                "Max iterations reached. "
                f"Best score={best[0]:.0f}/4 at R={r_b:.1f} ohm: "
                f"ratio={ratio_b:.4f}, dVpp={dsw_b:.3e} V, dTr={dtr_b:.3e} s, residual={res_b:.3e} V"
            )
        raise RuntimeError("Max iterations reached without measurable fitness values")


def main() -> int:
    cfg = Config()
    try:
        b = Bridge(cfg.port)
        print("[OK] Virtuoso:", b.call("getVersion"))

        agent = Option2Agent(b, cfg)
        # Build exact 8-slice lumped replica before R optimization.
        agent.step1_dynamic_replica_build(8)
        agent.step2_prepare_tb_dual_supply()
        agent.step3_multidim_optimize()

        print("[DONE] Option 2 flow complete")
        return 0
    except Exception as exc:
        print(f"[FATAL] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
