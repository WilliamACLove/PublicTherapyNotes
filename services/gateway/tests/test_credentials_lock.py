# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Tucuxi, Inc.

"""Slice-D: the credential store write path is serialized, so concurrent writers (two
therapists saving keys at once) don't lose an update (the C-residual lost-update race)."""

import threading

from cryptography.fernet import Fernet

from app.credentials import EncryptedFileCredentialStore


def test_concurrent_writes_do_not_lose_updates(tmp_path):
    store = EncryptedFileCredentialStore(str(tmp_path / "cred.enc"), Fernet.generate_key().decode())
    n = 25
    barrier = threading.Barrier(n)

    def writer(i: int) -> None:
        barrier.wait()  # maximize contention
        store.set(f"user-{i}", "anthropic", f"sk-{i}")

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Every writer's key must survive -- none clobbered by a racing read-modify-write.
    for i in range(n):
        assert store.get(f"user-{i}", "anthropic") == f"sk-{i}"
