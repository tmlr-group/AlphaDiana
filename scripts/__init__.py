"""Repository-owned operator entry points; excluded from the Diana wheel.

An explicit package keeps local validation imports independent of unrelated
third-party distributions that also publish a top-level ``scripts`` package.
"""
