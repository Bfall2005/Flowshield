import matlab.engine
import numpy as np
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
MODEL_NAME = "Flowshield_Prototypefinal"

_eng = None  # one MATLAB engine, started on first use and reused


def _engine():
    #Start MATLAB once and reuse it for every run.
    global _eng
    if _eng is None:
        _eng = matlab.engine.start_matlab()
        _eng.addpath(str(MODEL_DIR), nargout=0)
        _eng.load_system(MODEL_NAME, nargout=0)
    return _eng


def shutdown():
    #Close the MATLAB engine (call when the app exits).
    global _eng
    if _eng is not None:
        _eng.quit()
        _eng = None


def _signal(eng, name):
    #Extract a logged Simulink signal and validate it.

    print(f"Extracting signal: {name}")

    eng.workspace["signal_name"] = name

    eng.eval("s = sim_result.logsout.get(signal_name);", nargout=0)

    #Check whether the signal was found
    exists = eng.eval("~isempty(s)", nargout=1)

    if not exists:
        raise RuntimeError(
            f"Signal '{name}' was not found in logsout. "
            "Check that signal logging is enabled in Simulink."
        )

    times = np.asarray(eng.eval("s.Values.Time", nargout=1), dtype=float).flatten()
    data = np.asarray(eng.eval("s.Values.Data", nargout = 1), dtype=float).flatten()
    print(f"Successfully extracted: {name}")

    return times, data

def _alert_level(urgent, warning):
    if urgent:
        return "Urgent"
    if warning:
        return "Warning"
    return "Normal"


def run_simulation(duration=3600, initial_volume=0.0):
    eng = _engine()

    # Push the GUI's initial volume into the V_t integrator for this run
    eng.set_param(
        f"{MODEL_NAME}/V_t",
        "InitialCondition",
        str(float(initial_volume)),
        nargout=0,
    )

    print("Running FlowShield simulation...")
    eng.workspace["sim_result"] = eng.sim(
        MODEL_NAME, "StopTime", str(duration), nargout=1
    )

    # Logged signals (urgent / warning / void_event must be logged in Simulink)
    times, volumes = _signal(eng, "bladder_volume")
    urgent_times, urgent = _signal(eng, "urgent")
    _, warning = _signal(eng, "warning")
    _, void_event = _signal(eng, "void_event")

    urgent_hits = np.where(urgent > 0)[0]

    # Simulation diagnostics
    print("\n--- Simulation Diagnostics ---")
    print(f"Maximum bladder volume: {np.max(volumes):.8f} mL")
    print(f"Maximum urgent signal: {np.max(urgent)}")
    print(f"Maximum warning signal: {np.max(warning)}")
    print(f"Urgent samples: {np.count_nonzero(urgent > 0)}")
    print(f"Warning samples: {np.count_nonzero(warning > 0)}")
    print(f"Peak alert: {_alert_level((urgent > 0).any(), (warning > 0).any())}")
    print("------------------------------\n")

    return {
        "times": times.tolist(),
        "volumes": volumes.tolist(),
        "initial_volume": float(volumes[0]),
        "final_volume": float(volumes[-1]),
        "final_alert": _alert_level(urgent[-1] > 0, warning[-1] > 0),
        "peak_alert": _alert_level((urgent > 0).any(), (warning > 0).any()),
        "state": "Voiding" if void_event[-1] > 0 else "Filling",
        "time_to_urgent": (float(urgent_times[urgent_hits[0]]) if urgent_hits.size else None),
        "duration": duration,
    }