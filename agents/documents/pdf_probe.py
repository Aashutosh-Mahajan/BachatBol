"""Disposable PDF reader. Only a page count or failure marker leaves this process."""
import io
import sys


def main():
    if sys.platform == "linux":
        import resource
        limit = 256 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    import pikepdf

    try:
        with pikepdf.open(io.BytesIO(sys.stdin.buffer.read(10_000_001)),
                          attempt_recovery=False) as pdf:
            if pdf.is_encrypted:
                return -1
            count = 0
            for page in pdf.pages:
                if page.obj.get("/Type") != pikepdf.Name.Page:
                    return 0
                count += 1
                if count > 20:
                    return 21
            if pdf.get_warnings() or count != pdf.Root.Pages.Count:
                return 0
            return count
    except pikepdf.PasswordError:
        return -1
    except Exception:
        return 0


if __name__ == "__main__":
    print(main())
