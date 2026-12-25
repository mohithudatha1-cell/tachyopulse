import os

import uvicorn


def main() -> None:
    """Start the FastAPI target app on 127.0.0.1:8000 and print its PID."""
    print(f"Starting target_app (PID: {os.getpid()})", flush=True)
    uvicorn.run("target_app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
