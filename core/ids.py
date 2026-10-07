"""Readable string primary keys: seeded rows use the spec ids (u_jordan, e_acoustic, …),
new rows get a prefix + random suffix."""

import secrets


def make_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(5)}"


def user_id() -> str:
    return make_id("u")


def club_id() -> str:
    return make_id("c")


def event_id() -> str:
    return make_id("e")


def post_id() -> str:
    return make_id("p")


def listing_id() -> str:
    return make_id("l")


def thread_id() -> str:
    return make_id("t")
