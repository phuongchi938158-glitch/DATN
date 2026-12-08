from hashlib import pbkdf2_hmac


def run(iterations: int) -> None:
    if iterations:
        pbkdf2_hmac("sha256", b"mec-benchmark", b"testbed", iterations)
