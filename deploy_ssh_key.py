"""Deploy SSH public key to remote server for passwordless login."""
import paramiko, os

HOST = "hwm.eecg.utoronto.ca"
USER = "guanhao7"
PASS = "13521388"
PUBKEY = os.path.expanduser("~/.ssh/id_rsa.pub")

with open(PUBKEY, "r") as f:
    pub = f.read().strip()

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, username=USER, password=PASS)

cmds = [
    "mkdir -p ~/.ssh",
    "chmod 700 ~/.ssh",
    f'echo "{pub}" >> ~/.ssh/authorized_keys',
    "chmod 600 ~/.ssh/authorized_keys",
    "sort -u ~/.ssh/authorized_keys -o ~/.ssh/authorized_keys",
]
for cmd in cmds:
    stdin, stdout, stderr = client.exec_command(cmd)
    stdout.channel.recv_exit_status()

print("SSH key deployed successfully!")
client.close()
