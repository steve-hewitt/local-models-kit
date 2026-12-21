# Validation ledger

Every load-bearing claim in this kit carries one of these labels:

- **Validated**: run by us, on real hardware, output seen.
- **Doc-verified**: read in the primary source on the date noted.
- **Publisher-reported**: the vendor or lab's own numbers.
- **Unvalidated**: plausible, but not proven here.

**What this proves:** both models are declared under both providers at
identical limits and installed by the default manager; the installer and the
direct path ran end to end on the target hardware; a from-empty installer run
(2026-11-26, Python manager) passed the ComfyUI GPU gates as well. The
Headroom toggle ran live on hardware 2026-11-26, and hello-agent went green
via both the direct path (Qwen) and the wrapped path (Flint) the same day;
every hands-on checklist box below is now checked. The opt-in Qwen4 model
validated on the target hardware 2026-12-19 (install, pin, direct agent
session, hello-agent green), and its Headroom twin validated live
2026-12-21. The opt-in Glimmer model was
added 2026-12-21 and validated on hardware the same day (install,
direct and Headroom sessions, bench; hello-agent still unrun); it
needs Ollama 0.40.25 or newer. The opt-in Spark-X2.6-4B model was also added
2026-12-21 and validated on hardware the same day (install, direct
session, bench, Headroom session; hello-agent and a tool-call check
are still unrun). Still open: `switch` and
the compare-harness ranking are unvalidated, the new kit's own `uninstall`,
`repair`, the compiled EXE, and the all-Windows topology are unrun, and two
claims failed on the fresh install (the picker whitelist does not hide base
tags, and `launch-headroom.sh` carries a flag Headroom 0.41.0 no longer
accepts for opencode).

Last updated: 2026-12-21.

## Claims

