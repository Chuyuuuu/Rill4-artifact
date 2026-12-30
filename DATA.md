# Measurement data and interpretation

Every rate in Mbit/s uses 1,000,000 bits per second. KiB, MiB and GiB
are powers of 1,024. UTC timestamps identify when an observation was
made. Use each local elapsed clock for durations. No attempt was made
to infer a one-way network delay from two host wall clocks.

## Files and identifiers

| Path inside data/ | Unit of observation | Key within a file |
|---|---|---|
| builds.json | Source revisions, build programs and executable digests | Variant and architecture |
| checksums.sha256 | Input integrity | Relative path from data/ |
| lab/calibration.jsonl.gz, lab/calremote.jsonl.gz | Four low-load repetitions of each controlled condition | block, profile |
| lab/*.jsonl.gz except calibrations | One scheduled trial per line | block, profile, arm |
| clock/*.jsonl.gz | One outer observation interval per guest trial | ordinal, starting at one |
| trace/build.json | Follow-up executable, sources, schedule and driver digests | File or architecture |
| trace/*.records.jsonl.gz | One controller trial, including reference runs | block, profile, condition, arm |
| trace/*.events.jsonl.gz | One pair of endpoint logs and one bridge log per traced trial | block, profile, condition, arm |
| trace/*.clock.jsonl.gz | Outer monitor on both hosts, including references | ordinal, starting at one |
| controls/build.json | Source, loader, test recipe and executable digests | File or architecture |
| controls/*.records.jsonl.gz | One additional assigned transfer | experiment, block, profile, arm, condition |
| controls/*.events.jsonl.gz | Controller and queue traces on a single machine | Same order and assignment as records |
| controls/*.clock.jsonl.gz | Poll observer on each of the three controlled machines | ordinal, starting at one |
| controls/routewan.c.jsonl.gz, controls/routewan.s.jsonl.gz | Client plus bridge, or server, on different machines | id, checked against the per-endpoint digest |
| controls/routewan.windows.jsonl.gz | Anonymous route check, counters and collection interval | part |
| extension/build.json | Build, program and assignment digests for the final guest series | File or architecture |
| extension/*.records.jsonl.gz | One assignment with application counters and sampled link totals | experiment, block, profile, arm |
| extension/*.events.jsonl.gz | Endpoint events, or just identifiers for the TCP comparison, with sampled queues for detailed runs | Same key and order as records |
| extension/*.clock.jsonl.gz | Outer poll monitor, including setup and settling | ordinal starting at one |

A file ending in .jsonl.gz is gzip-compressed UTF-8 JSON, one logical
record per line. A JSON object can contain nested arrays. Read the follow-up events one line at a time. The offline analysis
streams them, retaining the reduced measurements.
All reproducibility checks use Python assertions. Launch without -O.

The original six series have two calibration series and four guest timing logs.
The two additional controller series have their own outer monitors. Identifiers are local to each experiment. In
the link configuration, A and B denote the two emulated paths.

## Completeness and missing values

* **Attempted** means there is a measurement record. A new process
  or controller failure before an observation is available is described
  in the design record. It cannot supply a rate.
* **ok** describes completion of the recorded unit. The primary application
  requires the requested byte count and digest. Setup, application and
  controller failures have different implications. Preserve stage, reason
  and detail where present.
* **Conditional rates** use verified objects. Paired estimates need both
  objects. The separate deadline sensitivities use requested bits divided
  by the specified limit for an unavailable or failed object. These are
  counterfactual penalties and are never labeled as measured goodput.
* Empty CSV cells and null JSON values denote unavailable or undefined
  quantities. Zero is a valid count. An absent counter in a comparison
  transport is not evidence of zero events.

The controlled runs include two failed HTTP/3 attempts. The two-site
series has one setup failure in [controls-trials](derived/controls-trials.csv)
in round six. Only three of the four active lanes were established. The
row has no goodput or imputed value. Seven rounds enter all 42 two-site
routing comparisons. Eight remain for the nine Return 20 and ten scheduler
contrasts. Cell medians use all verified transfers in each cell. The
viewer explicitly reports the number of available pairs for the selected
arms, which can exceed the number in a complete comparison family.

## Reading a laboratory record

The fields experiment, profile, block, arm, seed, rate, queue, initial,
ceiling, size, streams, lanes and timeout specify the assignment where
applicable. A block is a randomized round across conditions. The
consecutive same-profile trials within that round form a matched set.
The array limits gives queue sizes in frames. Active-lane counts,
negotiated fast data paths and multipath QUIC path
validation are implementation-specific setup checks.

* **elapsed_us** is the application timer, excluding setup. In the
  HTTP/3 demonstration it runs from release of a request to the observed
  stream-completion event. The driver then verifies the downloaded file.
  Other application transfers include the digest test in the timer.
* **bytes** is verified application payload for a completed transfer.
  Compute mbps as eight times bytes divided by elapsed_us. A concurrent
  group has one common completion time and four component objects.
  Its first_us is the latest stream's first byte.
* **s** and **c** refer to server and client. Counters are differences
  across the accounting interval except for gauges such as peak_oo,
  the active-lane counts and the number of execution threads available
  to Go. A peak is a process high-water mark.
* **net** contains fwd0 and rev0 for the first bridge link and, when
  independent, fwd1 and rev1 for the second. Offered link bytes and
  attempts come from the classifier before shaping. Bytes, packets,
  drops and the final queue length come from the queue. Use the raw
  classifier and queue fields separately. They are not simultaneous.
  The separate counter audit reports discrepancies and nonempty tails.

## Transport design and inputs

Figures 1 and 2 use schematic identifiers and times. Neither contributes
to a measured sample. Equation (1) describes the scheduling decisions in
[pickStreamPath and pickRepairPath](https://github.com/Chuyuuuu/Rill4/blob/6bcbd87d38aa496b11bf6673c4e7c889870e4af5/internal/rill/path_fabric.go#L626-L690).
The active IPv4 and IPv6 lane counts in the Rill/4 path comparison are
(4, 0), (0, 4), (2, 2) and (2, 2) for a, b, full and std. Only std uses
the ordinary DATAGRAM interface. The [paired results](derived/controls-paired.csv)
use full/a for a second path and full/std for the interface comparison.
Filter on series pico and metric goodput. Each point estimate uses
completed pairs. The low and high fields are pointwise bootstrap limits.

## Positive evidence and receiver behavior

| Endpoint field | Observation |
|---|---|
| sources | Symbols registered at the sender during the interval |
| reports | Session acknowledgments dispatched, including those ignored |
| retired | Live entries released when applying session acknowledgments |
| bits | Subset released in the selective bitmap step |
| same | First matching positive lane evidence in the same parsed record |
| other | First such match in another record |
| earlier | Different-record match with an earlier receive timestamp |
| gt1, gt10, gt40 | Different-record matches over 1, 10, 40 ms later, nested |
| cancel | Pending repairs removed during application of a session report |
| retry, cross | Prepared retransmissions, and the subset changing lane |
| dup | Receiver symbol rejections including duplicate and window checks |
| race | Speculative copies, disabled in the test configuration |
| cpu_us | Process user and system CPU time in microseconds |
| formed_paths, formed_path_bytes | Lane reports formed and their encoded sizes |
| formed_syms, formed_sym_bytes | Session snapshots formed and the bytes occupying the slot |
| lane_due, session_due | Checks that returned due through a lane or through the session deadline |

Table 1 separates normal sender processing (S1–S3) from measurement
(M1–M3). The [build script](experiments/build.py) assigns a number
to the parsed record before dispatch. Just before a session ACK frees
a live symbol, [niRetireLocked](experiments/endpoint.go.in) saves its
full ID, record number and receive time in a shadow ring. The lane
handler reads symbol IDs from retained sent-packet metadata even after
a repair entry is gone. In the lane feedback loop, niMatchLocked runs
before the live-entry check. The first matching ID increments same or
other and clears the mark. Records with equal timestamps remain distinct.
The primary data retain aggregate counters per transfer.

In Eq. (2), S, R, C and D correspond to sources, retired, same and
other. E denotes the unknown number of session retirements with a
strict lead over lane evidence at record granularity. There is no
counter for E. The denominator for credited_pct is sources. The
denominator for overlap_pct is retired. The upper bound candidates_per_k uses
1,000 times (retired minus same) divided by sources. Other and unmatched
counts partition this bound. These are counts of positive evidence in
the observed trace. Removing a field changes traffic and subsequent
receiver events, so the bound is not a prediction of a throughput effect.
The intervals in primary-attribution.csv resample rounds and recompute
ratios of pooled counts.

A receiver snapshot need not place a field on the wire. The advance
in Eq. (3) is an idealized scheduling difference for a fixed batch.
The session_due counter can rise several times before one transmission.
It cannot identify individual release times. A formed record may be lost,
and slot bytes exclude other feedback and outer headers.

## Derived tables and uncertainty

- [Figure 4c](derived/timing-diagnostics.csv) uses the remote timing
  series. For each arm and RTT pair, sum drops and attempts separately
  across fwd0 and fwd1 and all 48 rounds. Divide total drops by total
  attempts. In the post hoc 40/80 ms check, take full and timer trials
  with profile b80 from [timing](data/lab/timing.jsonl.gz). Compute
  Mbit/s as 8 times bytes divided by elapsed_us. No observation lies
  between 39.3 and 40.1. For each arm, count rates below and above this
  gap and average fwd0 drops separately in each group. These descriptive
  groups leave every paired estimate unchanged. See [quick_check.py](quick_check.py).
- [Return-loss output](manuscript/auto/loss.tex) uses the loss family
  in [controls-effects.csv](derived/controls-effects.csv). Its goodput
  columns give the estimate, sim_lo and sim_hi. The last column gives
  the remote return-byte estimate. The guest and remote host each
  supplied 32 rounds and the two-site study supplied eight.
- [Arm summaries](derived/lab-cells.csv) use the joint key experiment,
  profile and arm. Figure 4a–b uses timing and timingrep with path, timer
  and full. Each marker is median_mbps. The vertical bar runs from
  q25_mbps to q75_mbps. The completion and first-byte medians are
  median_ms and median_first_ms. These are within-arm summaries.
- [Table 4](manuscript/auto/transport-rates.tex) uses the pico series
  only. Its eight columns correspond to a, b, full, std, sp, mp, spc
  and mpc. The four Rill arms retain four lanes. For HTTP/3, sp and
  spc use A alone, while mp and mpc use both paths. The c suffix denotes
  CUBIC. Every cell reports median_mbps for completed trials. The star
  marks the cell with two failures. The two timer boundaries are
  described above. Equation (4) uses paired log ratios within a
  transport, so separate arm medians need not reproduce that estimate.
- [RTT comparison](manuscript/auto/profile-shifts.tex) uses four arms from the
  [profile comparison](derived/profile-shifts.csv). Within each host
  and round, compare B at 60 ms with B at 40 ms. The two settings used
  different seeds. Columns gm_40 and gm_60 give geometric mean Mbit/s.
  The mean column reports 100 times the geometric mean ratio minus 100.
  Positive counts rounds with a strictly higher numerator. The path/timer
  row divides the Path growth factor by the Timer growth factor, which
  equals the Timer/Path ratio at 40 ms divided by its value at 60 ms.
  For each arm, return_a_pct pools rev0 attempts over attempts on both
  return queues. Forward_b_pct uses offered fwd1 bytes over offered bytes
  on both forward queues. These counters include control traffic. The
  fixed 60 ms allowance plus propagation gives limits of 160 and 180
  frames per direction on B in these two settings.
- [Time and count differences](derived/phase-accounting.csv) compare
  Path and Timer in the same round and setting. Time saved is Path
  minus Timer. Remaining time runs from the first byte to the end
  of the application timer. The log terms in Eq. (5) use the same
  weight for both parts of each pair. Their means add to the mean
  log goodput ratio. Exponentiate the sum before calculating percent
  gain. The counts use Timer minus Path. Due checks combine the two
  mutually exclusive reasons for a positive check. They may repeat
  without sending. Lane reports count formations at the client.
  Return frames count offered frames over both links.
  Both post hoc files use pointwise 95% Student intervals over rounds
  with n−1 degrees of freedom. The profile comparison transforms limits
  from log ratios. The time and count file uses the metric's own units.
- [Across-study sensitivity](derived/matched-sensitivity.csv) uses
  scope equal for Section 5.4. The vs_primary columns compare the ratio
  within an extension with that of the primary study using independent
  round resampling. Neither extension contains the Timer arm.

- [Primary relative effects](derived/primary-relative.csv) use paired
  log ratios. The pooled estimate gives each condition equal weight.
  Adjacent rows resample nonoverlapping groups of two or four rounds.
  [Absolute effects](derived/primary-absolute.csv) keep the units of the metric.
- [Timing effects](derived/timing-effects.csv) label each metric as a
  percent or an absolute difference. A positive ratio favors the numerator
  for goodput and denotes higher cost for bytes. Columns low and high use
  20,000 seeded percentile draws of complete rounds. For the two selected
  timing comparisons at equal delays use adjusted_low and adjusted_high,
  paired Student limits with a Bonferroni family of two. The analogous
  primary condition plots use a family of twelve. With a family of one,
  these latter columns are ordinary Student limits.
- [Between-host comparisons](derived/between-experiments.csv) resample
  the two experiments independently. [Scheduler checks](derived/scheduler-effects.csv)
  remove a matched block if any arm incurred at least 50 ms excess wait.
  The primary results retain all observations. The observer consumes
  progress lines asynchronously and its intervals include setup.
- [HTTP/3 controls](derived/controls-paired.csv) list completed pairs
  and a separate deadline sensitivity. The two incomplete single-path
  CUBIC requests under burst loss are retained. In the deadline sensitivity
  their assigned rate is computed from 45 seconds and the requested size.
- [Control and measurement code](experiments/README.md) documents build
  dependencies. The [scope record](experiments/followup.md) records
  how interruptions and exclusions affected the controlled experiments.

## Reading an ACK and controller trace

In the [follow-up](experiments/trace_design.json), normal retains the
ordinary controller, omit bypasses only its rising-queue multiplication
when leaving startup and reference uses the original timing binary.
The identifier includes condition. A reference trial has no event line.
Pair all arms within host, profile and block. Profiles even and b60 use
40/40 ms and 40/60 ms. The rows in [trace-trials.csv](derived/trace-trials.csv)
link to [trace-exits.csv](derived/trace-exits.csv) by this key. Group 1
is IPv4 on A and group 2 is IPv6 on B. The sender is s and the requesting
receiver is c. Each line has a separate q array for the bridge.
SHA-256 in trace_sha256 covers the complete uncompressed event line.

### Time and counter boundaries

Time zero is the client timer just before opening the stream. Event
timestamps are signed nanoseconds on the shared Linux monotonic clock.
A negative value precedes the request. A null deadline means no pending
deadline. The clock mapping uses the narrowest of 64 bracketing reads
at initialization. span_ns and end_span_ns are the bracket widths.
drift_ns checks the initial mapping against a second calibration at
export. Events are written into bounded memory and exported after
settlement. count must equal the number of complete slots.

An endpoint event starts with its numeric code and timestamp. A shared
loop timestamp is a scheduling decision, not a socket timestamp. The
remaining values in each row appear in this order. Flags are 0 or 1.

| Code | Fields after the timestamp |
|---|---|
| 0 | Request timer origin, client only |
| 1 | IPv6 flag, lane ID, first packet number, requested and accepted datagram counts, accepted UDP payload bytes, requested tracked bytes, UDP write entry and return times, kind (0 single record, 1 ordinary batch, 2 repair batch), error flag |
| 2 | Lane reported, largest packet number, pending count, time the first packet made that lane dirty |
| 3 | Due reason (1 lane, 2 session only), loss-sensitive mode, lane deadline seen in that scan |
| 4 | Receiving lane, packet number, number of lane ACK frames in the received record, IPv6 flag |
| 5 | One sender group update, detailed below |
| 6 | Sending lane, packet number, symbol ID, wire length, stream bytes, repair ID at batch preparation |
| 7 | Received symbol ID, contiguous prefix and highest observed ID after accepting it |
| 8 | Next send time if known, held flag, waiting-for-capacity flag |
| 9 | Session trigger type (1 closed reported gap, 2 open gap) |
| 10 | Group, early-exit rejection code, rate just before multiplication or zero, sample packet count, count sharing a submission time with the previous decision |
| 11 | Group, valid delivery point flag, previous and current wire rates, previous and current good rates, current uncertainty, loss fraction and loss threshold. The last three values are multiplied by a billion. |

For code 5, positions 2 through 31, counting from zero, are group,
old and new states (0 startup, 1 drain, 2 probe), old and new rates,
old and new startup credits, horizon, old and new round IDs, delivered
and dropped bytes, transmission span, ACK span, interrupted and
application-limited flags, previous and current queue estimates,
base RTT, wire rate, delivery rate, budget, decision, rising, standing
and new-peak flags, aggregate in-flight limit and bytes in flight,
cruise rate and the timestamp at the end of the update. Rates here
and in codes 10 and 11 are integer bytes per second. Durations are
nanoseconds. A current queue of −1,000,000,000 is the sentinel for a
decision that did not compute the queue. The event timestamp is the
controller input time. The final timestamp is the observation after
the update.

[trace_build.py](experiments/trace_build.py) tags the executed branches.
Code 5 decision 2 is the loss-based early exit. Decision 11 is the
standing-queue drain branch. Only a transition from state 0 to 1 with
this branch, a rising estimate and positive base RTT qualifies for the
multiplier. The audit checks the old cap, multiplier and recorded result
to rounding precision, including in omit. Other decisions include 1
(short overload), 3 (incremental credit), 4–7 (round checks), 8 (no
switch arm) and 10–18 in the source order of the control switch.
In code 10, rejection 33 means the wire-rate test passed but the
loss rise fell short. Rejection 34 means both tests failed. A group
with no valid sample for the gate has a missing loss margin.

Each q sample gives start and end times of one read-only RTM_GETQDISC
dump, then five values for each of fwd0, fwd1, rev0 and rev1. The
values are dequeued bytes, dequeued packets, drops, resident packets and
backlog bytes. The forward direction carries the download. Counters
include all traffic on the synthetic link. Occupancy includes packets
in simulated transit. The sample time is the midpoint of the dump.
The requested period is 2 ms. Late samples are retained and missed
instants are skipped. The maximum separation per trial is available
in max_sample_gap_ms. The slower tc snapshots have separate boundaries,
so their totals can differ slightly. max_packet_boundary_diff records
the largest absolute difference in packet totals across the four devices.

### Reconstructing the new results

- [ACK writes](derived/trace-ack-writes.csv) links pending reports to the
  next write from the same sender-loop iteration and verifies the peer's
  exact lane ID, packet number, address family and report count. This
  excludes independent control traffic before the ACK in that iteration.
  Only writes completed within the request are included. The peer can
  receive them during settlement. tx_lo_ns and tx_ns bracket the
  successful UDP submission. rx_ns is peer processing time. trigger 0
  means no due check for that batch. The gap code is defined above.
  age_ns measures time from the oldest pending lane packet. Only
  session-only triggers with a pending lane deadline can have a slack_ns
  value. A positive value means submission finished before this observed
  deadline. It cannot establish what a different run would have sent.
- [Trial summaries](derived/trace-summary.csv) give medians across
  transfers unless a count or quantile is specified. lead_ms first
  takes the median of positive slack within a transfer. factors_2 counts
  transfers where both groups reached the branch, whether applied
  (normal) or bypassed (omit). exit_factors in the trial file is the
  group count. The scaled and early group summaries describe the
  rising-queue and early loss exits, respectively. The standalone count
  covers writes carrying lane ACKs outside data batches. standalone_A
  counts those sent on A. return_switches counts successive changes
  of IP family in these submissions. They do not treat
  groups as independent trials. The time difference for two affected
  groups uses the absolute difference between controller input times.
- [Time series](derived/trace-timeseries.csv) use 20 ms bins through
  700 ms. Counts and summed targets are sampled at bin ends. Each
  successfully submitted batch contributes all accepted UDP payload
  bytes at write return, including control and repair traffic. Queue
  occupancy is the time average of the two paths with linear interpolation.
  The forward rate in Table 6 sums both paths over (400, 600] ms.
- [Contrasts](derived/trace-effects.csv) resample whole matched rounds
  for pointwise percentile limits. For each host and RTT pair, the
  interaction is the mean log Timer/Path ratio under normal control
  minus that under omit. Exponentiate, subtract one and multiply by 100.
  adjusted_low and adjusted_high for interaction use paired Student
  limits with Bonferroni correction across the four contrasts. The
  observer check compares normal and reference on the common eight
  rounds. The post hoc interaction_unflagged sensitivity check drops a
  four-transfer set in a host, round and RTT pair if any traced member's
  maximum excess poll wait reaches 50 ms. This wait includes setup and
  trace export. The analysis includes all eligible sets in the planned
  estimates. No original timing trial enters this follow-up.

- In the same contrasts file, b60_over_even compares 40/60 to 40/40
  within an ACK policy. The post hoc contrast divides the normal
  growth factor by the omit growth factor. The intervals are pointwise
  paired percentile intervals.
- [Trace viewer](derived/trace-viewer.html) works offline and displays
  each matched round rather than combining hosts. Timestamps are rounded
  to microseconds for display. The last UDP bar uses the duration left
  in that bin. A broken line marks a queue sample gap over 8 ms. The
  input logs retain nanoseconds and the full interval through settlement.

## Return routing, evidence and scheduler controls

The assignments and family definitions are in
[controls_design.json](experiments/controls_design.json).
[Trial-level estimates](derived/controls-trials.csv),
[controller exits](derived/controls-exits.csv),
[cell summaries](derived/controls-cells.csv),
[paired contrasts](derived/controls-effects.csv) and
[curves](derived/controls-curves.csv) are generated from the original
logs by [factor_records.py](analysis/factor_records.py) and
[factor_results.py](analysis/factor_results.py).

The host field distinguishes the original guest (returnguest), the
Arm server in isolated namespaces (factorremote), the client machine in
isolated namespaces (strictclient) and the two-site transfers (routewan).
There is one 4 MiB object per row. A condition fixes the arm, receiver
policy and bidirectional B limit. A has a 160-frame limit in each direction.
The recorded queue field of 60 is the legacy default in milliseconds.
The limits array gives the verified actual limits in order forward A,
forward B, reverse A and reverse B. A seed identifies a randomized block.
Linux 5.10 does not accept a seed for the loss process. For these runs
use measured queue counters and pairing by round.

- auto uses the release's standalone ACK ranking. pin restricts the choice
  to active IPv4 lanes. It leaves other packets free to use B. The raw
  strictclient conditions separate and merged both use pin. In the latter
  the B egress classifier redirects every reverse frame to the A queue.
  In derived files they appear as pin and merged. A common pre-bridge delay
  of 0 or 10 ms preserves the B-direction propagation increment in both
  cases. prequeue_drops must be zero. rev_B_input counts the frames reaching
  the B classifier. For merged, rev_B_sent must be zero and the A queue
  includes the redirected frames. The return totals do not add them twice.
- slack limits cross-lane flushing on session-only writes. loss gates
  standalone session deadlines using transmitter loss samples or gap age.
  hold retains a previously successful measured lane within score and RTT
  margins. joint enables all three in Full. The sender never receives a
  policy flag, queue assignment, expected loss fraction or profile.
- gate_skip and gate_pass count individual pending lanes considered on
  session-only writes. gate_block, gate_loss and gate_age count deadline
  evaluations, including repeated evaluations. gate_pick counts attempts
  to select a standalone route. gate_none is a failed selection. gate_pin
  counts forced A selections. gate_hold counts decisions where hysteresis
  changes the lane that the ordinary ranking would have selected. Successful
  writes are observed separately. These counters span the stats interval,
  including settlement, and are not counts of unique positive evidence.

### Additional event codes and exported tables

The controls build keeps the startup trace codes except 6, 7 and 8.
It records up to 32,768 events per endpoint. No observation may exceed
this bound. A number in family is 0 for A (IPv4) and 1 for B (IPv6).

| Code | Fields after the code, in order |
|---|---|
| 12 | Sender decision time, group, lane, family, in-flight limit and actual bytes, effective pacing in bytes/s, smoothed RTT, minimum RTT, effective queue delay, fast loss and smoothed loss times a billion, controller state, sample time after allocation |
| 13 | Scheduler time, lane, family, session-only flag, shortened-deadline flag for a successful standalone ACK write |
| 14 | Arrival of a session report, lane, packet number, family |
| 15 | Assembly time, bytes reserved for the session field or placeholder, standalone flag. Timer records zero and may suppress an empty write |

The window in code 12 is PathCC.InflightCap. The fast sender in
internal/rill/session.go checks this value and NextSend before extending
a batch. The rillQuicCC bridge in internal/rill/std_quic.go returns a
constant 64 MiB from GetCongestionWindow and allows pacing to be
controlled by Rill. Code 12 records the dynamic limit that gates the
experiment's traffic. It does not estimate an independent QUIC window.

All event times and delay fields above use nanoseconds. The packet table
joins lane snapshots and field assembly to a successful UDP submission
in the same scheduling pass. A receiver record matches only by lane,
packet number and report count. A blank peer_ns is an unmatched return
record. Drops, reordered packets and the end of observation can all
prevent a match. No one-way delay is inferred for a two-site transfer.
The all columns include the entire available trace. ack_writes and
ack_peer select write completion within the measured download. A
subsequent peer observation can occur in the settlement period.
piggy_B counts ACK-bearing submissions on B that were not standalone.

For the isolated experiments, zero is the receiver's application request.
The two-site client and bridge share this origin. The two-site sender uses
its first successful submission of at least 1,000 bytes as its own origin,
at entry to the write call. A sender row may therefore have a negative time.
Use a packet identifier, never a wall-clock offset, to link hosts. The
sender's per-lane limit is the Rill overlay allowance, not a kernel TCP
window. For each family the last sample for each active group is held
until its next controller update. The cap and pacing curves start only
after both groups have reported. Median and quartiles are taken across
transfers at each 20 ms boundary. The raw event logs retain the original
time resolution. The aggregate two-site curves are limited to 2 seconds.

To create separate compressed CSV files for ACK writes, lane observations,
sender submissions and all four queue counters, choose an unused output
directory and run the following command from the artifact root.

~~~sh
python3 -B analysis/export_events.py --out events --include-queues
~~~

The optional --series, --profile and --round arguments restrict output.
Queue times enclose one netlink read. Its columns end in bytes, packets,
drops, qlen (resident frames) or backlog (resident bytes).

### Two-site collection

[Site windows](derived/site-windows.csv) identifies each segment of the
fixed order and the number of attempts, verified objects and observed
startup decisions. part and trial_id in controls-trials link back to the
two site logs. Each segment began with 12 random 64-byte UDP echo
requests per family, sent on unshaped native sockets, with one request
outstanding per family. A reply was recorded only when its payload
matched within the 1.8 s receive timeout. A missing reply cannot locate
the loss or establish the native route's packet loss probability.
These checks are separate from the download trials.

For each family the window's in and out bytes are server endpoint counter
differences between the pre-transfer snapshot (after the route probes)
and end of segment. They include setup and settlement. The client-side
bridge counters define the return-byte comparisons. shape_wait_ms reports
the median time between session establishment and applying the loss
profile. adapter_cpu_pct is the within-window median of client adapter
process CPU time divided by monotonic elapsed time during each operation,
as a percentage of one core. It excludes the separate Rill endpoint
and queue sampler. ack_all and ack_matched use the complete endpoint
logs including settlement. Unmatched records can reflect drops or
measurement boundaries. No sender processing timestamp is subtracted
from a receiver timestamp.

The [two-site sender series](derived/site-sender.csv) uses complete
rounds in the route family for data keys a and b and the scheduler family
for keys c and d. Figure 8 displays keys c and d as panels (a) and (b).
The two route series and the flight limits remain in the CSV. At each
100 ms boundary, sum the latest reported lane allocations over the two
families, then take the median and quartiles over transfers. Until both
families have reported in every included trial the value is missing.
For the actual UDP rate, average the five consecutive 20 ms bins within
each transfer before taking quantiles. The plot uses the first 1.2 s
from the first large write on the sender, separately from the request
clock. It depicts controller targets and UDP submissions. Application
goodput uses the complete request and object verification on the client.

### Reading the exit decisions

The controls-exits table contains two rows per verified download, keyed
by the trial columns and family. Decision 2 means an early exit on loss,
11 a standing-queue drain and 12 a drain with excess loss and no new
delivery peak, triggered by a stall, worsening loss or a rising queue.
We check the exact multiplier for each scaled transition. The signed
loss_gate_max_pp is the maximum of the differences between the observed
loss fraction and its threshold in percentage points across valid checks
up to the exit. Zero or less fails the strict inequality. An empty
value means that no valid comparison was available.

The first startup exit is the first code 5 transition from state zero to
another state. A branch of −1 reports no such transition. startup_only
requires every observed decision to have both states equal to zero in
that group. In controls-trials this flag requires both groups. In the
controlled series the search ends at object completion. The descriptive
two-site check uses all sender decisions from the first large write
through the end of the sender log, including settlement. No receiver
timestamp is used to truncate that log. A zero count of rate cuts alone
does not establish that a group stayed in startup.

### Intervals and comparisons

Each contrast uses paired log ratios. The 20,000 bootstrap draws select
whole rounds, with one index vector shared across all comparisons in a
family. lo and hi are pointwise percentile limits. sim_lo and sim_hi use
the 95th percentile of the largest absolute centered contrast divided by
the original paired standard error. Each host, outcome and question has
a separate family. Effect sizes and limits are transformed to percentages
with 100 times expm1. A difference in log ratios is a ratio of ratios.
The three factors in the delay decomposition multiply to the observed
ratio. Alternative orderings are available in the same file. No contrast
has the interpretation of an additive percentage-point contribution.

The post hoc [Return 20 sensitivity](derived/return-sensitivity.csv)
uses the unchanged 50 ms outer poll criterion. Its [round-level file](derived/return-rounds.csv)
keeps each original pair of log ratios and the flagged arms. It reports
the correlation induced in part by sharing the Ignore arm. All estimates
in the main comparison retain flagged rounds. The optional filtered
intervals use an independent 20,000-draw paired percentile bootstrap with
seed 723033.

## Detailed RTT reversal, revised exit, long flows and competition

[extension_design.json](experiments/extension_design.json) fixes the
assignment order by seed. The final guest series are split (16 rounds
of eight transfers), long (ten rounds of six) and share (ten rounds
of five). The pilot, checklong and checkshare files retain four, two
and three technical checks. They have separate identifiers and no weight
in any estimate. The column experiment in the inputs becomes series
in the final reductions. Join these files by series, block, profile and
arm. For the historical comparison, exit-trials also includes the 160
original 40/240 ms Path and Timer runs from timing and timingrep.
They remain counted once in [the inventory](derived/lab-inventory.csv).

* **even**, **b240** and **far** mean 40/40, 40/240 and 230/230 ms
  with 24 Mbit/s in each direction on each of two independent links.
  The per-direction queue limits in frames are 160/160, 160/360 and
  350/350. **common** uses one 160-frame queue in each direction
  shared by both families and the competing flow, 24 Mbit/s, 40 ms.
* **cap** in the raw data is Piggy+Omit in the article. Piggy removes
  the session-only write trigger and keeps snapshots on existing writes.
  Omit suppresses the extra rising-queue multiplier at the transition
  out of startup. All other drains, caps and early loss exits remain.
  **fullcap** is Full plus Omit. Both use the same 40 Mbit/s initial
  aggregate target and 250 Mbit/s ceiling as Full. Only **budget**
  changes these values, both to 12 Mbit/s, with Piggy+Omit still active.
  The TCP comparison opens one more Linux CUBIC connection.
* **return_bytes** adds the pre-queue offered byte counters on the
  reverse links, including headers and settlement. **return_departed**
  sums departing bytes instead. A few frames can straddle the two
  snapshots even with zero reverse drops. In share the network counters
  also cover the incumbent and its initial two seconds. They cannot
  identify per-flow traffic. We compute the sharing results from receiver
  bytes, independently of these network counters.

### Packet and controller traces

[exit-trials.csv](derived/exit-trials.csv) reports individual movements
and timings. For split at 40/240 ms, Path and Timer record the detailed
trace on a shared monotonic clock. Event 12 is an arriving reliable copy
at the client before duplicate suppression. Its six fields are code,
time in ns, family (0 or 1), lane number, lane packet number and symbol
ID. Join lane and packet number to event 6 for the stored symbol and to
the successful prefix of a UDP submission in event 1. Only source slots
with stream bytes contribute to the first-receipt accounting. A copy is
a first receipt when its symbol ID is first seen, regardless of copy
number. Duplicate receipts do not imply duplicate application delivery.

For family B, B_first_assigned counts source symbols initially sent
on B. B_from_other counts first arrivals on B of symbols initially sent
on A. Each transfer must satisfy B_useful = B_first_assigned +
B_from_other − A_from_other. For the final first receipt on B,
B_last_write_ms ends at the return of the UDP call that submitted that
copy. B_last_send_to_rx_ms runs from that return to receipt. B_tail_ms
runs from receipt to verified completion, whether or not A finished
earlier. These three durations add to elapsed_ms. The delay split
is additive by construction and does not identify a triggering event.
B_service_ms converts all forward queue departure bytes, including
settlement, to milliseconds at the configured rate. The links can serve
traffic concurrently. The two 400–600 ms fields use a time-weighted
interpolation of forward queue levels in frames and the absolute rate
of UDP payload submitted in writes returning in the window.

The other Rill/4 trials log application start, every sender state change,
every change of the feedback round and additional controller observations
spaced by at least 20 ms when neither changes. For each family, gate
counts eligibility for the extra first drain factor and cut counts its
application. The state codes are 0 for startup, 1 for drain and 2 for
probing. Exit times use the aligned sender event and the request clock.
Only events before completion enter these state counts. The original
[WAN startup audit](derived/wan-startup.csv) uses the two-site sender
log through settling, as described above. The far setting emulates long
feedback delays locally and contributes no records to the WAN audit.

### Milestones, sharing rates and estimators

Objects larger than 4 MiB have one receiver timestamp in microseconds
per completed MiB, measured from the application start. Q1_mbps includes
startup and the first quarter of the object. Q2_mbps to Q4_mbps divide
equal payload increments by successive time differences. back_mbps uses
the final two quarters. Figure 9a–b plots per-quarter medians. The last
timestamp precedes the final digest comparison and closure. Whole-object
goodput uses the complete verified timer. both_before_mid counts both
exits before the halfway timestamp. min_cycles is the smaller of the two
counts of feedback round changes after it and before completion. A
last_quarter contrast compares Q4 with Q3 within each transfer.

For the competition test, prior covers the incumbent's two-second head
start. The incumbent counter snapshots around the entire request bound
a common receiver interval. Divide the verified entrant bytes and the
incumbent byte increment by that interval to obtain entrant and cubic.
The difference between this interval and the entrant timer is
window_extra_ms (bracket_pct relative to the latter). The incumbent
percentage is 100 times cubic divided by combined. The Jain index uses
the sum squared over twice the sum of squared rates in each run.
[Figure 9c](manuscript/figures/rates.pdf) displays all observations
and two separate medians. It does not calculate the index from median
rates. With a fixed-size entrant, the measurement window is endogenous
to its completion time. The result measures finite-transfer sharing,
with an earlier incumbent, one queue and one congestion controller.

[exit-summary.csv](derived/exit-summary.csv) contains cell means and
medians. [exit-contrasts.csv](derived/exit-contrasts.csv) gives the
paired estimate, pointwise Student interval, paired median and positive
count. The scale column distinguishes percentage changes on log ratios
from arithmetic differences in the stated units. The interaction is the
ratio of the Piggy/Full ratios with and without Omit. All comparisons
retain complete pairs. The without_lag sensitivity removes a whole
profile and round if any arm has a poll at least 50 ms late. A sensitivity
interval needs at least two remaining pairs. Unmonitored historical rows
have missing poll_us and do not contribute a filtered comparison.
