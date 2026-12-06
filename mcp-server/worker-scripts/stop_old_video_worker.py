"""Stop the old Muse AI Parallel Worker (muse_worker.py) on this PC.

Finds python processes whose command line contains muse_worker.py and
terminates ONLY those. Prints what it found and killed. Also reports
(read-only) whether any scheduled task mentions muse_worker.
Never touches other python processes (bridge agent, MCP server, Frontier).
"""
import subprocess


def run(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return f"[error: {e}]"


def find_pids_wmic():
    out = run(["wmic", "process", "where",
               "CommandLine like '%muse_worker.py%'",
               "get", "ProcessId", "/FORMAT:CSV"])
    pids = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("Node"):
            continue
        parts = line.rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.append(int(parts[1].strip()))
    return pids


def find_pids_powershell():
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine "
          "-like '*muse_worker.py*' } | Select-Object -ExpandProperty ProcessId")
    out = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    pids = []
    for line in out.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return pids


pids = find_pids_wmic()
method = "wmic"
if not pids:
    pids = find_pids_powershell()
    method = "powershell"
print(f"method={method} worker PIDs found: {pids}")

killed = []
for pid in pids:
    r = run(["taskkill", "/F", "/PID", str(pid)])
    print(f"taskkill PID {pid}: {r.strip()[:200]}")
    if "SUCCESS" in r.upper():
        killed.append(pid)
print(f"killed: {killed}")

sched = run(["schtasks", "/query", "/FO", "CSV", "/V"])
hits = [l for l in sched.splitlines()
        if "muse_worker" in l.lower() or "muse ai parallel" in l.lower()]
print(f"scheduled-task hits: {len(hits)}")
for h in hits[:5]:
    print("  " + h[:200])
print("done.")
