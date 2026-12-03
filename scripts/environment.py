"""Capture the research host and the separate cost of fitting fixed historical tables."""
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import zlib
from model import ROOT,fit


def main():
    path=ROOT/"config/predictor.json"
    original=path.read_bytes()
    before=hashlib.sha256(original).hexdigest()
    t=time.perf_counter()
    fit()
    seconds=time.perf_counter()-t
    assert original.replace(b"\r\n",b"\n")==path.read_bytes().replace(b"\r\n",b"\n")
    path.write_bytes(original)
    hw=None
    if os.name=="nt":
        cmd=("Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,TotalPhysicalMemory | ConvertTo-Json -Compress")
        hw=json.loads(subprocess.check_output(["powershell","-NoProfile","-Command",cmd]))
        cmd="Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors | ConvertTo-Json -Compress"
        hw["cpu"]=json.loads(subprocess.check_output(["powershell","-NoProfile","-Command",cmd]))
        cmd="Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion | ConvertTo-Json -Compress"
        hw["video"]=json.loads(subprocess.check_output(["powershell","-NoProfile","-Command",cmd]))
    result=dict(host=hw,os=platform.platform(),kernel=platform.version(),arch=platform.machine(),
                python=sys.version,zlib=zlib.ZLIB_RUNTIME_VERSION,replay_dependencies="Python standard library",
                fixed_predictor_wall_s=seconds,predictor_sha256=before,
                predictor_cpu_training="Grouped medians and order statistics, no neural training or weights")
    (ROOT/"logs/environment.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print("Fixed predictor fit and margin calibration:",round(seconds,4),"wall seconds")


if __name__=="__main__":
    main()
