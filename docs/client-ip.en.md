---
description: "normalize_client_ip and hash_client_ip: count unique visitors without storing the IP, with IPv6 cut at /64 and one HMAC key per purpose."
---

# IP anonymization

"How many unique visitors per day?" does not need anyone's IP: it needs a
value that is the same for the same person and does not turn back into an IP.
`hash_client_ip` returns that value.

## Complete example

```python
from tempest_common.redaction import hash_client_ip

secret = "a-secret-of-the-service"

morning = hash_client_ip("2001:db8:1:2:aaaa::1", secret, "visits:2026-12-24")
evening = hash_client_ip("2001:db8:1:2:bbbb::2", secret, "visits:2026-12-24")
print(morning == evening)  # True

tomorrow = hash_client_ip("2001:db8:1:2:aaaa::1", secret, "visits:2026-12-25")
print(morning == tomorrow)  # False

print(hash_client_ip("203.0.113.45", secret, "visits"))  # 9a3ede7b6440658b
print(hash_client_ip("unknown", secret, "visits"))  # None
```

What happened:

1. The first two addresses belong to the same `/64`. In IPv6 the device picks
   the last 64 bits and changes them from time to time, so the whole address
   would count the same person several times.
2. The purpose goes into the HMAC key. With the date in it, today's hash does
   not link to tomorrow's, and the table counts visitors per day without
   becoming anyone's history.
3. Anything that is not an address returns `None`. Decide in your metric what
   to do with it; a hash of `"unknown"` would merge every unknown client into
   one visitor.

## The pieces

| Piece | What it does |
| --- | --- |
| `normalize_client_ip(ip, ipv6_prefix=64)` | IPv4 whole; IPv6 cut at the prefix (`2001:db8:1:2::`) |
| `hash_client_ip(ip, secret, purpose, length=16)` | HMAC-SHA256 of the normalized address, in hexadecimal, 8 to 64 characters |
| `mask_ip(ip)` | the network, to show on a screen: [Display masks](masking.md) |

An IPv4 that arrives wrapped in IPv6 (`::ffff:203.0.113.45`) is read as the
IPv4 it is, by all three.

!!! warning "The secret is what makes the hash irreversible"
    There are 2³² IPv4 addresses. Whoever has the secret tries them all and
    finds the original. Keep the secret out of the database that holds the
    hashes, and do not use an unkeyed hash (`sha256(ip)`), which anyone
    reverses the same way.

!!! info "Where the IP comes from"
    Reading the address from the request, with a proxy in front, is the
    framework's job. In `tempest-fastapi-sdk`,
    `get_client_ip(request, trusted_header=...)` returns the text that goes
    in here.

## Recap

- `hash_client_ip` for storing; `normalize_client_ip` is still personal data.
- One purpose per use, with the date in it when you count per day.
- `None` when there is no address.
