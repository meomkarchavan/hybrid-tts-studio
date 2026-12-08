"""Remote launcher executed on Google Colab via `colab exec`.

Starts `/content/colab_server.py`, waits for `/health`, opens a localtunnel
on port 8765, prints `PUBLIC COLAB URL: https://...`, and streams server logs.
"""

import re
import subprocess
import time
import urllib.request


def main() -> None:
    # Clean up any previous server/tunnel if re-running on an existing session
    subprocess.run(["pkill", "-f", "/content/colab_server.py"], check=False)
    subprocess.run(["pkill", "-f", "localtunnel"], check=False)
    time.sleep(1)

    server_proc = subprocess.Popen(
        ["python3", "-u", "/content/colab_server.py"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    print("Waiting for Qwen3-TTS model to load onto CUDA GPU...", flush=True)
    ready = False
    for attempt in range(180):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=2) as r:
                if r.status == 200:
                    print("Server health OK:", r.read().decode(), flush=True)
                    ready = True
                    break
        except Exception:
            pass

        if server_proc.poll() is not None:
            print(server_proc.stdout.read(), flush=True)
            raise RuntimeError("colab_server.py exited unexpectedly")

        if attempt % 5 == 0 and attempt > 0:
            print(f"Still loading model... ({attempt * 2}s)", flush=True)
        time.sleep(2)

    if not ready:
        server_proc.terminate()
        raise RuntimeError("Timed out waiting for colab_server.py /health")

    tunnel_proc = subprocess.Popen(
        ["npx", "--yes", "localtunnel", "--port", "8765"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    public_url = None
    for line in tunnel_proc.stdout:
        print("[tunnel]", line, end="", flush=True)
        m = re.search(r"https://[a-zA-Z0-9.-]+\.loca\.lt", line)
        if m:
            public_url = m.group(0)
            print("\n" + "=" * 60, flush=True)
            print("PUBLIC COLAB URL:", public_url, flush=True)
            print("=" * 60 + "\n", flush=True)
            break

    if not public_url:
        server_proc.terminate()
        raise RuntimeError("Tunnel exited without printing a public URL.")

    try:
        for line in server_proc.stdout:
            print(line, end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        server_proc.terminate()
        tunnel_proc.terminate()


if __name__ == "__main__":
    main()
