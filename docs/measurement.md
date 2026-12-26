# Five pairs of recall decisions

The handoff question was “Which bookings require a different route?” Each pair used the same closure and output contract. The control forwarded all thirteen booking decisions, including original requests, revisions, access flags and reasons. The other arm read the latest valid decision per booking from Meko Cloud and sent just ID, arrival and route. Both saw all twelve parties. The app did not send the affected set, status or rule result to either model.

| Closed route | Window, start included, end excluded | Expected IDs | Full history tokens | Shared snapshot tokens |
|---|---|---|---:|---:|
| North lift | 18:00 to 21:00 | 01, 05, 08 | 3,903 | 3,381 |
| North lift | 17:00 to 21:16 | 01, 03, 05, 06, 08 | 3,907 | 3,385 |
| West ramp | 19:00 to 21:15 | 04, 07 | 3,901 | 3,379 |
| North stairs | 17:50 to 19:00 | 11 | 3,899 | 3,377 |
| East stairs | 18:16 to 19:15 | None | 3,897 | 3,375 |
| Total | | Both 5/5 exact | 19,507 | 16,897 |

I fixed the expected IDs before the run. Each call used a fresh GPT-6.3 Astra session at low reasoning effort. Tools, context files, skills, extensions and session persistence were disabled. The first arm alternated by pair. The scorer compares a parsed JSON array to the sorted, zero-padded answer including order and duplicates. Invalid JSON fails. [Prompts](../prompts.json), [Cloud answers and provider usage](../cloud-results.json), [generator and scorer](../benchmark.py).

History used 19,460 input tokens including 2,688 cached tokens, plus 47 output tokens. Shared snapshots used 16,850 input and 47 output tokens. Total savings were 2,610 tokens, or 13.38%. These counts include the model harness. They exclude the common initial booking extraction, the separate two-agent demonstration and any storage or indexing work. The runtime uses deterministic checks for this same decision. These ten separate model calls test an agent handoff, not the cost of a button click.

On 26 December 2026 I generated all ten prompts from the hosted premiere before entering the closure. They matched the local prompts byte for byte. The new calls returned the same IDs and totals as the [initial local run](../results.json). The cache hit moved from the snapshot arm to the full-history arm. I counted cached tokens in both runs.

This small synthetic comparison isolates the benefit of reducing handoff context. A different store could also materialize a snapshot. The result says nothing about hosted search quality or latency. The two arms tie on accuracy. To repeat, generate the prompts, use a fresh session per row, preserve the row's case and arm with the resulting answer string and usage, then pass the resulting JSON file to benchmark.py.
