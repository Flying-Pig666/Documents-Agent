"""The scheduling package.

Modules here are imported explicitly by callers so that the dependency graph
stays acyclic: agent -> scheduling -> contract and infrastructure
modules only.
"""
