from skillbridge import Workspace
ws = Workspace.open(5055)
r = ws["evalstring"]("strcat(\"OK \" getVersion(\"Virtuoso\"))")
print(f"Connected: {r}")
