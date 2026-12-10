import subprocess 
import requests
import os 
from pathlib import Path


def check_server_up(port):
    r = requests.get(f'https://localhost:{port}/status/healthcheck')

    try:
        r.raise_for_status()
    except:
        restart_server()

    pass

def restart_server():
    pass 

def kill_server(port):
    pids = subprocess.Popen(
        ("netstat", "-ano"),
        stdout = subprocess.PIPE
    )
    server = subprocess.check_output(
        ("findstr", "0.0.0.0:8080"),
        stdin = pids
    )
    pids.wait()
    try:
        pid = server.decode().strip().split(' ')[-1].strip()
    except:
        return True 

    pkill = subprocess.run(
        ('taskkill', '/PID', pid, "/F")
    )
    if pkill.returncode != 0:
        return False 
    return True


def start_server():
    os.chdir(Path(__file__).parent)    
    start = subprocess.run(
        ("Start-Process", "uv", "-ArgumentList", "run portal-health", "-WindowStyle", "Hidden"),
        shell=True
    )
    return start.returncode
