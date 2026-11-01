from watt_be.passwords import hash_password, verify_password


def test_hash_verifies_and_is_salted():
    first, second = hash_password("syn-password"), hash_password("syn-password")
    assert first != second and first.startswith("scrypt$")
    assert verify_password("syn-password", first) and not verify_password("other-pass", first)


def test_broken_hash_is_rejected():
    assert not verify_password("syn-password", "") and not verify_password("syn-password", "md5$x")