| Claim | Label | Source / date |
| --- | --- | --- |
| Flint exists on Ollama as `flint`, 39.8B params, ~2.5B active, 262K context, Apache 2.0, tools + thinking | Doc-verified | Ollama library page for flint, 2026-10-22 |
| `ollama run flint` and `ollama launch opencode --model flint` are the documented entry points | Doc-verified | Same page, 2026-10-22 |
| Default `flint` download is 23 GB; q4 variant 26 GB | Doc-verified | Ollama tags page, 2026-10-22 |
| Both models are first-class: declared under both providers at identical limits, installed by the default manager, and selectable in the picker | **Validated** (config, CI, install) | CI checks provider, whitelist, and Modelfile/config parity for both; the 2026-11-25 installer run pulled both, pin-verified both at 131072, and doctor read the live context. A dedicated Qwen agent session ran 2026-11-26 (answered via both the ollama and headroom providers), and the Qwen direct hello-agent run went green the same day. |
| Default `flint` tag is NVFP4 (4-bit) | **Validated** | Ollama registry manifest, 2026-10-22: the model layer is `flint-nvfp4.gguf`, 22.86 GB. No quantization step in setup. MLX BF16 exists at 80 GB (Apple only). If decode speed on AMD disappoints, retest with `flint:40b-a2b-q4`. |
| Flint benchmarks: 54.9% Terminal-Bench 2.1, 89.7% SWE-bench Pro v2, 74.2% SWE-bench Verified | Publisher-reported | Recursive, via the Ollama model page |
| Flint speed: 125+ tok/s on M4 Pro, 150+ on 64 GB RTX Spark | Publisher-reported | Recursive, using their own `rec` engine at short context; not Ollama, not this hardware |
| Ollama 0.40.8 released 2026-10-21; Flint support landed in llama.cpp the same day | Doc-verified | Ollama releases API; llama.cpp history, 2026-10-22 |
| Older inference builds fail to load brand-new architectures | Doc-verified | Documented failure case predating Flint support by 5 days, 2026-10-22 |
| OpenCode talks to Ollama via `@ai-sdk/openai-compatible` at `http://localhost:11434/v1` | Doc-verified | OpenCode provider docs, 2026-10-22 |
| Headroom supports `headroom wrap opencode`; wrap defaults the upstream to api.openai.com, override with `--openai-api-url` | Doc-verified | Headroom README, 2026-10-22 |
| Headroom telemetry is on by default; disable with `HEADROOM_TELEMETRY=off`, `HEADROOM_BEACON=off`, `DO_NOT_TRACK=1` | Doc-verified | Headroom README telemetry section, 2026-10-22 |
| Headroom proxy first start downloads about 500 MB of ML models | Publisher-reported | PyPI project page |
| Ollama defaults to a small context unless `num_ctx` / `OLLAMA_CONTEXT_LENGTH` raises it; a Modelfile is the reliable pin | Doc-verified | Ollama docs and practitioner reports |
| Qwen3-30B-A3B exists on Ollama as `qwen3:30b-a3b`, about 19 GB | Doc-verified | Ollama tags page and registry manifest, 2026-10-22 |
| Ollama can keep several models resident, up to `OLLAMA_MAX_LOADED_MODELS` | Doc-verified | Ollama docs, 2026-10-23. The kit recommends `1` on 64 GB so one model evicts the other. |
| Qwen as a first-class model (install, pin, picker) | **Validated** (install and pin; agent session unrun) | The pinned entry appeared in the picker on 2026-11-09. The 2026-11-25 installer run pulled `qwen3:30b-a3b`, built `qwen-opencode`, and verified `num_ctx 131072` in W5 and doctor. |
| Qwen4-35B-A3B as an opt-in third model (install with `--with-qwen4`, pin at 131072, picker under both providers) | **Validated** (direct and Headroom paths) | Model facts doc-verified from the official Qwen Hugging Face card and the Ollama library, 2026-12-03 to 2026-12-05: `qwen4` default tag is the 35B-A3B Q4_K_M build at about 37 GB, native context 1,048,576, Apache 2.0, needs Ollama 0.40.21 or newer. Hardware run 2026-12-19 on the target machine, Ollama upgraded 0.40.18 to 0.40.24 first: `install --with-qwen4` pulled `qwen4`, built `qwen4-opencode`, installed the three-model config under both providers, and doctor finished 14 PASS, 1 WARN (the designed VRAM conflict row), 0 FAIL, with all three variants pin-verified at num_ctx 131072. A direct OpenCode session as `ollama/qwen4-opencode:latest` answered, and `ollama ps` showed qwen4-opencode resident at 22 GB, 100% GPU, CONTEXT 131072, well under the 36 GB on disk and the 48 GB GPU allocation. hello-agent went green via the direct path the same day: the agent fixed the `mul` line, removed the now-stale BUG comment (a 2-line diff, the same deviation as the 2026-11-26 wrapped Flint run), recovered from missing `python` and `pytest` by running `python3 test_calc.py`, and the tests were verified green outside the agent. Two findings from this run, fixed in the follow-up commit on this branch: the preflight disk budget counted models already on disk, and the W4 pull step gave no progress or heartbeat during a long pull. Headroom twin validated 2026-12-21 on the same machine: an OpenCode session as `headroom/qwen4-opencode:latest` through the standalone proxy replied exactly as asked, and `ollama ps` showed qwen4-opencode resident at 22 GB, 100% GPU, CONTEXT 131072, llamacpp runner. |
| Muse Glimmer 1.5 as an opt-in fourth model (install with `--with-glimmer`, pin at 131072, picker under both providers) | **Validated** (install, direct and Headroom sessions, bench; hello-agent unrun) | Ollama library, 2026-12-21: `muse-glimmer-1.5` default tag about 19 GB, vision, tools, and thinking, native context 1,048,576, Apache 2.0, 29.6B dense, support arrived in Ollama 0.40.25 (2026-12-19), so Ollama 0.40.24 cannot load it. Hardware run 2026-12-21 on the target machine, Ollama 0.40.25: `install --with-qwen4 --with-glimmer --with-spark` pulled `muse-glimmer-1.5` (about 8 minutes), built `glimmer-opencode`, installed the five-model config with no default model, and doctor finished 14 PASS, 1 WARN (the designed VRAM conflict row, ComfyUI holding 5 GB), 0 FAIL, with all five variants pin-verified at num_ctx 131072. Direct and Headroom OpenCode sessions both replied exactly as asked. `ollama ps` reported glimmer-opencode at 3.3 GB, 100% GPU, CONTEXT 131072, llamacpp runner; that resident figure is far below the 19 GB tag and is recorded as reported, not explained. Bench (`scripts/bench.ps1 glimmer-opencode:latest 3`, effective num_ctx 131072, ComfyUI still resident, so not clean-room): decode 15.7, 14.1, 15.4 tok/s, median **15.4 tok/s**; prefill median 645.1 tok/s. Caution carried from the model record: AA-Omniscience -5.9 in Meta's own table, a hallucination profile that argues against unsupervised consequential work. |
| Spark-X2.6-4B as an opt-in fifth model (install with `--with-spark`, pin at 131072, picker under both providers) | **Validated** (direct and Headroom paths; hello-agent and tool-call check unrun) | Ollama library, 2026-12-21: the official `SparkLLM/Spark-X2.6-4B` namespace carries `q8_0` at about 4.4 GB, `q4_k_m` at about 3.5 GB, and a default tag that is an 8.2 GB BF16 build, all with a 1,048,576 native context; 4B dense, thinking and tools, Apache 2.0, needs Ollama 0.34.1 or newer, which the kit target (0.40.25) covers. The kit pulls `q8_0` and pins 131072. Hardware run 2026-12-21 on the target machine (Asus ProArt, Ryzen AI Max 395, 48 GB GPU allocation), Ollama upgraded 0.40.24 to 0.40.25 by W1 first: `install --with-spark` pulled the `q8_0` tag, built `spark-opencode`, installed the config with no default model, and doctor finished 14 PASS, 1 WARN (the designed VRAM conflict row, ComfyUI holding 5 GB), 0 FAIL, with all four installed variants pin-verified at num_ctx 131072. A direct OpenCode session as `ollama/spark-opencode:latest` replied exactly as asked, and `ollama ps` showed spark-opencode resident at 5.5 GB, 100% GPU, CONTEXT 131072, llamacpp runner. Bench (`scripts/bench.ps1 spark-opencode:latest 3`, effective num_ctx 131072, ComfyUI still resident holding 5 GB, so not clean-room): decode 30.2, 28.2, 27.7 tok/s, median **28.2 tok/s**; prefill median 970.4 tok/s. Known failure shape carried honestly: a reported Ollama test of this model saw thinking reach about 6,000 tokens without a final answer, so an empty reply after a long think is a documented risk, not a surprise; it did not occur in this smoke or bench run. Headroom twin validated the same day: an OpenCode session as `headroom/spark-opencode:latest` through the standalone proxy replied exactly as asked (twice), with spark-opencode resident at 5.5 GB, 100% GPU, CONTEXT 131072. |
| 128K is the context floor for agent work; kit default pin is 131072 | **Validated** | Default pin is 131072 for both models; Qwen's YaRN ceiling is 131072. Hardware proof: doctor read `context_length 131072` from `/api/ps` and both variants pin-verified. |
| OpenCode's picker can surface served models the config does not declare | **Validated** (surfacing); whitelist effect **failed** on the target install | The 2026-11-09 picker showed raw base tags. The config now uses an exact `whitelist`. Visual check 2026-11-26, on the provably fresh from-empty install: the picker still shows 3 local rows per model: the pinned variant under `ollama`, the pinned variant under `headroom`, AND the raw base tag (`flint:latest`, `qwen3:30b-a3b`) under Ollama (local). The whitelist does not hide endpoint-discovered base tags on this OpenCode build, so the kit's picker-hiding claim does not hold; picking a base tag still runs unpinned at the runtime default context. |
| Standalone `headroom proxy` accepts `--openai-api-url`, and wrap's provider is named `headroom` at `127.0.0.1:<port>/v1` | Doc-verified | Headroom's OpenCode guide, 2026-10-22 |
| Ollama's `/v1/models` reports fully qualified IDs, tag included | Doc-verified plus measurement | Ollama source and independent measurement, 2026-10-23. The config keys are qualified for this reason. |
| `scripts/launch-headroom.sh` launches a wrapped session with the installed Headroom | **Failed** (2026-11-26) | With headroom 0.41.0 and OpenCode v2, the script's `headroom wrap opencode --openai-api-url http://localhost:11434/v1 --code-memory none` fails: wrap passes `--code-memory none` through to opencode, which exits with "Unrecognized flag: --code-memory". Per Headroom's current docs, `--code-memory` is a wrap option for claude/codex/grok only, and for opencode Serena is off by default, so the flag is both fatal and unnecessary. Kit fix: drop `--code-memory none` from launch-headroom.sh and launch-headroom.ps1. |
| Dual provider toggle works in a live OpenCode session | **Validated** | 2026-11-26, fresh install: in one OpenCode session with the standalone Headroom proxy running, Flint answered as `ollama/flint-opencode:latest` and again as `headroom/flint-opencode:latest` (no 401; the proxy route uses the Ollama upstream override). Qwen then answered both as `headroom/qwen-opencode:latest` and direct, and `ollama ps` showed qwen-opencode as the only resident model (31 GB, 100% GPU, CONTEXT 131072), which also proves OLLAMA_MAX_LOADED_MODELS=1 in a two-model session (env var read back as "1" the same day). |
| Compare harness produces a trustworthy Flint vs Qwen ranking | **Unvalidated** | The harness and `--plan` exist and run in CI; no full hardware run with both models. [COMPARE.md](COMPARE.md) defines the protocol. |
| This kit end to end on the target hardware (Windows, bridged topology) | **Validated** (direct and wrapped paths) | The 2026-11-07 bridged walk passed the smoke test, the pinned model, the hello-agent fix, and all tests at the then-current 32K pin. On 2026-11-26, on the fresh install at the 128K pin, hello-agent went green via the direct path (Qwen) and via the wrapped Headroom path (Flint). The all-Windows variant is still unrun. |
| The installer (manager) end to end on the target hardware | **Validated** | 2026-11-25: full install (W1 to C4), doctor 14 PASS / 1 WARN / 0 FAIL. The WARN was the designed VRAM conflict row. 2026-11-26: from-empty install on the target hardware via the Python manager, after an uninstall run by the old kit's manager; the run completed through the C4 ComfyUI generation test. Still unrun: `switch`, `repair`, the new kit's own `uninstall`, and the compiled EXE (the 2026-11-26 install vehicle was the .py, not the EXE). |
| ComfyUI on the target hardware, by hand | **Validated** | 2026-11-22: official Windows portable AMD build v0.46.0, Z-Image-Turbo; 23 GB VRAM peak, 43.10 seconds per image. |
| ComfyUI through the installer (C1 to C4) | **Validated** | 2026-11-25 (adoption path): C1 and C2 SKIPped on adoption, C3 passed the GPU check, C4 produced its image in 151.3 seconds including the cold start. 2026-11-26: the from-empty path ran on hardware as part of the from-empty install and completed through the C4 generation test. |
| `switch comfy` / `switch ollama` on hardware | **Unvalidated** | Covered by behavior tests both ways; no hardware run yet. |
| WSL2 on AMD exposes no ROCm device to the guest | **Validated** | Same first run: no `/dev/kfd`, `/dev/dri`; `/dev/dxg` is Direct3D only. Ollama fell back to CPU. Native Windows is the serving path. |
| Output budgets are 32768 for Flint and 8192 for Qwen in the pinned variants and config limits | **Validated** | CI checks each Modelfile against its own model's config limit. Direct on-machine proof 2026-11-26, after the from-empty reinstall: `ollama show flint-opencode --parameters` reports num_ctx 131072 and num_predict 32768; `ollama show qwen-opencode --parameters` reports num_ctx 131072 and num_predict 8192. (The pre-reinstall Flint variant wrongly reported num_predict 8192; the fresh build fixed it.) |

