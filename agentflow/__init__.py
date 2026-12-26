"""agentflow: 3 coding agents, 1 deterministic orchestrator, 0 prompts in between.

    planner, reviewer   read-only                      Claude by default
    tester              may only change test files     Antigravity by default
    dev                 may not change test files      DeepSeek by default, in the Claude Code harness
    orchestrator        run the tests, enforce ownership, commit, route, stop

Layers, each importing only from the ones below it (tests/test_layers.py enforces this):

    cli, check, demo, monitor
    core      the state machine; knows agents only through agents.base.Agent
    agents    one adapter per CLI; agents.registry builds the one a role asks for
    profiles  picks the roles from --profile and --set; settings reads config.toml, env_file the keys
    config, console, paths, process, process_tree, prompts
"""
