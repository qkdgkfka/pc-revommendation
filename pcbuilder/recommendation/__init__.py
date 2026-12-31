"""Recommendations: three builds for what a visitor plays or does, within a budget.

`service` answers a request. It collects the products that are on sale
(`inventory`), searches the builds of each tier (`candidates`) and picks one of
each that differ noticeably (`tiers`). `ranking` sorts single parts, `work` rates
builds for work, and `plans` describes a build to the visitor. What is preferred
for reasons other than measured speed is in `policy` and `component_quality`.
"""
