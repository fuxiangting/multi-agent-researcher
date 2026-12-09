"""Concrete tools used by the agents.

Each tool is a plain async/sync function decorated with ``@tool``; agents bind
the ones they are permitted to use.  The registry (not the agent) enforces
schema, permission, rate limits and auditing.
"""
