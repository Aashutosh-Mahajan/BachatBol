"""Disposable PDF reader that removes a password. The password arrives on stdin, never in argv.

Input: 2 bytes with the password length, the password, then the PDF.
Exit 0 with the unlocked PDF on stdout, 3 for a wrong password, 1 for anything else.
"""
import io
import sys

MAX_BYTES = 10_000_000


def main():
    if sys.platform == "linux":
        import resource
        limit = 256 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    import pikepdf

    size = int.from_bytes(sys.stdin.buffer.read(2), "big")
    password = sys.stdin.buffer.read(size).decode("utf-8")
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    try:
        with pikepdf.open(io.BytesIO(data), password=password, attempt_recovery=False) as pdf:
            out = io.BytesIO()
            pdf.save(out, encryption=False)
    except pikepdf.PasswordError:
        return 3
    except Exception:
        return 1
    if out.tell() > MAX_BYTES:
        return 1
    sys.stdout.buffer.write(out.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
