# Key escrow restore drill - 2026-12-15

Result: **PASS** (throwaway databases `escrow_src_5dcb9dbe` -> `escrow_dst_5dcb9dbe`)

| Check | Result |
|---|---|
| memory is ciphertext in the restored database | pass |
| clean room decrypts the memory with only the escrow file | pass |
| clean room decrypts the synced personal-OS task with only the escrow file | pass |
| negative control: no key cannot read the memory | pass |
| negative control: a wrong key cannot read the memory | pass |
| negative control: the old key dropped (row still sealed under it) cannot read the memory | pass |

Timings (seconds / bytes): `{"dump_s": 0.16, "restore_s": 0.48, "dump_bytes": 188857.0, "clean_room_read_s": 0.56, "total_s": 5.08}`

Keys were generated for the drill and discarded with it; no content is printed.
