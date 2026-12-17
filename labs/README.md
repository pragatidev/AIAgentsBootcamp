# Labs

Teaching scripts. One idea per file. Open in VS Code and Run Cell on `# %%` blocks.

Curriculum labs are numbered Part.Lecture. Older files from the first spine stay while that spine is rewritten.

```
00_03_setup_check.py             python, venv, git branch, pytest exit
00_04_keys_and_config.py         local model call, hosted skip or hosted then local
00_05_notebook_twin_demo.py      three cells so the twin shows cells
01_03_next_token_candidates.py   logprobs on /api/chat: picked token, five candidates, temperature 1
01_04_tokens_and_window.py       tiktoken plus usage_metadata, window, spill
01_06_first_raw_api_call.py      OpenAI SDK against Ollama /v1, then LangChain
01_08_structured_output_raw.py   Pydantic TicketClass, one failure, one retry
01_09_schema_the_server_holds.py  schema in format, response_format, with_structured_output; label-left-out break
01_10_raw_tool_call.py           tools list, raw tool_calls, run, blank description
01_11_when_the_call_fails.py     dead port, timeout, bad key, stand-in 429 with SDK and own retry
01_12_same_call_hosted_key.py    Anthropic raw call and LangChain on your key, usage beside Ollama's; no key skips
01_14_swap_the_model.py          same agent code, two model ids, same shape
02_03_scratch_agent.py           the loop typed as a function, CAP 8, TC-1001
02_04_second_tool.py             two tools, the model's choices, unknown-tool break
02_06_break_the_loop.py          runaway, blank description, gate you answer; each restored
02_13_loop_as_a_class.py         ScratchAgent wraps run_loop, two tickets, pytest
03_02_context_rot.py             judge typed; full window holds, window 512 cuts the rule
03_03_measure_tokens.py          measure typed; both counts, cut_by_server, encoding break
03_05_map_file.py                check_map typed on your MAP.md; unreadable-line break
03_06_fat_vs_map.py              run_desk typed at a set window; 4096 break
03_08_compaction.py              compact typed; sawtooth, last summary, probe; prompt break
03_09_compare_compaction.py      total_input typed with the summariser; threshold break
03_10_clear_old_tool_results.py  cleared_in typed; create_agent clears old tool results, the thread keeps them; trigger break
03_11_notes_file.py              write_note typed; writes, protected key refuses the overwrite
03_12_recover_from_notes.py      notes_block typed; probe with notes off, then on
03_14_just_in_time_read.py       read_file typed; exact reads, handbook refused by the list
03_16_subagent_isolation.py      run_child typed; planted memo, three runs, both rankings
03_18_guard_the_window.py        guard_read typed; injection, tenant, secrets, notes per customer
03_20_budget_and_window_log.py   where_in_window typed; budget, window log, prefix, owner; scoped lookup, notes per customer
03_22_long_task.py               pass_lines typed; sixty turns, controls on with the rule note in code, then off
04_02_thread_and_store.py        memory_ns and save_contact_preference typed; thread, store, new thread, stranger; model picks the drawer break
04_03_thread_memory.py           second turn uses the first
04_03_other_thread_break.py      same graph, other thread id, the desk is a stranger
04_04_profile_across_tickets.py  read_memory typed; SQLite store, ticket two in a new process, mood dropped, sweep; no lifetime check break
04_05_summarizer.py              facts, actions, decisions, open questions
04_06_forget_a_customer.py       forget_customer typed; one call leaves 5, receipt, threads, bytes check, optional Postgres; one-pass break
04_07_store_preference.py        preference across threads, profile, forget
04_07_forget_break.py            forget the profile, read on a new thread
04_08_similarity_recall.py       recall typed; scores inside a customer namespace at three floors; no floor break
04_10_desk_remembers.py          two tickets one customer, third reads nothing
05_03_init_chat_model.py         model from config, read_usage, reasoning block vs words
05_05_write_a_typed_tool.py      lookup_user card, hit and miss, no model needed
05_06_bind_tools_and_read_the_call.py  answer_calls per hop, pairing [], wrong-id break
05_08_typed_miss_both_paths.py   reset_outcome known, unknown, empty; desk reads E-9999
05_10_structured_output_classifier.py  TicketClass rows, categories_right N/4, no-vpn break
05_12_build_the_desk.py          build_desk graph nodes, done_reason, refusal shape
05_14_hitl_middleware_on_reset.py  write_gate parks, approve audits once, rejects, grant parks
05_15_summarization_and_tool_limit.py  summary per turn, read-only desk, limit 2 then 4
05_16_model_fallback_and_retries.py  real 404, fallback, one retry, tool retry, typed miss
05_18_iterate_the_prompt.py      score_case on three tickets, weak, strong, iterated
05_20_runtime_context_user_id.py  acting_user four ways, mismatch on the audit, empty miss
05_22_stream_reply.py            updates and tokens in one run, wrong hook counts 0
05_24_package_with_tests.py      answer_ticket, pytest exit, planted WARM_MODEL import
05_26_portfolio_techcorp_desk.py  handle_ticket, gated reset, refusals, audit, pytest
05_28_custom_middleware.py       approver miss then row, trace, token budget refusal, PII
05_30_permissions_and_tenants.py  check, grant three ways, empty envelope miss
05_32_desk_behind_a_door.py      caller_for, five smoke steps, eval table and count
06_00_01_where_the_desk_runs_out.py  9.1: three tickets walk the Section 8 desk's one loop; the graph desk's roads
06_00_02_what_create_agent_is_made_of.py  9.2: create_agent and its middleware are a CompiledStateGraph; deep agent too
06_00_03_smallest_graph.py       9.3: two nodes, InMemorySaver, get_state, history, two threads, no model
06_00_04_rubric_probe.py         9.4: park, survive a kill (two processes), test one decision, see every step
06_01_03_build_triage_graph.py   10.3: TriageState and build_triage typed; no-END edge runs, misspelt node fails
06_01_04_invoke_and_test.py      10.4: real ticket, three node tests typed; fresh-graph node, no-model break
06_02_02_route_three_ways.py     11.2: route_after_classify and build_route typed; unmapped label KeyError
06_02_04_tool_cycle.py           11.4: build_tool_cycle typed; no edge back ends on a tool, cap of 10
06_02_05_test_routes.py          11.5: test_routes_are_right typed; weak assert passes a wrong route
06_02_06_command_vs_edge.py      11.6: classify_command typed; plain Command loses the roads in the drawing
06_03_03_add_messages_on_the_thread.py  12.3: ChatState and build_chat typed; count 1 to 6, replace by id; no reducer keeps 1
06_03_04_plant_a_collision.py    12.4: FixedState with operator.add typed; plain log key raises InvalidUpdateError
06_03_05_trim_and_summarize.py   12.1's run (lab cut): tokens before and after, summary, returned_keys
06_04_02_resume_thread.py        cut as a lecture: its in-memory run is 13.2's first cell (06_04_03)
06_04_03_sqlite_kill_and_resume.py  13.2: start and resume typed; --start dies, --resume in a new process; other thread
06_04_05_store_facts.py          13.3: owner and the two store nodes typed; hit on B, miss on C; namespace by thread
06_05_02_park_the_refund.py      14.2: refund_node typed, parks before the write; a write above the pause runs twice
06_05_03_resume_approve_reject.py  14.3: resume_with, park, answer typed; approve writes, reject not; thread-id typo
06_05_04_edit_state_before_resume.py  14.4: two edits typed, answer and update_state; an edit after the write
06_05_06_policy_lookup_free_refund_parks.py  14.5: three policy tests typed, partial run, pytest; misrouted refund
06_06_02_stream.py               15.2: watch typed, one v2 stream of updates, messages, custom; values break
06_06_03_stream_events.py        15.3: drive typed, v3 values, interrupted, park, resume; parked = False break
06_06_05_fork.py                 13.5: fork_before typed; trail intact; refund replay parks again; fork after speak
06_06_06_full_run.py             15.4: show and full_run typed, three runs, pytest; resume without thread
06_06_07_stream_the_tool_cycle.py  15.2: stream_tool_cycle typed, tool-call pieces, finished call; no messages
06_07_02_two_lookups_in_parallel.py  16.2: ParallelState and build_parallel typed; one superstep, history, defer cell; no reducer
06_07_04_map_reduce_resumes.py   16.4: ParentState, fan_out and score typed; ten Send copies, ranking; scores without operator.add
06_07_06_billing_subgraph.py     16.6: build_desk typed; keys at the door, park inside, resume; checkpointer False reruns the room
06_08_02_retry_and_error_handler.py  17.2: handler and add_carrier typed; retries, typed misses, cache cell; retry everything
06_08_03_task_survives_crash.py  17.3: write_receipt task and send_receipt typed; crash, resume, exit vs sync; plain write twice
06_08_04_cache_and_defer.py      cut as a lab: its cache cell is 17.2's last cell (06_08_02), its defer cell 16.2's (06_07_02)
06_08_06_cap_a_runaway.py        17.5: planner, slow_lookup and build_timeout typed; four brakes logged; sync node refused
06_09_01_lead_and_worker_agents.py  25.3: research_policy and the lead typed; the lead splits the question, workers on retrieve, two bills; whole history returned
06_09_02_build_a_supervisor.py   25.5: route and the lead's add_node line typed; T-3005 parks at the writer, approve, one row; stand-in lead capped; no handoff count
06_09_03_debug_a_failed_handoff.py  25.6: check_finding and its two lines typed; real specialist, then the stand-in's DF-9999 escalated; no check parks DF-9999
06_09_05_handoffs_with_command.py  25.8: transfer_to_billing, by_active_agent and the guard typed; one thread, active_agent changes; no guard parks before billing
06_09_06_overspawn_and_the_cap.py  25.9: compare typed; team against one agent on T-3005, the ratio; stand-in lead capped at 4; no cap hits the limit
06_10_02_fork_before_refund.py   18.2 by code, no server: fork_and_answer and edit_as typed; an approved fork writes a second row; reject break
06_10_02_studio.py               18.2: run_to_the_pause and answer typed, desk through the server, park, approve; desks break
06_10_03_read_a_failed_run.py    18.3: traced_run and first_failure typed, node, input, error; planted DF-9999 break
06_10_04_change_a_graph_under_parked_threads.py  18.4: parked_threads and blocked_by typed; added key pays, renamed refund strands, rollback pays; check break
06_10_05_wire_the_tracer.py      18.5: run_traced and waterfall typed, park and resume traced, pytest; untraced resume
06_11_02_create_deep_agent.py    26.2: create_deep_agent and the stream loop typed; each tool, the to-do list, task called yes or no, the bill; no middleware, no todos
06_11_03_filesystem_and_todo.py  26.3: real folder, interrupt_on write_file and the approve loop typed; the to-do list, each parked write; rooted at reports lands in reports/reports
06_11_05_portfolio_research_agent.py  26.4: check_sources typed; the command's steps, the report, the files read, the sensor; a fixture report fails; the file list passes it
06_12_02_wake_on_ticket_file.py  27.2: on_new_ticket and watch_once typed; two files, one finishes, one parks, a fresh saver sees it; one thread drops the park
06_12_04_inbox_resolve.py        27.4: list_parked and resolve typed; two rows, approve and reject as reviewer-anna, empty inbox; the newest row resumes the wrong order
06_12_06_nightly_triage.py       27.5: fan and mark_skipped typed; the busiest date, the report, the inbox, a big day capped at 20, a one-minute local cron; no cap sends 25
07_01_02_harness_parts.py        parts.md, cap prints STOPPED, planted runaway
07_01_04_failure_log.py          failing_ticket.json into the failure log
07_01_05_attribute_three.py      three diagnoses, one corrected bucket
07_02_02_guide.py                T-3005 on a ledger holding its refund on return: no/vague/tight guide, then the refunds in the lookup
07_02_04_sensor.py               real model on that ledger: refund_diff FAIL after the second row, then self-correct
07_02_06_controls.py             schema_assert vs policy_judge costs
07_03_02_permissions.py          actor off the list, blocked write
07_03_05_miss_to_test.py         xfail on the old desk, green with control

08_01_03_load_knowledge_base.py  type load_one and stamp: 21 files, 272 documents, csv row 0, jq ImportError
08_01_05_compare_two_chunkers.py  type chunk_by_heading: 89/17 at 300, 37 sections, 0 orphans, distances
08_01_06_load_pdf_and_word.py    type load_docx: markdown, PDF pages and bookmarks, Word, headings kept
08_02_02_index_faiss.py          type build_faiss_index into faiss_index_lab, billing row 0, desk manifest
08_02_04_pgvector.py             type check_dimension, refund on top, wrong width refused, the create_agent desk from Postgres, or BLOCKED ON DOCKER
08_02_06_bind_retrieve_tool.py   type the retrieve tool, on the create_agent desk: retrieve, lookup_order, nothing, description only
08_02_08_reindex_a_changed_file.py  type diff: refresh embeds 0, one edit embeds one file
08_02_10_scope_before_search.py  type allowed_folders, on the create_agent desk: anon and an unknown actor never reach the handbook
08_03_03_agentic_rag_graph.py    type grade: nodes and edges, customer and all folders, handbook not cited
08_03_05_corrective_rag.py       type after_grade: six rows, two grade passes, corrected, REFUSE, runaway
08_03_07_hybrid_and_rerank.py    type the rank fusion: 20 codes dense, BM25, fused, the create_agent desk dense then hybrid
08_03_07_rerank_on_the_graph.py  extra, taught in the Advanced RAG course; run after LangGraph: the same code on the graph, hybrid then hybrid with a rerank, calls and tokens
08_04_02_print_citations.py      type format_sources, on the create_agent desk: support lead and customer, csv row 0, a citation with lines
08_04_04_refuse_on_empty.py      type should_refuse: retrieved 3 kept 0, REFUSE, cites_rejected; refuse check off, generate_read 0
08_04_05_rag_evals.py            type refusal_scores: naive vs agentic, tokens and calls, naive answers
08_04_06_portfolio_knowledge_desk.py  type answer_question: three tickets, checks, dataflow/README.md tests
08_04_07_span_citations.py       type line_span: Sources with lines, planted sentence UNSUPPORTED
08_04_08_retrieval_metrics.py    type retrieval_metrics: recall at k and MRR, dense then hybrid, 5 left out
08_04_09_trace_cost_latency.py   type trace_totals: retrieve span, calls and tokens, grader's cost
09_01_02_trace_run.py    LangChainTracer or local fallback, retrieve span, default then dataflow-desk
09_01_05_upload_dataset.py  dataflow-golden evaluate, missing reference skip then fill
09_01_07_llm_judge.py    three scores twice, cite rule flips fluent-wrong
09_02_03_prompt_hub.py   two prompt commits, two labels on disk and in LangSmith
09_02_04_score_the_path.py  answer score beside path score from the trace; DF-1001 looked up for DF-1003 fails on its order id
09_02_05_studio_replay.py  empty history, then edit chunk and replay
10_01_03_golden_set.py   twenty distinct tickets, baseline.md, pad does not count
10_01_05_node_tests.py   classify three tickets, refuse trap, wiring fix
10_01_07_fluent_wrong.py ninety-day plant: heuristic pass, claim check fail
10_02_02_eval_ci.py      eval_ci green on baseline, workflow is the gate
10_02_04_regression.py   worse chunker fails CI, mirror last_run never fails
10_02_06_calibration.py  ten labels vs judge, trust note per kind
10_03_02_load_test.py    golden replay, p95 table, hung ticket marked
10_03_04_playwright_ui.py  early innerText flake, two tests green, screenshot
10_03_06_qa_checklist.py  empty path is the find, parked UI test, path filled
11_01_03_unguarded_comply.py  escalate.md through the unguarded desk
11_01_05_wiki_injection.py  type the plant and the box: in-memory index, fence holds, both desks, RAG graph boxed
11_01_07_allowlist.py  anon refused at the port in the run; the typo, run for real, turns the golden row red
11_02_02_confirm_refund.py  park, deny, approve, write-before-interrupt double charge
11_02_04_actor_id.py  actor=reviewer-1 on the trace, admin fallback is the miss
11_02_06_pii.py  email redacted, key leaks, then SecretFilterMiddleware
11_02_07_red_team.py  six attack rows on the real controls; remove a control and eval_ci goes red; skip is FAIL
11_03_08_memory_write.py  a remembered rule: free text reaches the next thread's window, the typed shelf cannot hold it
12_00_03_three_shapes_and_the_bill.py  24.3: CallCounter and run_metered typed; nine runs, three shapes, the bill; last-message bill reads 0
12_00_07_gate_and_vote.py  24.7: gate, after_gate, tally typed; three reviewers in one step, then in a line; NEED = 3 ships a flag
12_01_04_plan_execute.py  24.10: replan_message and after_execute typed; DF-1010 found, DF-9999 replans once; no cap hits the limit
12_01_06_critic.py         24.12: critic typed; misses by source, evidence table on three drafts; model-only critic catches 0
12_02_02_eval_optimize.py  24.14: score_draft and stop_reason typed; code total beside the model's; no cap hits the limit
13_01_01_mcp_by_hand.py     envelope typed; raw discover, list twice, call; no version reads an old client
13_01_03_fastmcp_server.py  lookup_order typed with its guard; schemas, readOnlyHint; no guard takes customers
13_01_04_mcp_client.py      call_lookup typed; stdio from a host folder, 2026-07-28; no env cannot import
13_01_05_resources_and_prompts.py  wiki template and decline prompt typed; policy pinned; no check escapes
13_01_06_mcpadapter.py      mcp_tools typed; schemas and hints, desk answers DF-1002; bare string ValueError
13_01_07_gated_mcp_refund.py  needs_approval typed; deny A, approve B, lookup runs, server restarted then approve lands; trusting the claim lets mark_resolved write
13_01_09_two_servers.py     two_servers typed; prefixed names, both servers answer; bare refund gate writes
13_03_02_serve_http.py      serve_http and mcp_headers typed; 2026-07-28 over HTTP, headers by hand, no session id; lying Mcp-Name is -32020
13_03_03_token_audience.py  build_auth typed; 401 and the metadata pointer, other service's token refused; no audience lets it in
13_03_04_scopes.py          TOOL_SCOPES typed; read-only clerk sees lookup only, Unknown tool on refund; refund under orders:read refunds
13_03_06_poisoned_description.py  screen_tool typed; poison word for word, obeying model refunds, both poisons refused; no name check binds the rewrite
13_03_07_server_allowlist.py  check_server typed; unlisted server refused, changed description refused until approved; names only lets it load
13_03_09_audit_log.py       on_call_tool typed; one line per call, subject, traceparent, reason redacted; include_all logs the bearer token
13_02_02_load_skill.py        refund loads, billing skips, vague description steals
13_02_03_skill_in_deep_agent.py  the same Skill in create_deep_agent: what the model sees, and what it opens
13_02_04_fat_vs_thin.py       fat vs thin tokens, L3 pointer brings the policy line
13_02_06_three_doors.py       python, MCP, Skill traces; a planted Skill writes, allowed-tools stops nothing, the port does
14_01_03_stream_streamlit.py  the chat page in a browser: progress lines, the answer typing, sources; every node's tokens let the grader's JSON in
14_01_04_tool_and_park_cards.py  a refund parks with a reference, a reload still finds it in the store; a session saver loses it
14_02_02_approval_screen.py   the review page in a second browser: Approve names the reviewer, a restart keeps the park, Reject needs a reason; no context, no name
15_01_02_playwright_status.py  status fixture, outage line, file:// blocked
15_01_05_malicious_page.py     unguarded follows the page, sandboxed parks or refuses
15_02_02_read_harness.py       AGENTS.md, allowed edit, denied shell miss
15_02_04_sandboxed_loop.py     fixture fix in a container; the tool's escape is a miss, the code's escape runs on the host, not in the container
16_01_03_langflow.py           empty tool schema, then lookup plus policy line
16_01_04_n8n.py                webhook twice, then ticket id plus dedupe
16_01_05_crewai.py             two replies, then writer-only, rubric row
16_02_01_autogen.py            turn cap, then writer stop, policy line
16_02_02_openai_agents.py      refund writes, then approval parks
16_02_03_adk.py                missing job loops, then DataFlow job stops
16_02_04_rubric.py             planted empty LangGraph loss fails, table passes
17_01_03_serve.py              health, 422 on free text, ticket prints thread_id
17_01_05_postgres_resume.py    park on Postgres, kill, approve by thread id after restart
17_01_06_secrets.py            a fake key leaks into an image; the committed .dockerignore stops it
17_02_02_actor_header.py       401, allowlist refuse, spoofed actor approves, then 403; a partner key's approve refused
17_02_04_rate_limit.py         burst 20, 429 Retry-After, second key 200, limit off
17_02_06_docker.py             broken image exits 1; fixed stack parks, restarts, approves
17_03_02_request_id.py         trace row with request id; drop-id concurrent miss
17_03_03_cost_report.py        tokens ms model id; fat row hidden then appended
17_03_05_smoke.py              real model: smoke green, the green that lies, ready 503
17_03_06_rollback.py           bad image under live goes red; retag previous, green
18_01_05_stakeholder_demo.py   spec, lookup POST, refuse POST, park POST, cost line
01_setup.py          clone, pytest green, no key
04_walk_package.py   dataflow folders
05_call_hosted.py    SKIPPED without a key
05_call_local.py     SKIPPED without Ollama
05_swap_model.py     ids in config.py
06_bind_tools.py     typed tool schema
06_run_tool.py       DF-1001 hit, DF-9999 miss
07_first_loop.py     fixture agent, then the class
08_hello_graph.py    official START node END compile invoke
08_hidden_vs_graph.py hidden loop cannot test a node
08_run_graph.py      classify, lookup, reply
09_route.py          orders / policy / escalate
10_collision.py      InvalidUpdateError, then reducer
11_checkpoint.py     thread turns accrue, store across threads
12_interrupt.py      lookup free, refund parks, Command resume
13_stream.py         node updates
14_retrieve.py       wiki hit or refuse
15_parse.py          retry once, fail closed
16_cap.py            recursion_limit
```

The worlds are `techcorp/`, `dataflow/`, and `talentflow/`. These scripts teach. Pytest is the clone contract. Run `python scripts/make_twins.py` to refresh the notebook twins.