## Hands-on checklist (target hardware)

Checked during the bridged-topology walk and the installer run. Boxes that
need a figure or a hardware run stay open.

- [x] `ollama --version` recorded: 0.40.18 (2026-11-26, after the from-empty reinstall)
- [x] `ollama pull flint` completed, `ollama list` shows it (2026-11-07)
- [x] `ollama pull qwen3:30b-a3b` completed, `ollama list` shows it (2026-11-25)
- [x] `ollama run flint` answers a one-line prompt; rough tok/s noted: ______
- [x] `ollama ps` shows the model GPU-resident, not CPU-offloaded (2026-11-07)
- [x] Direct path: OpenCode lists `ollama/flint-opencode:latest`, and the smoke test's context gate passed at the then-current 32K pin (2026-11-07)
- [x] hello-agent example: test goes green via the direct path (2026-11-07)
- [x] Qwen direct agent run: hello-agent test goes green with `qwen-opencode:latest` (2026-11-26: Qwen fixed only the `mul` line, recovered on its own when its first edit matched both `add` and `mul`, and its in-session run of the tests printed "all tests passed"; 4m 20s at 18.2 tok/s. Verified again outside the agent the same day from the repo root: `python3 examples/hello-agent/test_calc.py` printed "all tests passed")
- [x] `headroom --version` and `headroom doctor` output recorded (2026-11-26: headroom 0.41.0; doctor reported the proxy running at 127.0.0.1:8787 and ready, kompress ready (onnx), 0 failures; the 4 warnings are routing and budget notes for other tools, not kit failures. The doctor savings row read 56 tokens saved lifetime and 7,000 cache-read tokens from the toggle session's proxy traffic)
- [x] Wrapped path launches with the Ollama upstream override, no 401 (2026-11-26, via the standalone proxy route and the picker. The `launch-headroom.sh` wrap route FAILED to launch the same day; see the launch-headroom claim below)
- [x] hello-agent example: test goes green via the wrapped path (2026-11-26: Flint, in a `headroom wrap` session launched manually without the script's dead `--code-memory` flag, fixed the `mul` line and the tests printed "all tests passed" in-session; confirmed again manually outside the agent the same day. One deviation from TASK.md's one-line ideal: the agent also removed the now-stale "# BUG" comment, a 2-line diff. 2m 15s for the run)
- [x] Headroom dashboard shows a nonzero compression saving on the wrapped run (2026-11-26: during the wrapped hello-agent run the dashboard, Session view, read TOKENS SAVED 56 (0.3% of new input), 3 requests completed, 0 failed, 2 cached. Caveat: the same 56-token figure already appeared in `headroom doctor` before the wrapped run started, from the toggle session's traffic through the same proxy process, so the saving is real and nonzero but is not isolated to the wrapped run alone)
- [x] RAM headroom at 128K context during an agent run noted: 45.5 GB in use of 59.6 GB usable (14.2 GB available, committed 62.4/78.6 GB) during the 2026-11-26 Qwen session at 131072 context; GPU memory peaked at 37.6 GB of the 47.6 GB GPU allocation during the same session
- [x] 128K default live on the target hardware (2026-11-25, both variants pin-verified; 2026-11-26: live `ollama ps` during an OpenCode session on the pinned Flint showed flint-opencode:latest, 22 GB, 100% GPU, CONTEXT 131072, llamacpp runner)
- [x] `OLLAMA_MAX_LOADED_MODELS=1` set in the server environment; `ollama ps` shows one resident during a two-model session (2026-11-26: env read back "1"; after switching Flint to Qwen in one session, `ollama ps` showed Qwen only)
- [x] Toggle check: one prompt as `headroom/flint-opencode:latest` and the same as `ollama/flint-opencode:latest` in one session (2026-11-26, both answered)
- [x] During a `headroom/qwen-opencode:latest` session, `ollama ps` shows Qwen as the only resident model (2026-11-26: qwen-opencode:latest, 31 GB, 100% GPU, CONTEXT 131072)
- [x] flint-opencode rebuilt after the output-cap change; `ollama show flint-opencode --parameters` shows `num_predict 32768` (2026-11-26, built by the from-empty reinstall)
- [x] qwen-opencode verified: `ollama show qwen-opencode --parameters` shows `num_predict 8192` (2026-11-26)
- [x] Qwen4 opt-in install on the target hardware: `install --with-qwen4` pulled `qwen4` (36 GB on disk), built `qwen4-opencode`, doctor 14 PASS, 1 WARN (designed VRAM conflict), 0 FAIL (2026-12-19, Ollama 0.40.24)
- [x] Qwen4 direct agent session: `ollama/qwen4-opencode:latest` answered in OpenCode; `ollama ps` showed 22 GB resident, 100% GPU, CONTEXT 131072 (2026-12-19)
- [x] Qwen4 hello-agent green via the direct path, verified outside the agent; diff was the `mul` fix plus removal of the stale BUG comment (2026-12-19)
- [x] Qwen4 Headroom session: `headroom/qwen4-opencode:latest` answered exactly as asked through the standalone proxy; `ollama ps` showed 22 GB resident, 100% GPU, CONTEXT 131072 (2026-12-21)
- [x] Glimmer opt-in install on the target hardware: `install --with-glimmer` on Ollama 0.40.25 pulled `muse-glimmer-1.5`, built `glimmer-opencode`, doctor 14 PASS, 1 WARN (designed VRAM conflict), 0 FAIL, variant pin-verified at num_ctx 131072 (2026-12-21)
- [x] Glimmer direct and Headroom agent sessions (exact replies) and bench run at the 128K pin: median decode 15.4 tok/s, ps-reported resident 3.3 GB at 100% GPU, CONTEXT 131072 (2026-12-21; ComfyUI resident during bench)
- [ ] Glimmer hello-agent
- [x] Spark opt-in install on the target hardware: `install --with-spark` pulls `SparkLLM/Spark-X2.6-4B:q8_0`, builds `spark-opencode`, doctor green with the variant pin-verified at num_ctx 131072 (2026-12-21, doctor 14 PASS, 1 WARN, 0 FAIL)
- [x] Spark direct agent session (exact reply) and bench run at the 128K pin: median decode 28.2 tok/s, resident 5.5 GB at 100% GPU, CONTEXT 131072 (2026-12-21; ComfyUI resident during bench)
- [x] Spark Headroom session: `headroom/spark-opencode:latest` answered exactly as asked through the standalone proxy (twice); resident 5.5 GB, 100% GPU, CONTEXT 131072 (2026-12-21)
- [ ] Spark hello-agent and a tool-call check; watch for the reported thinking runaway

When a box gets checked, update the matching claim above with the date and the
machine.
