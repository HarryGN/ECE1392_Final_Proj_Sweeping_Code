from skillbridge import Workspace

ws = Workspace.open(5055)
queries = {
    "tran": 'outputs(?map nil ?result "tran")',
    "sp": 'outputs(?map nil ?result "sp")',
    "dcOpInfo": 'outputs(?map nil ?result "dcOpInfo")',
}
for name, expr in queries.items():
    try:
        print(name, "=", ws["evalstring"](expr))
    except Exception as ex:
        print(name, "ERR", ex)
