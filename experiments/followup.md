# Study decisions and changes

The extracts below cover the controlled experiments in the internal
design note. The original inclusion rule changed after the controller
restart. The final section summarizes the sample used here.

This note records the rationale and analysis choices for the follow-up. It was
written on 29 December 2026 after examining the first 12 complete rounds of
the feedback experiment and before running any of the timing series. It is
an internal design record. There was no external preregistration.

## Observation that prompted the experiment

For equal 40 ms paths, Full and Ignore both appeared faster than Path. The
first twelve complete rounds gave geometric mean differences of +12.0% and
+10.9%, respectively. Full exceeded Ignore by about 1%. These results were
used to choose the follow-up. The twelve rounds stay in the primary series.
No sample from that series enters any follow-up estimate.

## Question

Does a session-level deadline improve delivery by releasing pending lane
reports earlier, even when no session acknowledgment is placed on the wire?
Do unequal delays or a larger queue change the size or direction of that
effect?

## Interventions

| Arm | Session deadline | Session field | Sender applies the field |
|---|---|---|---|
| Path | off | absent | no |
| Timer | on | absent | no |
| Piggy | off | normal when there is a sending opportunity | yes |
| Full | on | normal | yes |
| Pad | on | equal-length padding | no |
| Ignore | on | normal | no |

The four main cells form a factorial design. Timer runs the ordinary snapshot
and consumes the pending state. It omits the session bytes and leaves room
for lane feedback. If nothing else is pending, an empty record is suppressed.
Pad fills the encoded field with legal zero padding and preserves its length
within that run. Identical packets across separate runs are not assumed.
Piggy disables the session deadline alone. All six arms use ordinary gap
detection, per-lane timing and duplicate suppression. We count how often
the timing check returns due because of a session deadline after finding
no due lane. A check can recur before a transmission succeeds.

## Plan and interpretation

Use the fixed seeds in design.json. The main follow-up uses fresh processes,
48 rounds and six RTT pairs. One path has a 40 ms RTT. The other has a 40,
60, 80, 120, 160 or 240 ms RTT. The primary follow-up contrasts are Timer/Path
and Full/Timer for equal 40 ms links. Report a family of two Bonferroni
intervals there. A useful timer effect would increase verified goodput.
A Full/Timer interval inside 0.95 to 1.05 would bound the incremental
performance effect in that condition. This band concerns goodput only.
Do not treat this as evidence of equivalent recovery semantics.

For each delay pair report all four factorial contrasts, the difference
in log ratios between the two timer contrasts, the equal-weight mean log
effects of adding the timer or the field, and the Pad and Ignore controls.
Use paired round resampling. Report reverse bytes and frames, actual link
drops, first-byte and completion time, CPU, repair attempts and the share of
overlapping feedback. The delay sweep, loss, and deep-queue results are
sensitivity analyses. The deep-queue condition also changes the initial
rate. It cannot isolate buffering alone.

Keep every attempt. A failed object contributes to the completion denominator.
For missing pairs report the number of complete comparisons and a sensitivity
analysis that charges the configured deadline to the failed transfer. Do not
replace a failed measurement. A controller interruption between trials can
resume from the exact recorded prefix of the frozen schedule.

## Amendment on 29 December, before the new primary and timing runs

The local controller restarted during data collection. The temporary working
directory was lost. This changes the inclusion plan above. We could recover
the two exact prefixes for the picoquic comparison from its server and verify
all 641 records, including an incomplete transfer, against the schedule.
That comparison resumes from the first unobserved row. The trial in progress
at interruption has no usable measurement. Administrative interruptions are
reported separately from transfer failures.

The original primary series on the other machine (seed 391901) was interrupted.
We cannot authenticate the complete raw prefix from that run. Treat all of
it, including the first twelve rounds used to formulate the timing question,
as exploratory. We repeat the entire primary matrix in a new, isolated Debian
guest, with seed 391913 and the same workload, build and network settings.
The two follow-up contrasts, their sample sizes, and the five percent band
remain as specified above. The original timing study will run on the remote
Arm host. We also plan a separate factorial replication on the Debian guest.
The manuscript will give results separately by experiment and host.

## Debian host timing check, before starting its primary series

The fourth low-load calibration of the 40/160 ms condition showed a
transmit scheduling lag above 100 ms. Some packets were lost without a
random drop process. For the guest runs we add a separate 10 ms wait loop.
It records the maximum excess wait between consecutive progress lines.
This includes setup and settling time. The main analysis keeps every
transfer. A sensitivity analysis removes the entire matched condition in
a round if any arm has at least 50 ms excess waiting time. Report removed
counts, distribution of wait times and an equal-condition estimate. This
check can identify some host stalls. It cannot remove all scheduling noise.

## Observer timing clarification

The monitor consumes progress lines asynchronously. While the primary series
was running, the start of the next setup occasionally preceded receipt of
the previous line by several milliseconds. Keep the original line-to-line
intervals and their threshold. Check the line ordinal, arm, condition,
continuity and completion time, and report the positive lag of the observer's
interval start relative to the start of setup. An interval is a proxy for a
host stall, not a measurement of the delay that an individual packet saw.

## Controlled sample and exclusions

The initial collection ended on 29 December 2026 at 08:27 UTC. The six completed
series in design.json contain 6,432 recorded trials. The two HTTP/3
failures remain in the data. The 96 calibration runs are separate.
We retained both planned contrasts, the 48-round follow-up and the
32-round replication. The primary analysis uses seed 391913 and
excludes the earlier twelve exploratory rounds.

A further transport comparison stopped at 456 of 1,080 planned trials.
A packet-size check stopped after one of two assignments. Neither
incomplete study contributes estimates to the article. We did not
impute observations for unfinished studies. Measurements outside
the controlled design are archived separately.

