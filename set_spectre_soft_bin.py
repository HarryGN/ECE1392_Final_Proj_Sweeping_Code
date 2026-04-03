"""Set Spectre soft_bin parameter to allow model violations."""
from skillbridge import Workspace

ws = Workspace.open(5055)
sess = ws["asiGetCurrentSession"]()

# Set simulator option
result = ws["evalstring"](
    'asiSetSimOption(asiGetCurrentSession() "spectre" "opt" "soft_bin=allmodels")'
)
print(f"Set soft_bin=allmodels: {result}")

# Verify
result2 = ws["evalstring"](
    'asiGetSimOption(asiGetCurrentSession() "spectre" "opt")'
)
print(f"Spectre options now: {result2}")
