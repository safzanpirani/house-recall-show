# House Recall

The north lift broke. Which guests still have a ticket that tells them to use it?

House Recall gives a theatre manager the names, the reason for each change and a step-free replacement where needed. It keeps the old ticket so the next shift can explain what happened. This example uses the invented Lantern Theatre. It never sends messages or directs real guests.

Try it at [house-recall.safzan.dev](https://house-recall.safzan.dev). The page needs no key and calls no model. It runs this code in your browser with the local Meko stand-in and replays two recorded model answers. The [one-minute film](https://house-recall.safzan.dev/film.mp4) shows the version on Meko Cloud.

## Run a show

Python 3.11 or newer. The application has no package dependencies.

```sh
unset MEKO_CONFIG
python3 app.py --show friday
```

Open http://127.0.0.1:8431. The default mode runs a local Meko protocol stand-in. It saves the show in lantern.sqlite. Stop with Ctrl-C. Reuse the same show name to resume, or choose a fresh name for another performance. Run one server per show. Each performance supports one temporary closure on one day.

1. Confirm the North lift closure from 18:00 until 21:00. Nila, Dev and Ari need new routes. Dev arrives exactly at closing. Rae arrives when it reopens.
2. Select Ben. He uses the stairs. Select Kit and expand the decision trace. Kit used to need the lift, but a later request replaced that ticket.
3. Revise Nila's route. Open the trace. The box office recorded her request for step-free access. The access desk applied the manager's closure and the venue sheet to replace the lift with the west ramp. Reload. Only Dev and Ari still need review.
4. Revise those tickets and book Pia for the North lift at 19:30. The box office reads the same closure from memory and chooses the ramp on her first ticket.
5. Save the audit file. The server retrieves the artifact and checks its bytes and SHA-256 before offering a download. The file includes the turn IDs, past routes, decision reasons, measured read times and source references.

## Switch to Meko Cloud (optional)

Use a new private datapack with one owner. Upload [venue.txt](venue.txt) under Knowledge and wait for indexing. Create a user key under Settings > API Keys. Put a JSON object with string fields `datapack` (UUID) and `key` in a file outside the checkout. Restrict its permissions to the owner. Point one setting at the file:

```sh
export MEKO_CONFIG="$HOME/.config/house-recall.json"
export HOUSE_SHOW=first-cloud-run
python3 app.py --show "$HOUSE_SHOW"
```

The header must say Meko Cloud. The server uses https://mcp.mekodata.ai/mcp and never switches to the fixture on failure. In Meko, open the Lantern conversations for that show. Check the access desk turn against its booking parent and the manager's memory. Save the audit and compare the digest prefix in the filename with the artifact in the datapack. Keep keys out of screenshots.

The filmed premiere used Meko Cloud. See the [integration notes](docs/meko.md) for the observed portal traces and how the fixture differs.

## Try the two-model handoff

For a keyless replay, start a separate performance. Pick a new name each time so earlier repairs stay intact.

```sh
unset MEKO_CONFIG
export HOUSE_SHOW=handoff
python3 app.py --show "$HOUSE_SHOW"
```

To use Cloud instead, keep the settings from the previous section and start a new show there. In either mode, confirm the default closure and press Ctrl-C **before** revising Nila's ticket. In the same shell run:

```sh
python3 handoff.py
python3 handoff.py --answer scout-answer.json
python3 handoff.py --answer desk-answer.json
python3 app.py --show "$HOUSE_SHOW"
```

Open Nila's ticket and expand **Shared memory**. Both responses say **recorded replay**. The counts come from the original calls. GPT-6.3 Astra read her access request and the route table. It saved a fallback. GPT-6.2 Sol received only the guest name, arrival, closed route and memory retrieved by ID. The app checks the proposed route and access class before it displays the draft. Only a person can revise the ticket. Nothing sends the draft.

Both commands accept `--show NAME`. Without it they use `HOUSE_SHOW`, then `friday`. If you start a new shell, use the same name and storage mode for every command.

For fresh calls, replace each recorded answer with a response to the preceding command's prompt. Use separate model sessions and the response format in [scout-answer.json](scout-answer.json). Copy the exact prompt and provider token counts. Pass `--fresh` with `--answer` only for a new inference. That flag logs actual usage to Meko. Replays preserve the original counts in the audit without reporting a new call. The second command returns the desk prompt from the stored scout memory. A final null prompt means the handoff is complete. Start a fresh show to repeat it.

## Host the browser demo

[demo](demo) runs the same Python files in the page through [Pyodide](https://pyodide.org) (MPL-2.0). Nothing leaves the browser, and a reload starts a new show.

```sh
npm install --no-save pyodide@314.0.8
node demo/build.mjs
```

Serve `demo/dist` from the root of a static host that honors `_headers`.

## What runs live

The opening bookings replay one recorded GPT-6.3 Astra extraction from [thirteen requests](bookings.json) for twelve parties. [The answer and token counts](intake.json) make the input reproducible. No model key is required. The box office validates the classification against the retrieved sheet. The access desk computes the impact from the current ticket revisions, exact route and arrival interval. Each repair reads the sheet again. The manager approves each change. The late booking and all decisions after intake run when you use the app. A model cannot authorize a route change.

## Check the results

```sh
python3 -m unittest -v test_show
MEKO_CONFIG= HOUSE_SHOW=benchmark python3 benchmark.py > /tmp/lantern-prompts.json
cmp /tmp/lantern-prompts.json prompts.json
python3 benchmark.py cloud-results.json
```

The check above uses the local fixture even if you previously exported a Cloud configuration. To generate prompts from Meko Cloud instead, use a fresh show before entering a closure: `HOUSE_SHOW=benchmark-cloud python3 benchmark.py` with MEKO_CONFIG set. Both sources produced identical prompts.

[Five paired tasks](docs/measurement.md) used 19,507 model tokens with full handoffs and 16,897 with shared snapshots. Both got five exact answers. The comparison measures handoff context, not database performance.

For browser checks use Node 22, Playwright Core and Chromium. Set PLAYWRIGHT to the absolute path of Playwright Core's index.mjs if needed and CHROME to the browser executable. `node smoke.mjs` launches a local test show. For the hosted walkthrough, set MEKO_CONFIG and HOUSE_SHOW to a new performance. Run `node smoke.mjs open`, the three handoff commands above, then `node smoke.mjs finish`. Each stage writes to the selected datapack. Only the hosted sequence populates `.cache/cloud`. Run `node film.mjs` with FFmpeg, libx264 and Noto Sans to render the captioned film from those captures and the supplied benchmark results.

[MIT license](LICENSE) · [Meko integration](docs/meko.md) · [Measurement](docs/measurement.md)
