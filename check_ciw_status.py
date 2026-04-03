"""Quick check: is a simulation currently running in Cadence?"""
from skillbridge import Workspace

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

ws = Workspace.open(5055)
sess = E(ws, "asiGetCurrentSession()")
print(f"session: {sess}")
status = E(ws, "asiGetStatus(asiGetCurrentSession())")
print(f"status: {status}")
running = E(ws, "asiIsRunning(asiGetCurrentSession())")
print(f"isRunning: {running}")
# Also check what analysis is configured
ana = E(ws, "asiGetAnalysisList(asiGetCurrentSession())")
print(f"analyses: {ana}")
