# TachyonPulse — 5-Minute Mid-Review Demo Runbook

Every command and expected output below was executed live on this Windows 11 machine (`Python 3.15.3`, `.venv`) on 2026-12-25.

> **Prerequisite:** Port `8000` must be free before starting `target_app`.

---

## Step 1 (~45 s) — Start `target_app` and get the real child Python PID

On Windows inside a `.venv`, launching Python spawns a launcher wrapper process and a child Python process. Always use the **real child Python PID** printed by `target_app` (not the wrapper PID), or `sys.remote_exec` fails.

**Command (Terminal 1):**

```powershell
cd D:\Projects\TachyonPulse-repo
.\.venv\Scripts\python.exe -m target_app.run
```

**Expected output:**

```text
Starting target_app (PID: 6152)
INFO:     Started server process [6152]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
```

Verify health (Terminal 2):

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" | ConvertTo-Json -Compress
```

Expected output:

```json
{"status":"ok"}
```

**Fallback screenshot:** `reports/mid-review/screenshots/01-flamegraph-dark-1440x900.png` (if live server startup fails).

---

## Step 2 (~45 s) — Attach the event-loop blocker detector

Replace `6152` with the PID printed in Step 1.

**Command (Terminal 2):**

```powershell
$blockerFile = Join-Path $env:TEMP "tp_demo\blockers.jsonl"
New-Item -ItemType Directory -Force -Path (Split-Path $blockerFile) | Out-Null
.\.venv\Scripts\python.exe -m profiler 6152 --detect-blockers --block-threshold-ms 20 --blocker-output $blockerFile
```

**Expected output:**

```text
Injected event-loop blocker detector into PID 6152 (threshold=20.0ms) -> C:\Users\SUMIT\AppData\Local\Temp\tp_demo\blockers.jsonl
```

**Fallback screenshot:** `reports/mid-review/screenshots/05-blockers-panel-dark-1440x900.png`.

---

## Step 3 (~45 s) — Trigger `/cpu` and `/block`

**Command (Terminal 2):**

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/cpu" | ConvertTo-Json -Compress
1..3 | ForEach-Object { Invoke-RestMethod -Uri "http://127.0.0.1:8000/block" | ConvertTo-Json -Compress }
```

**Expected output:**

```json
{"iterations":200000,"checksum":304002,"elapsed_ms":37.5}
{"blocked_ms":50.0,"elapsed_ms":50.6}
{"blocked_ms":50.0,"elapsed_ms":50.54}
{"blocked_ms":50.0,"elapsed_ms":50.29}
```

**Fallback screenshot:** `reports/mid-review/screenshots/05-blockers-panel-dark-1440x900.png`.

---

## Step 4 (~60 s) — Attach the async-aware sampler while triggering `/cpu`

**Command (Terminal 2):**

```powershell
$foldedFile = Join-Path $env:TEMP "tp_demo\demo.folded"
$samplerJob = Start-Job -ScriptBlock {
    param($out, $rpid)
    Set-Location "D:\Projects\TachyonPulse-repo"
    & .\.venv\Scripts\python.exe -m profiler $rpid --duration 3 --rate 100 --async-aware --output $out
} -ArgumentList $foldedFile, 6152
1..10 | ForEach-Object { Invoke-RestMethod -Uri "http://127.0.0.1:8000/cpu" | Out-Null }
Wait-Job $samplerJob | Out-Null
Receive-Job $samplerJob
Remove-Job $samplerJob
```

**Expected output:**

```text
Captured 300 samples in 3.00 seconds
Sample rate: 99.98 samples/sec
Error rate: 0.00
Collapsed stack output written to C:\Users\SUMIT\AppData\Local\Temp\tp_demo\demo.folded
Saved raw samples for PID 6152 (duration=3.0s, rate=100Hz, interval_usec=10000, async_aware=True) to C:\Users\SUMIT\AppData\Local\Temp\tp_demo\demo.folded (880 bytes)
```

Preview the folded stack file:

```powershell
Get-Content $foldedFile -TotalCount 3
```

Expected output:

```text
tid:23124;<task>:Task-1:0;server.py:Server.serve:90;server.py:Server._serve:107;server.py:Server.main_loop:248;tasks.py:sleep:732 300
tid:23124;<task>:Task-2:0;on.py:LifespanOn.main:86;proxy_headers.py:ProxyHeadersMiddleware.__call__:30;applications.py:FastAPI.__call__:1209;_runtime.py:lifespan:252;applications.py:Starlette.__call__:96;errors.py:ServerErrorMiddleware.__call__:151;_asgi.py:ExceptionTelemetryMiddleware.__call__:164;_body_limit.py:AppBodyLimitMiddleware.__call__:80;exceptions.py:ExceptionMiddleware.__call__:49;asyncexitstack.py:AsyncExitStackMiddleware.__call__:18;routing.py:Router.__call__:683;routing.py:APIRouter.app:2952;routing.py:Router.lifespan:668;_runtime.py:lifespan.<locals>.wrapped_receive:228;on.py:LifespanOn.receive:137;queues.py:Queue.get:186 300
tid:23124;<task>:Task-5:0;windows_events.py:IocpProactor.accept.<locals>.accept_coro:567 300
```

**Fallback screenshots:**
- `reports/mid-review/screenshots/01-flamegraph-dark-1440x900.png`
- `reports/mid-review/screenshots/03-async-sample-dark-1440x900.png`

