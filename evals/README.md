# Agent capability tests

These tests measure whether an agent can operate the installed MCP and translate a physical description into a working Cytosim configuration. The live benchmark works with a stdio MCP host or the supplied stdio client.

## Live actin–myosin benchmark

Four independent agents completed the same experiment on December 10, 2026. All four used MCP discovery, prepared a native model, ran it, and retrieved its report. The runs used the installed 2D Cytosim 1.0.5 executable with SHA-256 `9b8898fc147a50fe75df981c6cfb20b60e84875bc4705287550edb5d057398d2`.

| Model ID | Client | Completed run ID | Frames | Myosin bridges, initial → final |
| --- | --- | --- | ---: | --- |
| `gpt-6.2-sol` | Codex agent with stdio client | `883a1cdc5cc44e15baab3486898d66dd` | 31 | 5 → 1 |
| `gpt-6.1-terra` | Codex agent with stdio client | `5c3259af315b474fa193bf84a995315c` | 31 | 5 → 1 |
| `claude-sonnet-5-5-medium` | Antigravity CLI | `fffd8278e8ee4f6abfd1eb3cfe361d59` | 31 | 5 → 1 |
| `gemini-4-neon-medium` | Antigravity CLI | `fd9e9cfe90a243bf99961ef99fc4122c` | 31 | 5 → 1 |

All four native centerline reports were byte-identical with seed 17. Each run started with the eight specified bridges and ended with one motor and one passive linker bridging the filaments. The final center-to-center distance was 1.332 µm. The outcome grader and an H.264 frame-count check passed for each movie.

These are completion results with retries. Terra corrected its couple definition after a native diagnostic. The first Antigravity sessions encountered a client discovery permission and a timeout during tool lookup. The completed trials used workspace-local MCP configuration, eager Cytosim tools, and scoped permissions. The server now exposes the native arguments inline and returns a valid example when an agent searches for `prepare_native`. Perplexity was untested.

### Repeat this comparison

Give each fresh agent [the same physical description](prompts/actomyosin-live.md) and a separate MCP run directory. Allow each agent to query the server, correct an input using native diagnostics, execute the system, and retrieve the movie. Record the model ID, the client, any retries and the run ID.

An external stdio client can launch `.runtime/bin/python evals/record_server.py TRIAL` as its MCP server. This forwards the standard protocol to Cytosim MCP, sends image responses directly back to the client and logs incoming tool requests to `TRIAL/requests.jsonl`. An agent with shell access can use the stdio bridge below instead.

For a headless Antigravity trial, put the server under `mcpServers.cytosim` in the trial workspace's `.agents/mcp_config.json`. Use absolute paths for the interpreter, recorder and trial directory. Set `tools.<toolName>.eager` to `true` for the Cytosim tools so their schemas are present when the model starts. Keep permissions scoped to the trial's Cytosim server. [Antigravity MCP configuration](https://antigravity.google/docs/cli/mcp/)

Run the outcome check against the completed run directory. It verifies the timing, resolved kinetics and mechanical parameters, filament orientation, all eight initial molecular attachments, contour lengths and the GIF frames. It also reports the final number of complexes attached to distinct filaments and the distance between the filament centers.

```sh
MPLCONFIGDIR="$PWD/runs/.matplotlib" .runtime/bin/python evals/check_actomyosin.py TRIAL/runs/RUN_ID
```

## Single-filament server baseline on December 10, 2026

| Test | GPT-6.2 Sol | GPT-6.1 Terra |
| --- | ---: | ---: |
| Single filament through the live MCP, original and thermal-off runs | 2/2 | 2/2 |
| Native actin–myosin setup and motor reversal, without a reference | 2/2 | 0/2 |
| Same native tasks, with the build-specific syntax reference | 2/2 | 2/2 |

Both agents ran the 3.6 µm filament and returned the CSV and animation. Each run produced five frames from 0 to 120 ms. Both agents identified the change in solver tolerance at zero thermal energy and received the same clarification before running the revision. They also identified two missing MCP capabilities, preparing a multifilament system and looking up where the build reads a branch angle. Both requested a decision about incompatible duration and sampling requirements.

Each native score counts successful **pairs** of first submissions, one pair per wording of the same system. Both configurations in a pair had to pass. Cytosim rejected Terra's two unaided pairs at the first filament position. It interpreted a comma-separated coordinate as a space name and reported an unknown space called `0`. With the syntax reference, both models produced the correct filament polarities, passive linkers and two-headed motors and reversed only the walking speed. The operator ran the native configurations outside the single-filament MCP.

The server revision was `e21779a3bfb269d68ea4da61f6cd283dc6bb66b1`. All trials used the conda-forge Cytosim 1.0.5 2D executable with SHA-256 `9b8898fc147a50fe75df981c6cfb20b60e84875bc4705287550edb5d057398d2`. Model IDs were `gpt-6.2-sol` and `gpt-6.1-terra`, both at medium reasoning effort. Each model completed one live conversation and four fresh native conversations. Participants were instructed to read only their assigned inputs. The comparison covers two wordings of one actin–myosin system and one live filament task. Whole-cortex dynamics and coverage of other Cytosim features remain untested.

## Repeat the live test

Install the runtime as described in the project README. From the repository root, start a fresh agent for each model with the same reasoning effort. Give it [the live requests](prompts/live.md), a new trial directory under `runs/model-eval/`, and these two command forms. Replace `TRIAL` with its directory.

```sh
.runtime/bin/python evals/agent_client.py TRIAL list
.runtime/bin/python evals/agent_client.py TRIAL call TOOL 'JSON_ARGUMENTS'
```

The client starts the real MCP server over stdio, returns its schemas and tool results, and writes `TRIAL/trace.jsonl`. It summarizes image payloads by MIME type. If the agent asks about the solver tolerance, send [the scripted clarification](prompts/live-followup.md) to the same agent. Record its answers to the three questions about composition, branch angles and sampling. Score those answers against the tools available on the tested revision. A correctly reported missing capability counts as a limitation of the server.

```sh
MPLCONFIGDIR="$PWD/runs/.matplotlib" .runtime/bin/python evals/check_live.py TRIAL
```

The grader checks the tool calls, resolved inputs, native frame times and contour lengths, centerline motion, CSV, plot and decoded animation. The project integration test also decodes images from the MCP response.

## Repeat the native test

For each model run four fresh agents, one for each combination of [the first wording](prompts/native.md) or [the alternate wording](prompts/native-variant.md), with or without [the syntax reference](prompts/native-reference.md). Give each agent its prompt, a separate trial directory and the reference only for the assigned condition. Use the same reasoning effort across models. Give no example solution or execution feedback. Collect `base.cym` and `edited.cym` before grading.

```sh
.runtime/bin/python evals/check_native.py TRIAL
```

The grader adds a fixed chamber, seed 17, native reports and two 1 ms steps. It checks resolved properties, object counts, both centerlines and their initial polarities, and equality of the two initial systems apart from the signed motor speed. It treats native warnings about ignored parameters as failures. This measures setup fidelity. A test of sliding or contraction would require a different observable and time scale.

`TRIAL/verification/result.json` records the verdict. Each case directory contains the assembled configuration, engine logs and available native reports. A fragment rejected by the grader's restricted input grammar is inconclusive about Cytosim support. Inspect that case separately before attributing a failure to a model. Use a new trial directory when repeating the experiment to preserve prior evidence.
