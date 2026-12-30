# Rill/4: Separating Delivery Information from ACK Timing in Multipath Transport over QUIC

Rill/4 is a reliable transport over multiple QUIC connections. The
[system design](manuscript/architecture.tex) describes how a session
can repair a symbol on a different connection. This package reconstructs
the protocol evaluation from recorded inputs.
No host login, live transfer or privileged operation is needed. Start
in the directory containing this file. Use Python 3.12 without optimization.
The checks use assertions.

## Read or reproduce

- [Article source](manuscript/main.tex) contains the complete paper with ten tables, nine vector figures and seven numbered equations. Section 2.1 compares related multipath and multi-layer feedback architectures. Section 5.1 compares path configurations. Sections 5.2–7.4 examine delivery evidence, timing and rate control. Section 8 evaluates receiver policies, the two-site route, a combined policy, 32 MiB transfers and competition with one incumbent CUBIC flow. Section 9 discusses generalizability and operational limits.
- [Interactive trace viewer](derived/trace-viewer.html) opens offline in a browser. Select a host, RTT pair, controller and round to inspect paired transfers.
- [Policy comparison](derived/controls-viewer.html) shows in-flight limits, pacing, actual writes, queues and ACKs. Select a single matched round to inspect the startup decision on each link, or the summary to compare cell medians. The menu includes the strict routing check and the two-site transfers.
- [Data dictionary](DATA.md) lists fields, timing boundaries and missing values.
- [Study decisions](experiments/followup.md) gives the inclusion history.
- [Study patch](experiments/controls.patch) shows the source changes behind the traces and receiver tests. The [build guide](experiments/README.md) explains how to reproduce the diff and binaries.

For an independent calculation with only the Python standard library, run

~~~sh
python3 -B quick_check.py
~~~

This checks all 53 inputs, then computes the key point estimates from
verified bytes, elapsed times and sender counters. To inspect the
deadline separately from the report field, compare Timer with Path.
For the additional effect of the field, compare Full with Timer.
The timing output splits each log ratio at the first byte (Eq. 5)
and compares 40/40 with 40/60 ms within each arm (Section 7.1).
The absolute comparisons give the medians in Figure 4a–b and Table 5.
The path-capacity check verifies the four-lane assignment and computes
paired effects from elapsed times using Equation (4).
The forward-drop check pools the counters in Figure 4c and reports the
post hoc 40/80 ms groups in Section 6.3.
The startup blocks recompute the effect of bypassing one startup rate
multiplier and count the transfers in which both groups used it.
The final blocks use the recorded byte counts and durations to recompute
the Return 20 contrasts, the three factors in the RTT comparison, the
strict return-queue test and the gated scheduler estimates.
They also reconstruct the WAN state counts, the final useful write
at 40/240 ms, return traffic, second-half rates and sharing indices.
Read the absolute rates separately because the timing and path-count studies
used different binaries, schedules and round counts.

For the full reconstruction, use an environment with the packages pinned
in [requirements.txt](requirements.txt). Installing them may require access
to a package index. The analysis itself operates offline.

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B analysis/reproduce.py --check-only
.venv/bin/python -B analysis/reproduce.py
~~~

The second analysis invocation regenerates the CSV files in
[derived](derived), the numerical TeX rows in manuscript/auto and the
plots in manuscript/figures. Figures 1 and 2 are protocol diagrams drawn from code.
Only the files in this package are required for the calculations.
Neither the input checks nor the reconstruction contact a test host.

The article has a single TeX entry point. Only the numerical rows used
in the paper enter the source archive. The complete offline analysis
also retains intermediate results in manuscript/auto.
The TeX installation needs the packages in [style.tex](manuscript/style.tex).
Tectonic requires an available package bundle or a populated cache.

~~~sh
cd manuscript
tectonic main.tex
~~~

## Expected data and principal results