---

## Step 5 (~45 s) — Show the blocker events

**Command (Terminal 2):**

```powershell
Get-Content $blockerFile
```

**Expected output (excerpt from live run):**

```json
{"duration_ms":40.703,"callback":"cpu","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":75,"timestamp":"2026-12-25T09:31:32.274198+00:00","thread_id":23124,"unwound":false}
{"duration_ms":54.095,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-25T09:31:32.337026+00:00","thread_id":23124,"unwound":false}
{"duration_ms":54.777,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-25T09:31:32.394167+00:00","thread_id":23124,"unwound":false}
{"duration_ms":53.672,"callback":"block","source_file":"D:\\Projects\\TachyonPulse-repo\\target_app\\main.py","source_line":90,"timestamp":"2026-12-25T09:31:32.450333+00:00","thread_id":23124,"unwound":false}
```

**Fallback screenshot:** `reports/mid-review/screenshots/05-blockers-panel-dark-1440x900.png`.

---

## Step 6 (~60 s) — Open the flamegraph dashboard

**Command (Terminal 3):**

```powershell
cd D:\Projects\TachyonPulse-repo\dashboard
npm run dev
```

Open the local URL printed by Vite (default `http://localhost:5173`). Use the bundled real samples (`day8-raw.folded`, `day11-async.folded`, `mid-review-blockers-20ms.jsonl`) or drag-and-drop `$foldedFile` / upload `$blockerFile`.

**Fallback screenshots:**
- `reports/mid-review/screenshots/01-flamegraph-dark-1440x900.png`
- `reports/mid-review/screenshots/02-flamegraph-light-1440x900.png`
- `reports/mid-review/screenshots/03-async-sample-dark-1440x900.png`
- `reports/mid-review/screenshots/04-zoomed-state-dark-1440x900.png`
- `reports/mid-review/screenshots/05-blockers-panel-dark-1440x900.png`
- `reports/mid-review/screenshots/06-mobile-390x844.png`

---

## Measured Overhead Numbers (quoted from `reports/mid-review/overhead.md`)

All figures below are verbatim from [reports/mid-review/overhead.md](../reports/mid-review/overhead.md) (`5` runs per mode, loopback `127.0.0.1:8000`, Windows 11, Python `3.15.3`):

- **`/health` (1000 seq)**
  - Baseline (no profiler): `0.839 [0.602–1.175]` ms (`1191.4 [850.6–1661.1]` RPS)
  - Sampler 100 Hz: `1.255 [0.874–1.364]` ms (`+49.61%`, within noise — ranges overlap)
  - Sampler 1000 Hz: `1.263 [0.998–1.381]` ms (`+50.57%`, within noise — ranges overlap)
  - Sampler 100 Hz (`--async-aware`): `0.779 [0.618–0.924]` ms (`-7.14%`, within noise — ranges overlap)
  - Blocker detector (20 ms): `0.805 [0.662–1.140]` ms (`-3.97%`, within noise — ranges overlap)
- **`/work` (100 seq)**
  - Baseline (no profiler): `62.965 [62.821–63.019]` ms (`15.9 [15.9–15.9]` RPS)
  - Sampler 100 Hz: `62.176 [61.891–62.462]` ms (`-1.25%`, separated)
  - Sampler 1000 Hz: `61.420 [61.187–62.113]` ms (`-2.45%`, separated)
  - Sampler 100 Hz (`--async-aware`): `61.665 [61.360–61.714]` ms (`-2.06%`, separated)
  - Blocker detector (20 ms): `61.312 [60.905–62.053]` ms (`-2.63%`, separated)
- **`/cpu` (100 seq)**
  - Baseline (no profiler): `23.751 [21.929–24.571]` ms (`42.1 [40.7–45.6]` RPS)
  - Sampler 100 Hz: `26.028 [20.912–27.495]` ms (`+9.59%`, within noise — ranges overlap)
  - Sampler 1000 Hz: `22.802 [21.902–24.746]` ms (`-4.00%`, within noise — ranges overlap)
  - Sampler 100 Hz (`--async-aware`): `23.206 [18.936–24.948]` ms (`-2.30%`, within noise — ranges overlap)
  - Blocker detector (20 ms): `25.715 [24.706–28.140]` ms (`+8.27%`, separated)
- **`/health` (10 concurrent x 100)**
  - Baseline (no profiler): `5.262 [4.269–6.479]` ms (`1806.9 [1468.8–2183.8]` RPS)
  - Sampler 100 Hz: `5.643 [4.052–6.684]` ms (`+7.24%`, within noise — ranges overlap)
  - Sampler 1000 Hz: `5.298 [4.827–5.753]` ms (`+0.70%`, within noise — ranges overlap)
  - Sampler 100 Hz (`--async-aware`): `4.539 [4.471–6.470]` ms (`-13.74%`, within noise — ranges overlap)
  - Blocker detector (20 ms): `3.985 [3.721–5.812]` ms (`-24.27%`, within noise — ranges overlap)

---

## Cleanup

Stop `target_app` (Ctrl+C in Terminal 1, or kill the PID) and remove temporary files:

```powershell
Stop-Process -Id 6152 -Force -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $env:TEMP "tp_demo") -ErrorAction SilentlyContinue
```
