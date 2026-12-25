"""agentflow: 3 coding agents, 1 deterministic orchestrator, 0 prompts in between.

    Claude       plan + review   (read-only tools)
    Antigravity  write tests     (may only change test files)
    DeepSeek     write code      (may not change test files; runs in the Claude Code harness)
    orchestrator run the tests, enforce ownership, commit, route, stop

Layers, each importing only from the ones below it (tests/test_layers.py enforces this):

    cli, check, demo, monitor
    core      the state machine; knows agents only through agents.base.Agent
    agents    one adapter per CLI; agents.registry decides who plays which role
    config, console, paths, process, prompts
"""
