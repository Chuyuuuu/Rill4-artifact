# Repeating the measurements

The quickest independent check uses the [offline analysis](../README.md).
It reads all original inputs without opening sockets, retrieving software or
running privileged code. This guide is for a fresh experiment. Use a separate
output directory and keep new observations distinct from the recorded series.

## Source and test binaries

The source is [Rill/4 v1.0.0 at 6bcbd87d38aa](https://github.com/Chuyuuuu/Rill4/tree/6bcbd87d38aa496b11bf6673c4e7c889870e4af5).
The build programs extract three paths from this commit with Git. They apply
checked substitutions to the copy, build the endpoint there, and discard
the copy. They do not modify a Rill worktree. The instrumented binaries expose only the study protocol.

Run from the experiments directory. Set RILL_REPO to a local Git repository
containing the pinned commit. The build uses Go 1.27.5, read-only module
resolution, CGO disabled, the Linux target, trimmed file paths, no VCS
metadata, and stripped symbols. The Go module cache must contain the pinned
dependencies or a module source must be reachable at build time.

~~~sh
python3 -B verify_build.py --repo "$RILL_REPO"
python3 -B build.py --repo "$RILL_REPO" --out bin/study --arch arm64
python3 -B diagnostic_build.py --repo "$RILL_REPO" --out bin/diagnostic --arch arm64
~~~

The first step tests the release acknowledgment code and the study
variants in temporary copies. It exercises positive match attribution,
the receiver deadline and the padding controls. A separate
software test counts the intersection of two identifier sets directly
and compares it with the implementation counters for 2,048 batches of
64 registrations, including duplicate evidence, both dispatch orders,
reuse of ring slots and the boundaries of the delay counters. It runs
in the study and diagnostic variants. These deterministic inputs contribute
no observations to the performance study. Build manifests
contain the source commit, toolchain and executable hashes. Compare
against [builds.json](../data/builds.json) for the reference environment.
Build IDs can differ with toolchains. Record the new manifest in that case.

The controlled HTTP/3 comparison uses [picoquic](https://github.com/private-octopus/picoquic/tree/24015d060e913d2bc9d72e5b732ff84af79f91ec).
Point PICO_REPO at a local clone containing that commit. The CMake
build fetches a pinned picotls revision. It requires a C compiler,
OpenSSL development files, Git and CMake. The reference Linux Arm64
build used CMake 3.25.1 and static OpenSSL 3.0.22. Use a fresh path.

~~~sh
python3 -B pico_build.py --repo "$PICO_REPO" --out bin/pico
~~~

The modification opens both address families for a multipath request,
checks the path count and alternate challenge, and waits for a local
release signal. The driver checks completion and file digest separately.
Keeping the HTTP/3 implementation and the tunnel comparison on the same
machine is important. Compare one and two paths within each stack.

## Controlled links

Use an isolated Linux test machine with network namespaces, virtual
Ethernet, bridging, IPv4, IPv6, MPTCP, CUBIC, netem, the matchall
classifier and the pass action. The tools used are Python 3, ip, tc,
ss, ethtool, sysctl, nsenter, unshare and setpriv. The HTTP/3
comparison also requires OpenSSL and sufficient space in /dev/shm.
Check support for seeded netem and JSON statistics. A successful setup
verifies the actual rate, queue, delay, seed and independent-loss options.
Calibrate both directions before interpreting packet drops.

The guest had two Arm64 vCPUs and 2 GiB of memory, Debian Linux 6.12.122,
Python 3.13.5, iproute2 6.15 and ethtool 6.14.2. It had no external
network interface. The other Linux host had two Arm64 vCPUs and ran
kernel 7.0.0-1013-oracle. The remote runs used a separate tc 6.19 build.
The SHA-256 values of that executable and the source distribution are
in builds.json. On a new host the --tc argument can select a compatible
local build for the diagnostic, calibration and HTTP/3 scripts.
The basic launcher uses tc from PATH.

Inspect the plan and full shell command without elevated privileges.

~~~sh
python3 -B launch.py feedback --plan
python3 -B launch.py timing --show
python3 -B launch.py pico --show
~~~

The following example starts a new isolated network namespace and creates
additional temporary client and bridge namespaces. It needs namespace
privileges on an authorized, dedicated Linux host. The launcher refuses
the host network or a populated namespace. Run it from a normal account
via sudo so the endpoint processes run as that account. Use executables
readable and executable by that user. Do not run two series concurrently
on the same machine. The 10 ms scheduler observer is optional for a new
run. We used it for the guest transfer series after calibration.

~~~sh
mkdir -p runs
sudo python3 -B launch.py calibration --output runs/calibration.jsonl --run
sudo python3 -B launch.py feedback --output runs/feedback.jsonl --clock runs/clock-feedback.jsonl --run
~~~

The first six series use [design.json](design.json). The observation
unit is one transfer or simultaneous group. The order is randomized within
rounds. A row is flushed and synchronized after each attempted trial.
Applications with an incomplete trial retain the last recorded stage
and a reason. A new run never overwrites an existing output.

| Host | Series or controls |
|---|---|
| Guest | calibration, feedback, timingrep, deep, concurrent |
| Remote | calremote, pico, timing |

The code configures the loss process after setup. Each trial starts fresh
endpoints. Rill generates new identities. The HTTP/3 driver creates
a temporary identity per driver invocation. Shared and separate queues require
different bridge topologies. On a topology transition the launcher tears
down the old interfaces before starting the next pair. The HTTP/3
comparison includes two recorded administrative interruptions. Its first
88 rows predate the cleanup change listed in builds.json. The resumed
series keeps the original schedule, identifying the next position from
the saved prefix. See [the design record](followup.md).

## Startup follow-up

[trace_design.json](trace_design.json) specifies the two additional
series. The build reuses diagnostic_build.py on an isolated copy of the
same pinned revision. Only the server can omit the startup multiplier.
All other control decisions run the same code. The reference condition
uses the original diagnostic executable, with no new endpoint events or
netlink observer. All three conditions include the outer poll monitor.

The following example prints the remote schedule without opening a
socket. Run from this directory. The guest label and seed are
triggerguest and 581709. The lab needs the same tools and isolation
as the timing comparison.

~~~sh
python3 -B trace_build.py --repo "$RILL_REPO" --out bin/trace --arch arm64
python3 -B trace_lab.py --plan --label triggerremote --profiles even b60 \
  --arms path timer --blocks 24 --seed 691329 --control-every 3 \
  --exe bin/trace/r4-arm64 --reference bin/diagnostic/r4-arm64 --output records.jsonl
~~~

To repeat the lab run on a dedicated compatible Linux host, pick a new
output location. The controller requires privileges to create network
namespaces and configure veth and netem. It runs the endpoints under
the invoking unprivileged account. The recorded remote series also
passed --tc with the exact tc executable identified in data/builds.json.
Use the appropriate distribution build for the host.

~~~sh
python3 -Bu watch.py clock.jsonl sudo -n unshare --net python3 -Bu trace_lab.py \
  --label triggerremote --profiles even b60 --arms path timer --blocks 24 \
  --seed 691329 --control-every 3 --exe bin/trace/r4-arm64 \
  --reference bin/diagnostic/r4-arm64 --output records.jsonl
~~~

The guest ran the same controller inside a fresh network namespace with
the guest's own tc and endpoint UID/GID 65534. The plan chooses one
round per consecutive group of three to add untraced reference transfers.
It shuffles the two profiles and then all four or six conditions in each
profile. Each trial retains the same four-lane setup, 350 ms warm-up,
fresh identity, single-stream object, 45 s timeout, 320 ms settlement,
link settings, endpoint statistics and digest verification as timing.
A trace-bearing record contains the SHA-256 digest of its uncompressed
line in records.jsonl.events.gz, including the newline. Preserve the
three outputs together. No access configuration is included.

## Factorial controls and receiver policies

[controls.patch](controls.patch) shows the complete diff from release
6bcbd87d38aa to the measurement build, including its study endpoint,
trace hooks and three focused tests. The two Linux binaries rebuilt
from the diff matched the SHA-256 digests of the binaries used for
collection. This is an experimental build for disposable source copies.
The study process uses one session and an explicit measurement policy.
For review, start from this directory with RILL_REPO pointing to a
checkout containing the pinned commit.

~~~sh
python3 -B controls_patch.py --repo "$RILL_REPO" --out regenerated.patch
cmp controls.patch regenerated.patch
~~~

The scripted build below starts from the pinned release on each run.
It does not depend on applying the diff first. The build script
applies [controls.go.in](controls.go.in) and the checked changes in
[controls_build.py](controls_build.py) on top of the earlier event logger.
The focused Go tests check the 2 ms boundary, gap age, loss gate, eligibility
and the effect of lane health penalties.

~~~sh
python3 -B check_controls.py --repo "$RILL_REPO"
python3 -B controls_build.py --repo "$RILL_REPO" --out bin/controls --arch arm64 amd64
python3 -B controls_lab.py --plan --label factorremote --blocks 32 --seed 391577 \
    --series all --exe unused --output unused
python3 -B controls_lab.py --plan --label returnguest --blocks 32 --seed 970293 \
    --series six --exe unused --output unused
~~~

Each controlled host uses its corresponding Linux executable. Start the
outer poll monitor outside the empty namespace. The study tools assume
that the system supports veth pairs, bridges, netem, matchall, gact,
network namespaces, and offload control. The Arm tests used the seeded tc
versions above. An example for the Arm host follows. Give each run its own
directory containing the experiment scripts and the controls binary.

~~~sh
python3 -Bu watch.py clock.jsonl sudo -n unshare --net python3 -Bu controls_lab.py \
    --label factorremote --blocks 32 --seed 391577 --series all \
    --exe ./controls --output records.jsonl
~~~

The strict check uses the client machine alone and the x86-64 executable.
Its test process must be able to run ./controls as an unprivileged user in
the working directory. It uses unseeded, lossless shaping on Linux 5.10,
and the mirred action in the isolated bridge. The optional --plan mode
checks the schedule without touching a namespace.

~~~sh
python3 -Bu watch.py clock.jsonl sudo -n unshare --net python3 -Bu strict_lab.py \
    --label strictclient --blocks 8 --seed 296047 --exe ./controls --output records.jsonl
~~~

## Two-site experiment

The released archive is self-contained for offline verification. A live
repeat requires two authorized Linux instances. Use a private working
directory per site and the controlled fixed-object endpoint named controls.
Install field_node.py, field_link.py, controls_lab.py, diagnostic_lab.py,
trace_lab.py, queue_trace.py, trial.py and lab.py on both. The sender runs
as a non-root account. The client lab needs permission to create namespaces
and drops privilege for the application and the socket supplier. Only UDP
61910 on the designated sender is used, restricted to the client on both
families. Verify that it is reserved, idle and reachable. Do not expose the
test endpoint as a public service.

[The coordinator](field_run.py) accepts a private JSON configuration via
--config. Its three arrays are commands (two argument vectors for an
authenticated stdio connection starting python3 -Bu field_node.py on
the server and client, in that order), server (the destination IPv4 and
IPv6 addresses) and builds (the two executable SHA-256 hashes in the same
order). Supply a fresh alphanumeric --label and --output file. --offset
and --count select a consecutive part of the 280-row schedule. Resume only
after verifying the recorded prefix and retain incomplete rows. Command
vectors, host identities, ephemeral handshake messages and credentials do
not belong in the dataset.

The client opens a new set of connected datagram sockets for the assigned
addresses. An adapter passes only the benchmark packets between these
sockets and the namespace bridge. Its per-family counters cover the full
session. The bridge counters bracket the transfer and settlement. Each
endpoint retains its own gzip event file until transfer to the analysis
machine. Check the digest of every uncompressed line against the record
before merging any segments. The coordinator ends a segment on the first
failure so the partial record can be examined. The collection scripts
leave live firewall configuration to the operator. Analysis never invokes
the two-site launcher.

## Receiver policy, long transfers and one incumbent

The final guest series use the original 4 MiB setup and a separate
[build recipe](extension_build.py). It extends the trace build from the
pinned source, adds 32 MiB objects, records MiB boundaries for objects
larger than 4 MiB and logs received copies for the detailed 40/240 ms
comparison. The sender switch affects only the first standing-queue
drain multiplier. The driver sets this switch on the server. Neither
the release tree nor the default endpoint configuration is modified.
The [recorded build](../data/extension/build.json) also pins all the
drivers and the [schedules](extension_design.json). To build on a host
with the dependencies described above and inspect an assignment, run

~~~sh
python3 -B extension_build.py --repo "$RILL_REPO" --out bin/extension --arch arm64
python3 -B extension_lab.py --label split --plan
~~~

Use a fresh output path per series. The recorded series ran sequentially
on an offline Arm64 guest. Start one series as follows on that platform,
with the same privileges and namespace safeguards as the other controlled
runs. The executable must be readable by the unprivileged test account.

~~~sh
mkdir -p runs
sudo python3 -Bu watch.py runs/split.clock.jsonl unshare --net \
    python3 -Bu extension_lab.py --label split --exe bin/extension/r4-arm64 \
    --output runs/split.records.jsonl
~~~

Use long and share in place of split in the label and both output names
for the other designs. The event file appears beside the records file
with the suffix .events.gz. The driver stops on a failed attempt and
preserves it. Its --skip argument counts already attempted rows, never
verified rows alone. The smaller pilot, checklong and checkshare schedules
are excluded from estimation. See [followup.md](followup.md) for the
choice of comparison arms and [DATA.md](../DATA.md) for the traces.

The share schedule requires Linux CUBIC as the default TCP congestion
controller. The driver checks the setting in the sending namespace.
Both ends of the incumbent connection explicitly require CUBIC. The
second TCP entrant uses the system default with multipath TCP disabled.
The incumbent is measured over a receiver-side interval bracketing the
entire entrant operation. The clock and byte counters travel over a
local pipe outside the emulated bottleneck.
