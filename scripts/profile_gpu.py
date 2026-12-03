"""End-to-end FP32 minibatch SGD on one physical OpenCL GPU, with a CPU reference step."""
import csv
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYOPENCL_CACHE_DIR", str(ROOT / "tmp/cl-cache"))
import numpy as np
import pyopencl as cl

WARMUP = 32
STEPS = 2048

SOURCE = """
__kernel void residual(__global const float *x, __global const float *w,
                       __global const float *y, __global float *err,
                       int features, int outputs) {
    int b = get_global_id(0), o = get_global_id(1);
    float v = -y[b * outputs + o];
    for (int k = 0; k < features; ++k) v += x[b*features+k] * w[k*outputs+o];
    err[b*outputs+o] = v;
}
__kernel void update(__global const float *x, __global float *w, __global const float *err,
                     int batch, int features, int outputs) {
    int k = get_global_id(0), o = get_global_id(1);
    float grad = 0;
    for (int b = 0; b < batch; ++b) grad += x[b*features+k] * err[b*outputs+o];
    w[k*outputs+o] -= (0.02f / (float)batch) * grad;
}
"""


def main():
    devices = [d for p in cl.get_platforms() for d in p.get_devices(device_type=cl.device_type.GPU)]
    if not devices:
        raise SystemExit("No OpenCL GPU device")
    dev = devices[0]
    ctx = cl.Context([dev])
    queue = cl.CommandQueue(ctx)
    start = time.perf_counter()
    program = cl.Program(ctx, SOURCE).build()
    compile_s = time.perf_counter() - start
    fwd, upd = program.residual, program.update
    hw = dict(name=dev.name, vendor=dev.vendor, driver=dev.driver_version, platform=dev.platform.name,
              version=dev.version, global_mem_bytes=dev.global_mem_size, pyopencl=cl.VERSION_TEXT,
              numpy=np.__version__, python=sys.version, os=platform.platform(), build_wall_s=compile_s,
              warmup_steps=WARMUP, timed_steps=STEPS, objective="linear regression SGD, mean over batch")
    (ROOT / "logs/gpu-environment.json").write_text(json.dumps(hw, indent=2), encoding="utf8")
    out = []
    for seed in (17, 31, 53):
        shapes = [(64,128,64), (128,512,128)]
        if seed == 31:
            shapes.reverse()
        for b, k, o in shapes:
            rng = np.random.default_rng(seed)
            x = rng.standard_normal((b,k), dtype=np.float32)
            y = rng.standard_normal((b,o), dtype=np.float32)
            w = rng.standard_normal((k,o), dtype=np.float32) / np.float32(k**.5)
            xp, wp, yp = [cl.Buffer(ctx, cl.mem_flags.READ_WRITE | cl.mem_flags.COPY_HOST_PTR, hostbuf=a)
                          for a in (x,w,y)]
            err = cl.Buffer(ctx, cl.mem_flags.READ_WRITE, y.nbytes)
            def step():
                fwd(queue, (b,o), None, xp, wp, yp, err, np.int32(k), np.int32(o))
                upd(queue, (k,o), None, xp, wp, err, np.int32(b), np.int32(k), np.int32(o))
            e0 = x @ w - y
            ref = w - np.float32(.02/b) * (x.T @ e0)
            step()
            read = np.empty_like(w)
            cl.enqueue_copy(queue, read, wp).wait()
            max_error = float(abs(ref-read).max())
            assert np.allclose(ref, read, atol=2e-5, rtol=2e-5)
            for _ in range(WARMUP):
                step()
            queue.finish()
            begin = time.perf_counter_ns()
            for _ in range(STEPS):
                step()
            queue.finish()
            elapsed = (time.perf_counter_ns()-begin)/1e9
            cl.enqueue_copy(queue, read, wp).wait()
            before = float((e0**2).mean())
            after = float(((x @ read - y)**2).mean())
            assert np.isfinite(after) and after < before
            out.append(dict(seed=seed,batch=b,features=k,outputs=o,timed_steps=STEPS,wall_s=elapsed,
                            examples_per_s=STEPS*b/elapsed,steps_per_s=STEPS/elapsed,
                            max_abs_step_error=max_error,initial_mse=before,final_mse=after))
    with (ROOT / "results/gpu-profile.csv").open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=list(out[0])); writer.writeheader(); writer.writerows(out)
    print(json.dumps(hw,ensure_ascii=True))
    for row in out:
        print(row)


if __name__ == "__main__":
    main()