| Evidence | Records | Where to inspect |
|---|---:|---|
| Controlled series | 8,494 attempts on three machines | [Inventory](derived/lab-inventory.csv) and [two failures](derived/lab-incomplete.csv) |
| Cross-site series | 279 verified downloads and one setup failure in 280 attempts | [Cross-site records](data/controls/routewan.records.jsonl.gz), [route checks](derived/site-windows.csv) and [two-site sender curves](manuscript/figures/field.pdf) |
| Calibration | 48 runs per host | [Guest](derived/calibration-cells.csv) and [remote](derived/calremote-cells.csv) |
| Path capacity | Four connections, 20 paired rounds per condition. A+B versus A gave +82.32% in Equal and +0.29% in Shared. | [Table 5](manuscript/auto/transport-rates.tex) and [paired changes](derived/controls-paired.csv) |
| First retirement | 159,021 same-record matches among 159,994 session releases. The 973 candidates comprise 886 matches in other records and 87 unmatched entries. | [Attribution](derived/primary-attribution.csv) |
| Paired deadline effect | +10.21% remote and +4.45% guest at 40/40 ms | [All contrasts](derived/timing-effects.csv) and [host comparison](derived/between-experiments.csv) |
| Elapsed time at 40/40 ms | Remote Path minus Timer averaged −0.05 ms to the first byte and +83.58 ms thereafter | [Phase and event counts](derived/phase-accounting.csv) |
| Change from 40/40 to 40/60 ms | Remote Path +12.08%, Timer +0.64% | [Post hoc comparisons](derived/profile-shifts.csv) |
| Startup intervention | With the multiplier retained and omitted, the remote Timer/Path changes were +11.76% and +2.39% at 40/40 ms | [Controller test](derived/trace-effects.csv) and [Table 7](manuscript/auto/startup.tex) |
| Path trough | Remote Path gained 11.10% from 40/40 to 40/60 ms under normal control and 0.76% when bypassing the multiplier | [Post hoc contrasts](derived/trace-effects.csv) |
| Routing and buffer controls | At a fixed 160 frames and ACKs pinned to A, Path gained 11.00% at 40/60 ms. Restoring routing choice changed this ratio by −0.47%. Adding 20 frames gave +1.79%. | [Route controls](manuscript/auto/route.tex) and [exit decisions](derived/controls-exits.csv) |
| Return 20 replication | No stable opposing pair of effects. Timer alone increased offered return bytes by 12.46% on the guest and 12.52% on the Arm server. | [All nine contrasts](manuscript/auto/loss.tex) and [rounds](derived/return-rounds.csv) |
| Receiver changes | The three gates jointly reduced equal-delay goodput by 10.32% on the Arm server. | [Scheduler comparisons](manuscript/auto/gates.tex) and [curves](manuscript/figures/gates.pdf) |
| Larger RTT difference | −2.37% remote and −2.00% guest at 40/240 ms. In 16 fresh pairs, Timer shifted 36.31 first symbol receipts to B on average. | [Paired changes](manuscript/auto/paired-hosts.tex) and [copy matching](derived/exit-trials.csv) |
| Revised policy | At 40/40 and 40/240 ms, Piggy+Omit cut offered return bytes by 15.37% and 15.14% relative to Full. | [Paired estimates and sensitivity](derived/exit-contrasts.csv) |
| 32 MiB local transfers | Both groups exited before 16 MiB in 60 of 60. At 40/40 and 230/230 ms the combined policy saved 14.54% and 15.24% of return bytes. | [Figure 9](manuscript/figures/rates.pdf) and [cell statistics](derived/exit-summary.csv) |
| Competition | Median incumbent share was 28.90% against Piggy+Omit, 55.95% with the explicit 12 Mbit/s budget and 69.95% against CUBIC. All ten rounds contained a poll flag. | [Receiver measurements](derived/exit-trials.csv) and [the design](experiments/extension_design.json) |
| Absolute goodput at 40/40 ms | Full medians of 41.83 and 39.37 Mbit/s on the remote host and guest | [Timing figure](manuscript/figures/timing.pdf) and [arm summaries](derived/lab-cells.csv) |
| Transport controls | 20 rounds per setting, 18 completed single-path CUBIC transfers in Burst | [Absolute rates](manuscript/auto/transport-rates.tex) and [paired changes](derived/controls-paired.csv) |

The [new controls](experiments/controls_design.json) use randomized
rounds distinct from the initial timing studies. The original guest's
six-arm Return 20 repeat gave +0.02% for Ignore/Path and −0.90% for
Full/Ignore. The initial opposing estimates were sensitive to the
presence of five blocks with an outer poll delay. See the
[matched comparisons](derived/controls-effects.csv) and
[observer sensitivity](derived/return-sensitivity.csv). A second client-only
experiment redirected all remaining return frames to queue A. Both
sender groups cut their rates on startup exit in eight of eight Path
transfers at equal RTTs, compared with zero of eight Timer transfers.

Use [controls-trials.csv](derived/controls-trials.csv) for per-trial
measurements and [controls-cells.csv](derived/controls-cells.csv) for
medians, gate counters and pooled drop rates. See the
[packet export](analysis/export_events.py) for separate CSV files of
individual ACK submissions, per-lane limits, pacing targets, actual
writes and queue observations. The two-site measurements add controlled
impairments to a native route with median echo RTTs of 180.7 and 184.7 ms.
Both groups stayed in startup in 274 of 279 verified transfers. No
startup exit used the multiplier. The [controller decisions](derived/controls-exits.csv)
allow a separate check for each group.

The deadline contrast includes the receiver's session snapshot update.
The first-byte split and the 40/60 comparison reuse the recorded trials.
The [analysis](analysis/baseline.py) calculates pointwise Student limits
for these post hoc estimates. The [controller follow-up](experiments/trace_design.json)
uses a fresh randomized sample. See [ACK writes](derived/trace-ack-writes.csv),
[controller exits](derived/trace-exits.csv), [time series](derived/trace-timeseries.csv)
and [full trial summaries](derived/trace-trials.csv). The three raw logs
for each host are in [data/trace](data/trace). The [data dictionary](DATA.md)
specifies the clock origin, UDP submission boundary and queue sampling.
The matched records bound how often a session ACK could have supplied
earlier evidence in the observed execution. The experiment measures
goodput and return traffic separately from this count.

The [final guest series](data/extension) include three prespecified
schedules and separate pilot files for nine checks. They use the same
pinned transport code with [size and event instrumentation](experiments/extension_build.py).
In the new records, cap denotes Piggy+Omit and fullcap denotes Full
with the same modified exit. The [WAN coverage](derived/wan-startup.csv)
and the high-delay guest emulation have different clocks and conditions.

The [measurement code](experiments/README.md) includes the pinned build
recipe, schedule generators and instrumented endpoint. The release source
is an external dependency only for rebuilding the endpoints. Raw records,
analysis code and the typesetting source suffice to check the paper.
The [byline](manuscript/byline.tex) supplies the ordered names,
affiliations, postal codes, email addresses and journal statements
for the article and submission metadata. Qicheng Xu is the
corresponding author. The complete public artifact is hosted at
https://github.com/Chuyuuuu/Rill4-artifact.
