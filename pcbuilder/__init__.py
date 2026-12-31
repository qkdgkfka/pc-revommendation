"""The server of the PC 견적 도우미.

Its packages build on each other, and each imports only from those before it:
`common`, `catalogs`, `products`, `hardware`, `shops`, `prices`, `performance`,
`recommendation`, `web`. `paths` and `runtime` hold what all of them share, and
`server` starts everything.
"""