## Why Path slowed at equal RTTs

A later request reopened only the four Path and Timer cells at 40/40
and 40/60 ms. The older timing records lacked write times and controller
decisions. One exploratory guest round of four transfers identified a
large reduction when a controller left startup on a rising queue. We
added an option to omit that multiplication, checked all eight cells
once on each host and set those 20 pilot transfers aside. The separate
pilot archive retains them. No pilot contributes to estimates.

Before starting the new 24-round series on either host, we fixed the
seeds, the 400–600 ms window, the interaction, and the handling of
untraced and failed trials in [trace_design.json](trace_design.json).
This is a follow-up to an observed trough. Its tests form their own
family. The earlier 48-round and 32-round timing estimates and their
planned contrast family are unchanged. Collection used only isolated
links with the original single 4 MiB request. We kept all scheduled
observations, including host stalls and slow transfers.

## ACK route, frame limit and scheduler follow-up

The next question concerned the role of reverse routing and the 20-frame
increase in B's limit, the original opposing point estimates at Return 20,
and the receiver changes proposed in the discussion. The schedules in
[controls_design.json](controls_design.json) are separate from the earlier
two planned timing comparisons. We fixed the design in the working
directory before starting the corresponding series. This was an internal
plan, not a public preregistration.

The original guest repeated the six policies at Return 20. On the Arm
server we used both B limits at both RTTs, including 180 frames at 40/40.
We crossed the arms with forced standalone ACK routing and the default
ranking. Full with unchanged receiver behavior serves as the baseline for
the individual and joint changes. We counted that transfer only once in
each condition and round. No earlier calibration or pilot supplies a trial.
Nine instrumentation checks per controlled Arm host preceded collection.

An initial read of the route traces showed that standalone pinning leaves
some piggybacked reports on B. Before collecting the strict test, we added
eight rounds on the x86-64 client, separately from the Arm host sample.
Both groups of transfers pinned standalone ACKs to A. The only change
of interest redirected all remaining reverse frames. We excluded the
eight shake-down transfers and checked zero B departures under redirection.

We also inspected the original Return 20 observer logs after the repeat
failed to recover the original pair of signs on the guest. We report
a post hoc sensitivity using the existing 50 ms excess poll rule applied
to whole Return 20 blocks. The study retains flagged blocks in every main
estimate. We did not stop collection on the basis of a rate estimate.

The two-site design copies the Arm server's 35 assignments per round.
The delays and loss percentages specify additional client-side bridge
impairment. The native WAN path has its own delay and loss. This study
uses the fixed in-memory object, not any archived proxy benchmark.

Before the cross-site schedule we tried six setup transfers. All six
objects verified, but the sixth ended with a refused datagram at the
client adapter. The pilot stopped and that transfer is marked failed.
The coordinator had asked both endpoints to close concurrently. We
changed the order to drain the client trace and stop the client before
closing the sender, then completed a nine-transfer check. The event
collection change is outside the request timer. Neither pilot is in the
analysis. All scheduled attempts use the revised coordinator.

We checked whether the wide-area transfers reached the controller
branch of interest after observing how long their native RTTs were.
The check counts state transitions over the sender's own trace,
including settlement. It is a descriptive follow-up. It does not
change the paired comparisons or the sample size.

A cross-site segment stopped at assignment 192, in round six. The client
had two IPv4 lanes and one IPv6 lane after setup. The pre-transfer
requirement of four active lanes failed. The download never began. We
retained both endpoint logs and the failure, verified the recorded prefix
and the release of the test port and resumed at assignment 193. No
replacement entered the sample. The affected round is absent from the
routing family. The scheduler and Return 20 families use their own sets
of complete rounds.

## Local controller and transfer-size follow-up

We specified three small additional guest series after reviewing the
WAN startup coverage and the 40/240 ms per-transfer counters from both
hosts. The new comparisons are exploratory. We use the same offline Linux
guest and fix the rounds and seeds in [extension_design.json](extension_design.json).
Four short, two 32 MiB and three incumbent-flow checks precede the estimates.
The initial sharing check showed asymmetry. Before the estimation rounds
we therefore added a fifth, explicitly provisioned configuration, using
half of the configured link rate as both the initial aggregate rate and
the ceiling. The checks contribute no observations to the estimates.

- In split, use 16 blocks. At 40/40 ms cross Full vs Piggy with the
  original exit vs dropping only the extra startup multiplier. At 40/240
  use Path, Timer, Full and Piggy with the modified exit (cap in the logs). Retain
  packet, queue and sender traces for Path and Timer here. Compare the
  time each family finishes delivering unique symbols, incoming copies,
  forward drops and rate changes. Compare Cap with Full at both RTTs.
- In long, run ten blocks of 32 MiB downloads per profile. Compare Full,
  Piggy and Cap at 40/40 and 230/230 ms with independent queues. Measure
  transitions before 16 MiB and goodput over the last 16 MiB. Report
  controller states and changes within the second half separately.
- In share, run ten blocks of 16 MiB downloads over one 24 Mbit/s queue
  with a two-second head start for a single backlogged Linux CUBIC flow.
  Compare Full, Piggy, Cap, Cap with the fixed budget and a second CUBIC
  stream. Use simultaneous application service rates over the request,
  the incumbent's share and a two-flow fairness index. A known rate
  allocation says nothing about automatic discovery of a shared link.

Use all verified pairs for a contrast, retain failures and high poll lag
and show the latter separately. Report paired geometric changes for rates,
arithmetic differences in times or counts and pointwise paired 95% Student
intervals. The 4 MiB WAN sample remains unchanged. The 230 ms profile
is local emulation, independent of those routes.
